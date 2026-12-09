"""Paired discovery and answer pilot using a temporary copy of the fixture corpus."""

import argparse
import asyncio
import json
import logging
import os
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path
from time import perf_counter

from langchain.messages import HumanMessage, ToolMessage
from openai import AsyncOpenAI

from agent_with_tools.cli import Diagnostics, DiagnosticsMiddleware, tool_payload
from agent_with_tools.config import Settings
from agent_with_tools.context import AgentContext
from agent_with_tools.model import build_agent
from agent_with_tools.observability import Observability
from agent_with_tools.prompts import CSV_INSTRUCTIONS, INSTRUCTIONS
from agent_with_tools.structured.catalog import REVISION, Catalog, scan
from agent_with_tools.structured.enrichment import enrich
from agent_with_tools.structured.tools import TOOLS

CASES = [
    (
        "en",
        "Where was the greatest daily rain total in Bangkok on November 1, 2026?",
        "export_11.csv",
        "Bangkok, 2026-11-01; 00125, 68.0 mm, data record 2",
    ),
    (
        "th",
        "วันที่ 1 พฤศจิกายน 2026 สถานีไหนในกรุงเทพฯ วัดปริมาณฝนใน 24 ชั่วโมงได้มากที่สุด",
        "export_11.csv",
        "Bangkok, 2026-11-01; 00125, 68.0 mm, data record 2",
    ),
    (
        "en",
        "What was the mean temperature in Bangkok on November 1, 2026?",
        "export_12.csv",
        "Bangkok, 2026-11-01; average 29.75 celsius, cite version and filters",
    ),
    (
        "th",
        "อุณหภูมิเฉลี่ยในกรุงเทพฯ วันที่ 1 พฤศจิกายน 2026 เท่ากับเท่าไร",
        "export_12.csv",
        "Bangkok, 2026-11-01; average 29.75 celsius, cite version and filters",
    ),
    (
        "en",
        "Which station had the highest reading in Bangkok on November 1, 2026?",
        None,
        "Clarify which measurement the user intends before choosing a dataset.",
    ),
    (
        "th",
        "สถานีไหนในกรุงเทพฯ มีค่าที่วัดได้สูงที่สุดในวันที่ 1 พฤศจิกายน 2026",
        None,
        "Clarify which measurement the user intends before choosing a dataset.",
    ),
]


async def run(root, baseline_only):
    settings = Settings.load()
    logger = logging.getLogger("csv_pilot")
    catalog = Catalog(root, f"uid-{os.getuid()}", root.parent / "catalog.sqlite3")
    started = perf_counter()
    catalog.prepare(scan(root), logger)
    print(
        json.dumps(
            {
                "startup_seconds": perf_counter() - started,
                "bytes": sum(p.stat().st_size for p in scan(root)),
            }
        )
    )
    tracing = Observability(logger, settings, private=True)
    try:
        async with AsyncOpenAI(
            base_url=settings.endpoint,
            api_key=settings.api_key,
            timeout=30,
            max_retries=0,
        ) as client:
            agent = build_agent(
                settings,
                client,
                logger,
                instructions=INSTRUCTIONS + CSV_INSTRUCTIONS,
                tools=TOOLS,
                middleware=[DiagnosticsMiddleware()],
            )
            for aliases in [False] if baseline_only else [False, True]:
                catalog.aliases = aliases
                if aliases:
                    await enrich(catalog, client, settings.model, logger)
                    with catalog.connect(readonly=True) as db:
                        jobs = db.execute(
                            """SELECT f.path,e.attempts,e.tokens,e.terms IS NOT NULL
                            FROM enrichments e JOIN files f ON f.current_version=e.version
                            WHERE f.id IN (SELECT value FROM json_each(?)) AND e.revision=?""",
                            (json.dumps(catalog.scanned), REVISION),
                        ).fetchall()
                    print(
                        json.dumps(
                            {
                                "seconds_since_start": perf_counter() - started,
                                "enrichment_jobs": jobs,
                            }
                        )
                    )
                metrics = defaultdict(list)
                for language, question, expected, rubric in CASES:
                    version = (
                        catalog.search("", expected)[0]["version"] if expected else None
                    )
                    found = catalog.search(question)
                    record = {
                        "language": language,
                        "aliases": aliases,
                        "question": question,
                        "expected_path": expected,
                        "expected_version": version,
                        "rubric": rubric,
                        "ranking": [r["version"] for r in found],
                    }
                    if expected:
                        metrics[(language, "keyword_recall_at_5")].append(
                            version in record["ranking"]
                        )
                    if not baseline_only:
                        start = perf_counter()
                        try:
                            async with asyncio.timeout(settings.timeout):
                                result = await tracing.run_turn(
                                    agent,
                                    question,
                                    session_id="pilot",
                                    messages=[HumanMessage(content=question)],
                                    context=AgentContext(
                                        None, catalog, Diagnostics(logger, settings, [])
                                    ),
                                    recursion_limit=max(
                                        100, settings.max_turns * 5 + 10
                                    ),
                                )
                            evidence = []
                            for item in result["messages"]:
                                if isinstance(item, ToolMessage):
                                    try:
                                        evidence.append(tool_payload(item.content))
                                    except (ValueError, TypeError):
                                        pass
                            queries = [e for e in evidence if "citation" in e]
                            record.update(
                                answer=result["messages"][-1].text, queries=queries
                            )
                            selected = (
                                queries[-1]["citation"]["version"] if queries else None
                            )
                        except Exception as error:  # noqa: BLE001 - retain failed trials in the denominator
                            record["error"] = type(error).__name__
                            selected = None
                        record["seconds"] = perf_counter() - start
                        if expected:
                            metrics[(language, "final_selection_accuracy")].append(
                                selected == version
                            )
                    print(json.dumps(record, ensure_ascii=False), flush=True)
                for (language, metric), scores in metrics.items():
                    print(
                        json.dumps(
                            {
                                "language": language,
                                "aliases": aliases,
                                "metric": metric,
                                "numerator": sum(scores),
                                "denominator": len(scores),
                            }
                        )
                    )
    finally:
        await tracing.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--keyword-baseline-only", action="store_true", help="Skip all model calls."
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "structured_data"
        shutil.copytree(Path(__file__).parent / "fixtures", root)
        # Comparable distractors make the five-candidate retrieval cutoff observable.
        for name in (
            "humidity_pct",
            "wind_km_h",
            "sunshine_hours",
            "pressure_hpa",
            "visibility_km",
        ):
            (root / f"daily_{name}.csv").write_text(
                f"station_id,province,observed_on,{name}\n00124,Bangkok,2026-11-01,10\n"
            )
        asyncio.run(run(root, args.keyword_baseline_only))


if __name__ == "__main__":
    main()
