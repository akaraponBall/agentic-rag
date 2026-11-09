"""Opt-in real FalkorDB ownership/isolation/reopen checks; no model requests."""

import os
import tempfile
import unittest
import uuid
from pathlib import Path

from agent_with_tools.config import Settings


@unittest.skipUnless(
    os.getenv("RAG_RUN_FALKORDB_TESTS") == "1",
    "set RAG_RUN_FALKORDB_TESTS=1 for real FalkorDB checks",
)
class FalkorTests(unittest.IsolatedAsyncioTestCase):
    async def test_owned_generations_isolated_and_reopen(self):
        from agent_with_tools.temporal import TemporalAdapter, TemporalIntegrityError

        with tempfile.TemporaryDirectory() as directory:
            workspace = uuid.uuid4().hex
            s = Settings(
                "http://unused/v1",
                "local",
                "fixture",
                "fixture",
                "http://unused/v1",
                "local",
                Path(directory),
                Path(directory),
                temporal_mode="required",
                falkordb_host=os.getenv("FALKORDB_HOST", "127.0.0.1"),
                falkordb_port=int(os.getenv("FALKORDB_PORT", "6379")),
            )
            adapters = []
            names = ["agentic_rag_test_" + workspace + "_" + str(i) for i in range(2)]
            try:
                for i, name in enumerate(names):
                    adapter = TemporalAdapter(s, name, workspace, str(i), 3)
                    adapters.append(adapter)
                    await adapter.open()
                    await adapter.initialize()
                    await adapter.publish_records(
                        {"documents": [], "episodes": {}, "events": {}, "mentions": []}
                    )
                    self.assertEqual((await adapter.health())["episodes"], 0)
                for adapter in adapters:
                    rows, _, _ = await adapter.driver.execute_query(
                        "MATCH (g:AppGeneration) RETURN count(g) AS count"
                    )
                    self.assertEqual(rows[0]["count"], 1)
                await adapters[0].close()
                reopened = TemporalAdapter(s, names[0], workspace, "0", 3)
                adapters[0] = reopened
                await reopened.open()
                await reopened.health()
                reopened.workspace = "foreign"
                with self.assertRaises(TemporalIntegrityError):
                    await reopened.health()
                reopened.workspace = workspace
                self.assertEqual(reopened.llm_calls, 0)
                self.assertEqual(reopened.embedding_calls, 0)
            finally:
                for adapter in adapters:
                    try:
                        # Strict ownership and readiness check before named graph
                        # deletion; never enumerate/delete another graph.
                        await adapter.health()
                        await adapter.driver.client.select_graph(adapter.name).delete()
                    finally:
                        await adapter.close()
