import asyncio
import json
import logging
import os
import shutil
import sqlite3
import tempfile
import unittest
import uuid
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from agent_with_tools.harness import config as config_module
from agent_with_tools.harness.config import local_principal
from agent_with_tools.plugins.csv.catalog import Catalog, scan
from agent_with_tools.plugins.csv.enrichment import enrich, validate_terms
from agent_with_tools.plugins.csv.parser import Records
from agent_with_tools.plugins.csv.query import Query, execute

FIXTURES = Path(__file__).resolve().parents[1] / "evaluations/structured/fixtures"
DAY = {"column": "c3", "op": "=", "value": "2026-11-01"}
CITY = {"column": "c2", "op": "=", "value": "Bangkok"}


def query(**changes):
    return Query.model_validate(
        {
            "select": ["c1", "c4"],
            "where": [DAY, CITY],
            "sort": {"by": "c4", "mode": "highest"},
        }
        | changes
    )


class ParsingTests(unittest.TestCase):
    def test_records_and_types(self):
        raw = 'id;day;day;v\r\n"123\n456";01/02/03;2026-11-01;0\r\n012;;2026-11-02;\r\n'
        records = Records(raw.encode("utf-16"), delimiter=";")
        self.assertEqual(
            [c["type"] for c in records.columns()], ["text", "text", "date", "numeric"]
        )
        self.assertEqual(list(records.rows())[1], (2, ["012", "", "2026-11-02", ""]))
        self.assertEqual(Records(b"x\n1\n2\nlater\n").columns()[0]["type"], "text")
        with self.assertRaisesRegex(ValueError, "record 2"):
            Records(b"a,b\n1,2\n3\n").columns()

    def test_invalid_alias_reference(self):
        with self.assertRaisesRegex(ValueError, "column"):
            validate_terms(
                json.dumps(
                    {
                        "description": "rain",
                        "english": ["rain"],
                        "thai": ["ฝน"],
                        "columns": ["c2"],
                    }
                ),
                [{"id": "c1"}],
            )


