"""Explicit ownership-checked orphan cleanup; never a conversational tool."""

import argparse
import asyncio
import json
import re
import shutil

from qdrant_client import QdrantClient

from .config import Settings
from .documents import workspace_id
from .temporal import TemporalAdapter, TemporalIntegrityError


async def run(args):
    settings = Settings.load()
    if not re.fullmatch(r"[0-9a-f]{32}", args.generation):
        raise ValueError(
            "Generation must be the exact 32-character ID in its build journal"
        )
    # Respect the same embedded lock as the CLI; no concurrent state mutation.
    qdrant = QdrantClient(path=str(settings.state / "qdrant"))
    adapter = None
    try:
        protected = []
        for filename in ("index.json", "previous-index.json"):
            path = settings.state / filename
            if path.exists():
                temporal = json.loads(path.read_text()).get("temporal", {})
                if temporal.get("generation_id") == args.generation:
                    raise TemporalIntegrityError(
                        "Generation is active or retained; cleanup refused"
                    )
                protected.append(temporal.get("graph_name"))
        directory = settings.state / "generations" / args.generation
        journal = json.loads((directory / "journal.json").read_text())
        workspace = workspace_id(settings.state)
        expected_name = (
            f"{settings.graph_namespace}_{workspace.replace('-', '')}_{args.generation}"
        )
        if (
            journal["workspace"] != workspace
            or journal["generation_id"] != args.generation
            or journal["graph_name"] != expected_name
        ):
            raise TemporalIntegrityError(
                "Journal ownership or namespace mismatch; cleanup refused"
            )
        adapter = TemporalAdapter(
            settings, expected_name, workspace, args.generation, 3
        )
        async with asyncio.timeout(settings.graph_query_timeout):
            await adapter.open()
            if args.apply:
                await adapter.delete_owned(protected)
                shutil.rmtree(directory)
                print("Owned orphan graph and generation artifacts deleted.")
            else:
                print(
                    "Owned orphan candidate: "
                    + expected_name
                    + "; rerun with --apply after review."
                )
    finally:
        if adapter:
            await adapter.close()
        qdrant.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generation", required=True)
    parser.add_argument("--apply", action="store_true")
    try:
        asyncio.run(run(parser.parse_args()))
    except Exception as error:  # noqa: BLE001 -- CLI failures must never expose provider credentials or payloads.
        # Do not expose database credentials or arbitrary upstream payloads.
        raise SystemExit(
            f"Cleanup refused or failed ({type(error).__name__}). Check ownership, active/retained manifests and service availability."
        ) from None


if __name__ == "__main__":
    main()
