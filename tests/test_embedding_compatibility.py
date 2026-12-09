"""Exercise the real SDK's serialized embedding request without a model server."""

import json
import unittest
from types import SimpleNamespace

import httpx
from openai import AsyncOpenAI

from agent_with_tools.plugins.articles.store import KnowledgeStore


class EmbeddingCompatibilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_provider_rejecting_encoding_format(self):
        requests = []

        def handle(request):
            body = json.loads(request.content)
            requests.append(body)
            if "encoding_format" in body:
                return httpx.Response(
                    400, json={"error": {"message": "encoding_format unsupported"}}
                )
            return httpx.Response(
                200,
                json={
                    "object": "list",
                    "model": "test",
                    "data": [
                        {"object": "embedding", "index": 1, "embedding": [0.0, 1.0]},
                        {"object": "embedding", "index": 0, "embedding": [1.0, 0.0]},
                    ],
                    "usage": {"prompt_tokens": 2, "total_tokens": 2},
                },
            )

        async with AsyncOpenAI(
            base_url="http://fixture/v1",
            api_key="test",
            max_retries=0,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle)),
        ) as client:
            # Only the embedding method is under test; no Qdrant/BM25 setup needed.
            store = KnowledgeStore.__new__(KnowledgeStore)
            store.settings = SimpleNamespace(embedding_model="test")
            store.dense = client
            vectors = await store.embeddings(["first", "second"])

        self.assertEqual(requests, [{"model": "test", "input": ["first", "second"]}])
        self.assertEqual(vectors, [[1.0, 0.0], [0.0, 1.0]])
