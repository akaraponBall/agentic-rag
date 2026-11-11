"""Evaluation snapshots and hooks preserve evidence, limits, and production data."""

import json
import logging
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import portalocker

from evaluations.main_agent_comparison import (
    EvaluationDiagnostics,
    arm_order,
    sha256,
    snapshot_state,
    validate_dataset_hashes,
    validate_sources,
)


class SnapshotTests(unittest.TestCase):
    def make_state(self, root):
        source = root / "original"
        (source / "qdrant" / "collection").mkdir(parents=True)
        (source / "qdrant" / ".lock").write_text("lock")
        (source / "qdrant" / "meta.json").write_text("{}")
        (source / "generations" / "one").mkdir(parents=True)
        (source / "generations" / "one" / "sources.json").write_text("{}")
        manifest = {
            "temporal": {
                "status": "ready",
                "catalog_path": "generations/one/sources.json",
            }
        }
        (source / "index.json").write_text(json.dumps(manifest))
        with sqlite3.connect(source / "qdrant" / "collection" / "storage.sqlite") as db:
            db.execute("CREATE TABLE evidence (text TEXT)")
            db.execute("INSERT INTO evidence VALUES ('original')")
        return source, manifest

    def test_snapshot_preserves_sqlite_and_original_is_unchanged(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, manifest = self.make_state(root)
            before = {
                p.relative_to(source): p.read_bytes()
                for p in source.rglob("*")
                if p.is_file()
            }
            target = root / "copy"
            self.assertEqual(snapshot_state(source, target), manifest)
            self.assertFalse((target / "qdrant" / ".lock").exists())
            with sqlite3.connect(
                target / "qdrant" / "collection" / "storage.sqlite"
            ) as db:
                self.assertEqual(
                    db.execute("SELECT text FROM evidence").fetchone(), ("original",)
                )
                db.execute("DELETE FROM evidence")
            self.assertEqual(
                before,
                {
                    p.relative_to(source): p.read_bytes()
                    for p in source.rglob("*")
                    if p.is_file()
                },
            )

    def test_snapshot_refuses_live_owner_lock(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, _ = self.make_state(root)
            with (source / "qdrant" / ".lock").open("r+") as owner:
                portalocker.lock(owner, portalocker.LockFlags.EXCLUSIVE)
                with self.assertRaises(portalocker.exceptions.LockException):
                    snapshot_state(source, root / "copy")
                self.assertFalse((root / "copy").exists())
                portalocker.unlock(owner)

    def test_stale_sources_and_extra_articles_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "a.md").write_text("source evidence")
            catalog = {"documents": [{"source": "a.md", "text": "source evidence"}]}
            self.assertEqual(set(validate_sources(catalog, root)), {"a.md"})
            (root / "a.md").write_text("changed")
            with self.assertRaisesRegex(ValueError, "indexed revision"):
                validate_sources(catalog, root)
            (root / "a.md").write_text("source evidence")
            (root / "b.md").write_text("additional")
            with self.assertRaisesRegex(ValueError, "inventory"):
                validate_sources(catalog, root)

    def test_arm_order_is_counterbalanced(self):
        self.assertEqual(arm_order(0), ("baseline", "graph"))
        self.assertEqual(arm_order(1), ("graph", "baseline"))
        self.assertEqual(arm_order(2), ("baseline", "graph"))

    def test_dataset_hashes_check_raw_bytes_including_line_endings(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "a.md").write_bytes(b"a\r\nb\r\n")
            dataset = {"article_sha256": {"articles/a.md": sha256(b"a\r\nb\r\n")}}
            validate_dataset_hashes(dataset, root)
            (root / "a.md").write_bytes(b"a\nb\n")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                validate_dataset_hashes(dataset, root)


class EvidenceHookTests(unittest.IsolatedAsyncioTestCase):
    async def test_retains_complete_tool_result_and_enforces_tool_limit(self):
        logger = logging.getLogger("comparison-test")
        hooks = EvaluationDiagnostics(logger, SimpleNamespace(max_tool_calls=1), [])
        tool = SimpleNamespace(name="read_document")
        context = SimpleNamespace(
            tool_call_id="call-1", tool_arguments='{"document_id":"one"}'
        )
        payload = {
            "status": "ok",
            "document": {"text": "original evidence", "source": "a.md"},
        }
        await hooks.on_tool_start(context, None, tool)
        await hooks.on_tool_end(context, None, tool, json.dumps(payload))
        self.assertEqual(hooks.events[0]["result"], payload)
        self.assertEqual(hooks.events[0]["arguments"], {"document_id": "one"})
        self.assertGreaterEqual(hooks.events[0]["duration_seconds"], 0)
        self.assertFalse(hooks.pending)
        with self.assertRaisesRegex(RuntimeError, "Per-turn limit"):
            await hooks.on_tool_start(context, None, tool)
