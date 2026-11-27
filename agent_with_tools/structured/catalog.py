"""Transactional CSV publication and access-checked catalog operations."""

import hashlib
import json
import os
import re
import uuid
from contextlib import contextmanager
from itertools import batched
from pathlib import Path
from time import perf_counter

from .parser import Records

REVISION = "bilingual-v1"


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


def connect():
    try:
        import psycopg
    except ImportError:
        raise RuntimeError(
            "Install the CSV driver with uv sync --locked --extra structured."
        ) from None
    return psycopg.connect(
        os.getenv("RAG_CSV_DSN", "host=127.0.0.1 port=55432 dbname=rag user=postgres"),
        connect_timeout=5,
    )


@contextmanager
def reader():
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        db.execute("SET LOCAL ROLE rag_csv_reader")
        db.execute("SET LOCAL statement_timeout = '4s'")
        yield db


def table(version):
    return "rag_csv.v_" + uuid.UUID(str(version)).hex


class Catalog:
    def __init__(self, root, principal):
        self.root = root.resolve()
        self.principal = principal
        self.scanned = []
        self.aliases = os.getenv("RAG_CSV_ALIASES", "false").lower() == "true"

    def prepare(self, paths, logger):
        errors = []
        imported = reused = 0
        try:
            with connect() as db:
                db.execute("SELECT pg_advisory_xact_lock(723831921)")
                db.execute(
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
                file_id = uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    json.dumps([self.principal, str(self.root), relative]),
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
        version = uuid.uuid5(file_id, digest)
        # Session lock spans the durable reservation and the publication transaction.
        with connect() as db:
            db.execute(
                "SELECT pg_advisory_lock(hashtextextended(%s,0))", (str(file_id),)
            )
            created = db.execute(
                "INSERT INTO rag_csv.files VALUES (%s,%s,%s,NULL) ON CONFLICT DO NOTHING RETURNING id",
                (file_id, relative, self.principal),
            ).fetchone()
            if created:
                db.execute(
                    "INSERT INTO rag_csv.access VALUES (%s,%s)",
                    (file_id, self.principal),
                )
            existing = db.execute(
                "SELECT status FROM rag_csv.versions WHERE id=%s", (version,)
            ).fetchone()
            if existing == ("published",):
                db.execute(
                    "UPDATE rag_csv.files SET current_version=%s WHERE id=%s AND current_version IS DISTINCT FROM %s",
                    (version, file_id, version),
                )
                self.enqueue(db, version)
                return False
            if existing is None:
                db.execute(
                    """INSERT INTO rag_csv.versions(id,file_id,checksum,original,status)
                       VALUES (%s,%s,%s,%s,'pending')""",
                    (version, file_id, digest, raw),
                )
            db.commit()
            try:
                records = Records(
                    raw, os.getenv("RAG_CSV_ENCODING"), os.getenv("RAG_CSV_DELIMITER")
                )
                columns = records.columns()
                fields = ", ".join(f"{c['id']} {c['type']}" for c in columns)
                name = table(version)
                db.execute(
                    f"CREATE TABLE {name} (source_record bigint PRIMARY KEY, {fields})"
                )
                count = 0
                with db.cursor().copy(f"COPY {name} FROM STDIN") as copy:
                    for batch in batched(records.rows(), 500):
                        for count, row in batch:
                            copy.write_row((count, *(value or None for value in row)))
                db.execute(f"GRANT SELECT ON {name} TO rag_csv_reader")
                db.execute(
                    """UPDATE rag_csv.versions SET status='published',columns=%s,row_count=%s WHERE id=%s""",
                    (json.dumps(columns), count, version),
                )
                db.execute(
                    "UPDATE rag_csv.files SET current_version=%s WHERE id=%s",
                    (version, file_id),
                )
                self.enqueue(db, version)
            except Exception:
                db.rollback()
                db.execute(
                    "UPDATE rag_csv.versions SET status='failed' WHERE id=%s",
                    (version,),
                )
                db.commit()
                raise
        return True

    @staticmethod
    def enqueue(db, version):
        db.execute(
            """INSERT INTO rag_csv.enrichments(version,revision) VALUES (%s,%s)
                   ON CONFLICT DO NOTHING""",
            (version, REVISION),
        )

    def entries(self, db, version=None):
        rows = db.execute(
            """
            SELECT f.id,f.path,v.id,v.checksum,v.columns,v.row_count,e.terms
            FROM rag_csv.files f JOIN rag_csv.versions v ON v.id=f.current_version
            JOIN rag_csv.access a ON a.file_id=f.id
            LEFT JOIN rag_csv.enrichments e ON e.version=v.id AND e.revision=%s
            WHERE a.principal=%s AND f.id=ANY(%s::uuid[]) AND v.status='published'
              AND (%s::uuid IS NULL OR v.id=%s) ORDER BY f.path
        """,
            (REVISION, self.principal, self.scanned, version, version),
        ).fetchall()
        return [
            {
                "dataset_id": str(fid),
                "path": path,
                "version": str(vid),
                "checksum": digest,
                "columns": columns,
                "row_count": count,
                "generated_terms": terms if self.aliases else None,
            }
            for fid, path, vid, digest, columns, count, terms in rows
        ]

    def resolve(self, db, version):
        rows = self.entries(db, uuid.UUID(version))
        if not rows:
            raise ValueError("Dataset version unavailable.")
        return rows[0]

    def scope(self):
        with reader() as db:
            versions = [item["version"] for item in self.entries(db)]
        return hashlib.sha256(json.dumps(versions).encode()).hexdigest()

    def schema(self, version):
        with reader() as db:
            return self.resolve(db, version)

    def search(self, keywords, filename=None):
        with reader() as db:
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
        with reader() as db:
            row = db.execute(
                """SELECT v.original FROM rag_csv.versions v
                JOIN rag_csv.access a ON a.file_id=v.file_id
                WHERE v.id=%s AND a.principal=%s AND v.status='published'""",
                (uuid.UUID(version), self.principal),
            ).fetchone()
            if row is None:
                raise ValueError("Dataset version unavailable.")
            return bytes(row[0])
