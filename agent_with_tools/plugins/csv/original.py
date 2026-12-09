"""Write the authorized, immutable bytes for a version to standard output."""

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from ...harness.config import ROOT, local_principal
from .catalog import Catalog, catalog_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env", override=False)
    state = Path(os.getenv("RAG_STATE_DIR", str(ROOT / ".rag")))
    principal = local_principal()
    data = Catalog(Path.cwd(), principal, catalog_path(state, principal)).original(
        args.version
    )
    sys.stdout.buffer.write(data)


if __name__ == "__main__":
    main()
