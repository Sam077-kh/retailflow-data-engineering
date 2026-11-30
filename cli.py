"""Command-line interface: python -m retailflow.cli {generate,run,check,report}."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from retailflow.generator import generate_sources
from retailflow.pipeline import quality_checks, report, run_pipeline


def main(argv=None):
    parser = argparse.ArgumentParser(description="RetailFlow ETL pipeline")
    parser.add_argument("command", choices=["generate", "run", "check", "report", "all"])
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--db", type=Path, default=Path("data/retailflow.db"))
    parser.add_argument("--rows", type=int, default=1200)
    args = parser.parse_args(argv)
    if args.command in {"generate", "all"}:
        print("Generated:", json.dumps(generate_sources(args.raw_dir, row_count=args.rows), indent=2))
    if args.command in {"run", "all"}:
        print("Pipeline:", json.dumps(run_pipeline(args.raw_dir, args.db), indent=2))
    if args.command in {"check", "all"}:
        result = quality_checks(args.db)
        print("Quality checks:", json.dumps(result, indent=2))
        if not all(result.values()):
            raise SystemExit(1)
    if args.command in {"report", "all"}:
        print("Report:", json.dumps(report(args.db), indent=2))


if __name__ == "__main__":
    main()