class PrincipalTests(unittest.TestCase):
    def test_uid_where_available_and_login_name_otherwise(self):
        with patch.object(config_module.os, "getuid", return_value=1000, create=True):
            self.assertEqual(local_principal(), "uid-1000")
        with (
            patch.object(config_module.os, "getuid", None, create=True),
            patch.object(config_module.os, "getlogin", return_value="alice"),
        ):
            self.assertEqual(local_principal(), "user-alice")


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "structured_data"
        shutil.copytree(FIXTURES, self.root)
        self.catalog = Catalog(
            self.root, "fixture", self.root.parent / "catalog.sqlite3"
        )
        self.log = Mock()
        self.prepare()
        self.version = self.catalog.search("rain_24h_mm")[0]["version"]

    def prepare(self):
        self.catalog.prepare(scan(self.root), self.log)
        return self.log.info.call_args.args[0]

    def test_recovery_and_immutable_original(self):
        self.assertIn("2 imported", self.log.info.call_args.args[0])
        self.assertIn("0 imported, 2 reused", self.prepare())
        nested = self.root / "next"
        nested.mkdir()
        path = self.root / "export_11.csv"
        shutil.copy(path, nested / path.name)
        self.assertIn("1 imported, 2 reused", self.prepare())
        raw = path.read_bytes()
        path.write_bytes(raw + b"00127,Bangkok,2026-11-01,68.0\n")
        with (
            patch.object(Records, "rows", side_effect=[iter([]), KeyboardInterrupt()]),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.prepare()
        self.assertEqual(self.catalog.original(self.version), raw)
        self.assertIn("1 imported, 2 reused", self.prepare())
        self.assertIn("0 imported, 3 reused", self.prepare())
        new = self.catalog.search("export_11.csv")[0]["version"]
        self.assertEqual(self.catalog.schema(new)["row_count"], 5)
        self.assertEqual(
            [r["source_record"] for r in execute(self.catalog, new, query())["rows"]],
            [2, 5],
        )
        self.assertTrue(execute(self.catalog, new, query(limit=1))["truncated"])
        with self.assertRaises(ValueError):
            self.catalog.schema(self.version)
        self.assertEqual(self.catalog.original(self.version), raw)
        path.unlink()
        self.prepare()
        self.assertNotIn("export_11.csv", [d["path"] for d in self.catalog.search("")])

    def test_rainfall(self):
        def run(**changes):
            result = execute(self.catalog, self.version, query(**changes))
            self.assertEqual(result["citation"]["version"], self.version)
            return result

        self.assertEqual(run()["rows"], [{"c1": "00125", "c4": 68, "source_record": 2}])
        grouped = run(
            select=["c2", "COUNT(c4)", "AVG(c4)"],
            where=[DAY],
            sort=None,
        )["rows"]
        self.assertEqual(
            [(r["c2"], r["m1"], Decimal(r["m2"])) for r in grouped],
            [("Bangkok", 2, Decimal("55.25")), ("Nonthaburi", 1, Decimal(91))],
        )
        diff = run(
            select=["MAX(c4) - MIN(c4)"],
            sort=None,
        )
        self.assertEqual(diff["rows"], [{"m1": "25.5", "matched_records": 2}])
        empty = run(where=[DAY | {"value": "2027-01-01"}])
        self.assertFalse(empty["rows"])
        self.assertEqual(empty["citation"]["query"]["where"][0]["value"], "2027-01-01")

    def test_authorization(self):
        outsider = Catalog(self.root, "outsider", self.catalog.path)
        outsider.scanned = list(self.catalog.scanned)
        scope = self.catalog.scope()
        self.assertFalse(outsider.search(""))
        with self.catalog.connect() as db:
            db.execute(
                "DELETE FROM access WHERE principal=?", (self.catalog.principal,)
            )
        self.assertNotEqual(self.catalog.scope(), scope)
        for catalog in (outsider, self.catalog):
            self.assertFalse(catalog.search(""))
            for version in (self.version, str(uuid.uuid4())):
                for action in (
                    catalog.schema,
                    catalog.original,
                    lambda v, caller=catalog: execute(caller, v, query()),
                ):
                    with self.assertRaisesRegex(ValueError, "unavailable"):
                        action(version)

    def test_readonly_connection_and_typed_filters(self):
        with (
            self.assertRaisesRegex(sqlite3.OperationalError, "readonly"),
            self.catalog.connect(readonly=True) as db,
        ):
            db.execute("DELETE FROM access")
        for column, value, message in (
            ("c3", "2026-11-31", "ISO date"),
            ("c4", "not a number", "finite number"),
        ):
            with (
                self.subTest(column=column),
                self.assertRaisesRegex(ValueError, message),
            ):
                execute(
                    self.catalog,
                    self.version,
                    query(where=[{"column": column, "op": "=", "value": value}]),
                )
        ratio = execute(
            self.catalog,
            self.version,
            query(
                select=["MAX(c4) / MIN(c4)"],
                sort=None,
            ),
        )
        self.assertEqual(Decimal(ratio["rows"][0]["m1"]), Decimal("1.6"))

    def test_select_expressions_and_optional_sort(self):
        result = execute(self.catalog, self.version, Query(select=["c1"]))
        self.assertEqual([row["source_record"] for row in result["rows"]], [1, 2, 3, 4])
        self.assertEqual(result["citation"]["query"], {"select": ["c1"]})
        self.assertEqual(
            execute(self.catalog, self.version, Query(select=["count ( * )"]))["rows"],
            [{"m1": 4, "matched_records": 4}],
        )
        for item, error in (
            ("MEDIAN(c4)", "aggregate such as"),
            ("SUM(*)", "Unknown column ID"),
            ("SUM(c42)", "Unknown column ID"),
            ("MAX(c4) - MIN(c4) + SUM(c4)", "aggregate such as"),
        ):
            with self.subTest(item=item), self.assertRaisesRegex(ValueError, error):
                execute(self.catalog, self.version, Query(select=[item]))

    def test_query_tool_accepts_serialized_objects_and_returns_validation_help(self):
        from agents.tool_context import ToolContext

        from agent_with_tools.plugins.csv.tools import query_csv

        async def invoke(query_arg):
            args = json.dumps({"version": self.version, "query": query_arg})
            context = ToolContext(
                context=SimpleNamespace(csv=self.catalog),
                tool_name="query_csv",
                tool_call_id="fixture",
                tool_arguments=args,
            )
            return str(await query_csv.on_invoke_tool(context, args))

        result = json.loads(asyncio.run(invoke('{"select":["COUNT(*)"]}')))
        self.assertEqual(result["rows"], [{"m1": 4, "matched_records": 4}])
        self.assertIn(
            "column ID from inspect_csv",
            asyncio.run(invoke({"select": ["station_id"]})),
        )

    def test_search_tool_reads_a_null_written_as_text_as_no_filter(self):
        from agents.tool_context import ToolContext

        from agent_with_tools.plugins.csv.tools import search_csv

        async def invoke(filename):
            args = json.dumps({"keywords": "rain_24h_mm", "filename": filename})
            context = ToolContext(
                context=SimpleNamespace(csv=self.catalog),
                tool_name="search_csv",
                tool_call_id="fixture",
                tool_arguments=args,
            )
            result = await search_csv.on_invoke_tool(context, args)
            return [d["version"] for d in json.loads(str(result))["datasets"]]

        found = asyncio.run(invoke(None))
        self.assertIn(self.version, found)
        for text in ("None", "null", ""):
            with self.subTest(filename=text):
                self.assertEqual(asyncio.run(invoke(text)), found)
        self.assertEqual(asyncio.run(invoke("no_such_file.csv")), [])

    def test_enrichment(self):
        response = SimpleNamespace(
            usage=SimpleNamespace(total_tokens=42),
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(
                            {
                                "english": ["rain"],
                                "thai": ["ปริมาณฝน"],
                                "description": "Rain",
                                "columns": ["c4"],
                            }
                        )
                    )
                )
            ],
        )
        client = Mock()
        client.chat.completions.create = AsyncMock(return_value=response)
        asyncio.run(
            enrich(self.catalog, client, "fixture", logging.getLogger(__name__))
        )
        asyncio.run(
            enrich(self.catalog, client, "fixture", logging.getLogger(__name__))
        )
        self.assertEqual(client.chat.completions.create.await_count, 2)
        self.assertNotIn("Bangkok", str(client.chat.completions.create.call_args))
        self.assertIsNone(self.catalog.schema(self.version)["generated_terms"])
        self.catalog.aliases = True
        self.assertEqual(
            self.catalog.schema(self.version)["generated_terms"]["thai"], ["ปริมาณฝน"]
        )

    def test_cli_questions_through_sdk(self):
        from unittest.mock import MagicMock

        import httpx2 as httpx
        from langfuse import Langfuse
        from openai import AsyncOpenAI
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
            InMemorySpanExporter,
        )

        from agent_with_tools import cli
        from agent_with_tools.harness.diagnostics import tool_payload
        from agent_with_tools.plugins import articles as articles_plugin
        from agent_with_tools.plugins.articles.tools import ingest_articles

        questions = [
            "Which Bangkok station recorded the highest 24-hour rainfall on 1 November 2026?",
            "For 1 November 2026, how many readings and what average rainfall in each province?",
            "What was the difference between the highest and lowest Bangkok readings that day?",
        ]
        queries = [
            query(),
            query(
                select=["c2", "COUNT(c4)", "AVG(c4)"],
                where=[DAY],
                sort=None,
            ),
            query(
                select=["MAX(c4) - MIN(c4)"],
                sort=None,
            ),
        ]
        results = []
        step = 0
        version = None

        def respond(request):
            nonlocal step, version
            if request.url.path.endswith("/responses"):
                return httpx.Response(
                    404, json={"error": {"message": "Responses API not supported"}}
                )
            body = json.loads(request.content)
            msg = body["messages"][-1]
            if step == 0:
                query_tool = next(
                    item["function"]
                    for item in body["tools"]
                    if item["function"]["name"] == "query_csv"
                )
                self.assertEqual(
                    query_tool["parameters"]["$defs"]["Query"]["required"], ["select"]
                )
                self.assertEqual(msg["content"], questions[len(results)])
                tool, args = "search_csv", {"keywords": "rain_24h_mm", "filename": None}
            elif step == 1:
                entry = tool_payload(msg["content"])["datasets"][0]
                self.assertEqual(entry["path"], "export_11.csv")
                version = entry["version"]
                tool, args = "inspect_csv", {"version": version}
            elif step == 2:
                schema = tool_payload(msg["content"])
                self.assertEqual(schema["columns"][-1]["units"], ["mm"])
                tool, args = (
                    "query_csv",
                    {
                        "version": version,
                        "query": queries[len(results)].model_dump(
                            exclude_defaults=True
                        ),
                    },
                )
            else:
                result = tool_payload(msg["content"])
                results.append(result)
            if step < 3:
                message = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": f"call-{len(results)}-{step}",
                            "type": "function",
                            "function": {"name": tool, "arguments": json.dumps(args)},
                        }
                    ],
                }
                finish = "tool_calls"
            else:
                message = {"role": "assistant", "content": json.dumps(result)}
                finish = "stop"
            step = (step + 1) % 4
            return httpx.Response(
                200,
                json={
                    "id": "chat-fixture",
                    "object": "chat.completion",
                    "created": 1,
                    "model": "fixture",
                    "choices": [
                        {"index": 0, "message": message, "finish_reason": finish}
                    ],
                    "usage": {
                        "prompt_tokens": 100,
                        "completion_tokens": 10,
                        "total_tokens": 110,
                    },
                },
            )

        settings = cli.Settings(
            "http://fixture/v1",
            "local",
            "fixture",
            "fixture",
            "http://fixture/v1",
            "local",
            self.root.parent / "articles",
            self.root.parent / "state",
        )
        terminal = MagicMock()
        terminal.ask = AsyncMock(side_effect=[*questions, "/quit"])
        args = SimpleNamespace(
            session_id="fixture", verbose=False, ingest_only=False, mcp_config=None
        )
        exporter = InMemorySpanExporter()

        def make_client(**kwargs):
            return Langfuse(**kwargs, span_exporter=exporter)

        with (
            patch.dict(
                os.environ,
                {
                    "LANGFUSE_PUBLIC_KEY": "pk-fixture-csv",
                    "LANGFUSE_SECRET_KEY": "sk-fixture-csv",
                    "LANGFUSE_BASE_URL": "http://unused",
                    "RAG_CSV_DIR": str(self.root),
                    "RAG_CSV_ALIASES": "false",
                },
                clear=True,
            ),
            patch("langfuse.Langfuse", side_effect=make_client),
            patch.object(cli.Settings, "load", return_value=settings),
            patch.object(cli, "Terminal", return_value=terminal),
            patch.object(
                articles_plugin,
                "KnowledgeStore",
                return_value=SimpleNamespace(close=AsyncMock()),
            ),
            patch.object(
                ingest_articles,
                "on_invoke_tool",
                AsyncMock(return_value={"fingerprint": "fixture"}),
            ),
            patch.object(
                cli,
                "AsyncOpenAI",
                return_value=AsyncOpenAI(
                    api_key="fixture",
                    base_url=settings.endpoint,
                    max_retries=0,
                    http_client=httpx.AsyncClient(
                        transport=httpx.MockTransport(respond)
                    ),
                ),
            ),
        ):
            asyncio.run(cli.run(args))
        self.assertEqual(len(results), 3)
        self.assertEqual(
            results[0]["rows"], [{"c1": "00125", "c4": 68, "source_record": 2}]
        )
        self.assertEqual(
            [Decimal(r["m2"]) for r in results[1]["rows"]],
            [Decimal("55.25"), Decimal(91)],
        )
        self.assertEqual(results[2]["rows"][0]["m1"], "25.5")
        for result, spec in zip(results, queries, strict=True):
            self.assertEqual(
                result["citation"]["query"], spec.model_dump(exclude_defaults=True)
            )
            self.assertEqual(result["citation"]["version"], version)
        logs = list(settings.state.rglob("*.jsonl"))
        self.assertEqual(len(logs), 1)
        self.assertIn(local_principal(), logs[0].parts)
        self.assertEqual(logs[0].read_text().count('"event": "langfuse_trace"'), 3)
        csv_results = [
            event["data"]
            for line in logs[0].read_text().splitlines()
            if (event := json.loads(line)).get("event") == "tool_result"
            and event["data"]["tool"] == "query_csv"
        ]
        self.assertEqual([entry["row_count"] for entry in csv_results], [1, 2, 1])
        for entry in csv_results:
            self.assertEqual(entry["version"], version)
            self.assertGreaterEqual(entry["seconds"], 0)
            self.assertFalse(entry["truncated"])
        spans = exporter.get_finished_spans()
        self.assertEqual(sum(span.name == "rag-turn" for span in spans), 3)
        self.assertTrue(any("query_csv" in span.name for span in spans))

    def test_null_arithmetic_multiline_and_byte_budget(self):
        extra = self.root / "limits.csv"
        extra.write_text(
            'number,note\n0,"first\nline"\n,second\n0,' + "x" * 24000 + "\n"
        )
        self.prepare()
        version = self.catalog.search("limits.csv")[0]["version"]
        spec = Query(select=["c1", "c2"])
        result = execute(self.catalog, version, spec)
        self.assertTrue(result["truncated"])
        self.assertEqual(
            result["rows"],
            [
                {"c1": 0, "c2": "first\nline", "source_record": 1},
                {"c1": None, "c2": "second", "source_record": 2},
            ],
        )
        result = execute(self.catalog, version, Query(select=["SUM(c1) / MIN(c1)"]))
        self.assertEqual(result["rows"], [{"m1": None, "matched_records": 3}])
