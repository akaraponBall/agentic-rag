"""Transactional CSV publication and access-checked catalog operations."""

import hashlib
import json
import os
import re
import sqlite3
import uuid
from contextlib import closing, contextmanager
from pathlib import Path
from time import perf_counter

from .parser import Records

REVISION = "bilingual-v1"


def csv_root(settings) -> Path:
    return Path(
        os.getenv("RAG_CSV_DIR", settings.articles.parent / "structured_data")
    ).resolve()


def scan(root):
    if not root.exists():
        return []
    if not root.is_dir():
        raise ValueError(f"Expected a CSV directory at {root}")
    return sorted(
        p
        for p in root.rglob("*")
        if p.suffix.lower() == ".csv"
        and p.is_file()
        and p.resolve().is_relative_to(root.resolve())
    )


def table(version):
    return "v_" + uuid.UUID(str(version)).hex


def local_principal() -> str:
    # Windows has no POSIX UID; its account name (from the OS, not env vars) stands in.
    getuid = getattr(os, "getuid", None)
    return f"uid-{getuid()}" if getuid else f"user-{os.getlogin()}"


def catalog_path(state: Path, principal: str) -> Path:
    return state / "structured" / principal / "catalog.sqlite3"


class Catalog:
    def __init__(self, root: Path, principal: str, path: Path):
        self.root = root.resolve()
        self.principal = principal
        self.path = path.resolve()
        self.scanned: list[str] = []
        self.aliases = os.getenv("RAG_CSV_ALIASES", "false").lower() == "true"

    @contextmanager
    def connect(self, *, readonly=False):
        uri = self.path.as_uri() + ("?mode=ro" if readonly else "?mode=rwc")
        with closing(sqlite3.connect(uri, uri=True, timeout=4)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            if readonly:
                deadline = perf_counter() + 4
                db.set_progress_handler(lambda: int(perf_counter() >= deadline), 1000)
                db.execute("BEGIN")
            yield db

    def prepare(self, paths, logger):
        errors = []
        imported = reused = 0
        try:
            self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            with self.connect() as db:
                db.executescript(
                    (Path(__file__).parent / "migrations/001_catalog.sql").read_text()
                )
        except Exception as error:
            files = ", ".join(str(p.relative_to(self.root)) for p in paths)
            raise RuntimeError(
                f"CSV startup: 0 imported, 0 reused, {len(paths)} failed. {files}: {error}"
            ) from error
        self.scanned = []
        for path in paths:
            relative = path.relative_to(self.root).as_posix()
            try:
                file_id = str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        json.dumps([self.principal, str(self.root), relative]),
                    )
                )
                start = perf_counter()
                raw = path.read_bytes()
                changed = self.publish(file_id, relative, raw)
                logger.info(
                    "CSV file prepared.",
                    extra={
                        "event": "csv_prepared",
                        "data": {
                            "bytes": len(raw),
                            "seconds": perf_counter() - start,
                            "imported": changed,
                        },
                    },
                )

                imported += int(changed)
                reused += int(not changed)
                self.scanned.append(file_id)
            except Exception as error:  # noqa: BLE001 - report each failed import
                errors.append(f"{relative}: {error}")
        message = (
            f"CSV startup: {imported} imported, {reused} reused, {len(errors)} failed"
        )
        logger.info(message, extra={"event": "csv_startup", "console": True})
        if errors:
            raise ValueError(message + "\n" + "\n".join(errors))

    def publish(self, file_id, relative, raw):
        digest = hashlib.sha256(raw).hexdigest()
        version = str(uuid.uuid5(uuid.UUID(file_id), digest))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            created = db.execute(
                "INSERT OR IGNORE INTO files(id,path,principal) VALUES (?,?,?)",
                (file_id, relative, self.principal),
            ).rowcount
            if created:
                db.execute("INSERT INTO access VALUES (?,?)", (file_id, self.principal))
            existing = db.execute(
                "SELECT 1 FROM versions WHERE id=?", (version,)
            ).fetchone()
            if existing is None:
                records = Records(
                    raw, os.getenv("RAG_CSV_ENCODING"), os.getenv("RAG_CSV_DELIMITER")
                )
                columns = records.columns()
                fields = ", ".join(
                    f"{c['id']} {'NUMERIC' if c['type'] == 'numeric' else 'TEXT'}"
                    for c in columns
                )
                name = table(version)
                db.execute(
                    f"CREATE TABLE {name} (source_record INTEGER PRIMARY KEY, {fields})"
                )
                placeholders = ", ".join("?" for _ in range(len(columns) + 1))
                db.execute(
                    """INSERT INTO versions(id,file_id,checksum,original,columns,row_count)
                       VALUES (?,?,?,?,?,0)""",
                    (version, file_id, digest, raw, json.dumps(columns)),
                )
                count = db.executemany(
                    f"INSERT INTO {name} VALUES ({placeholders})",
                    (
                        (ordinal, *(value or None for value in row))
                        for ordinal, row in records.rows()
                    ),
                ).rowcount
                db.execute(
                    "UPDATE versions SET row_count=? WHERE id=?", (count, version)
                )
            db.execute(
                "UPDATE files SET current_version=? WHERE id=?", (version, file_id)
            )
            db.execute(
                "INSERT OR IGNORE INTO enrichments(version,revision) VALUES (?,?)",
                (version, REVISION),
            )
        return existing is None

    def entries(self, db, version=None):
        rows = db.execute(
            """
            SELECT f.id,f.path,v.id,v.checksum,v.columns,v.row_count,e.terms
            FROM files f JOIN versions v ON v.id=f.current_version
            JOIN access a ON a.file_id=f.id
            LEFT JOIN enrichments e ON e.version=v.id AND e.revision=?
            WHERE a.principal=? AND f.id IN (SELECT value FROM json_each(?))
              AND (? IS NULL OR v.id=?) ORDER BY f.path
            """,
            (REVISION, self.principal, json.dumps(self.scanned), version, version),
        ).fetchall()
        return [
            {
                "dataset_id": fid,
                "path": path,
                "version": vid,
                "checksum": digest,
                "columns": json.loads(columns),
                "row_count": count,
                "generated_terms": json.loads(terms)
                if self.aliases and terms
                else None,
            }
            for fid, path, vid, digest, columns, count, terms in rows
        ]

    def resolve(self, db, version):
        rows = self.entries(db, str(uuid.UUID(version)))
        if not rows:
            raise ValueError("Dataset version unavailable.")
        return rows[0]

    def scope(self):
        with self.connect(readonly=True) as db:
            versions = [item["version"] for item in self.entries(db)]
        return hashlib.sha256(json.dumps(versions).encode()).hexdigest()

    def schema(self, version):
        with self.connect(readonly=True) as db:
            return self.resolve(db, version)

    def search(self, keywords, filename=None):
        with self.connect(readonly=True) as db:
            datasets = self.entries(db)
        words = re.findall(r"[a-z0-9]+", keywords.casefold())
        if re.search("[ก-๙]", keywords):
            from pythainlp.tokenize import word_tokenize

            words.extend(w for w in word_tokenize(keywords) if re.search("[ก-๙]", w))
        ranked = []
        for item in datasets:
            path = item["path"].casefold()
            if filename is not None and filename.casefold() not in path:
                continue
            fields = [c["header"].casefold() for c in item["columns"]]
            raw = " ".join(
                [path, *fields, *(u for c in item["columns"] for u in c["units"])]
            )
            aliases = json.dumps(item["generated_terms"], ensure_ascii=False).casefold()
            exact = keywords.casefold() in [
                path,
                Path(path).name,
                Path(path).stem,
                *fields,
            ]
            raw_words = set(re.findall(r"[^\W_]+", raw))
            score = sum(
                3
                if w in raw_words or (len(w) >= 3 and w in raw)
                else 1
                if item["generated_terms"] and w in aliases
                else 0
                for w in words
            )
            ranked.append(
                (
                    (int(exact), score),
                    {
                        "path": item["path"],
                        "version": item["version"],
                        "headers": [c["header"] for c in item["columns"]],
                    },
                )
            )
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in ranked[:5]]

    def original(self, version):
        with self.connect(readonly=True) as db:
            row = db.execute(
                """SELECT v.original FROM versions v
                JOIN access a ON a.file_id=v.file_id
                WHERE v.id=? AND a.principal=?""",
                (str(uuid.UUID(version)), self.principal),
            ).fetchone()
            if row is None:
                raise ValueError("Dataset version unavailable.")
            return bytes(row[0])
