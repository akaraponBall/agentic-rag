"""Write the authorized, immutable bytes for a version to standard output."""

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from ..config import ROOT
from .catalog import Catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env", override=False)
    data = Catalog(Path.cwd(), f"uid-{os.getuid()}").original(args.version)
    sys.stdout.buffer.write(data)


if __name__ == "__main__":
    main()
