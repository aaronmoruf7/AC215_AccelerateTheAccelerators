"""Download only: run with `python scripts/collect_sources.py` from the repository."""

import sys

from interviewer.ingest import main

if __name__ == "__main__":
    sys.argv.append("--collect-only")
    raise SystemExit(main())
