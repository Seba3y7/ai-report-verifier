"""Command line entry point."""

from __future__ import annotations

import argparse
import json
import sys

from .compute import compute_metrics, load_dataset
from .generate import generate_report, write_outputs
from .llm import LLMError
from .verify import verify_report


def _add_llm_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--provider", choices=("offline", "openai"), default="offline",
                        help="report writer to use (default: offline)")
    parser.add_argument("--api-key", default=None, help="API key for the openai provider")
    parser.add_argument("--model", default=None, help="model name for the openai provider")
    parser.add_argument("--base-url", default=None, help="base URL for the openai provider")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="report_verifier",
        description="Generate a sales report and check every number in it against the data.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="generate a report and verify it")
    run.add_argument("--data", required=True, help="path to the sales CSV")
    run.add_argument("--out", default="reports/report.md", help="where to write the report")
    run.add_argument("--verification", default=None, help="optional path for the verification JSON")
    run.add_argument("--on-mismatch", choices=("block", "flag"), default="block",
                     help="block: do not write the report if verification fails; flag: write it anyway")
    _add_llm_options(run)

    check = sub.add_parser("verify", help="verify an existing report against the data")
    check.add_argument("--data", required=True, help="path to the sales CSV")
    check.add_argument("--report", required=True, help="path to a markdown report to check")
    check.add_argument("--json", action="store_true", help="print the result as JSON")

    metrics = sub.add_parser("metrics", help="print the computed metrics as JSON")
    metrics.add_argument("--data", required=True, help="path to the sales CSV")

    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    try:
        if args.command == "metrics":
            dataset = load_dataset(args.data)
            print(json.dumps([m.to_dict() for m in compute_metrics(dataset)], indent=2))
            return 0

        if args.command == "verify":
            dataset = load_dataset(args.data)
            metrics = compute_metrics(dataset)
            report_text = open(args.report, encoding="utf-8").read()
            result = verify_report(report_text, metrics, context_numbers=dataset.years())
            if args.json:
                print(json.dumps(result.to_dict(), indent=2))
            else:
                print(result.render())
            return 0 if result.ok else 1

        if args.command == "run":
            result = generate_report(
                args.data,
                provider=args.provider,
                api_key=args.api_key,
                model=args.model,
                base_url=args.base_url,
            )
            written = write_outputs(
                result,
                args.out,
                args.verification,
                block_on_mismatch=args.on_mismatch == "block",
            )
            print(f"writer: {result.writer}")
            print(result.verification.render())
            for label, path in written.items():
                print(f"{label}: {path}")
            return 0 if result.verification.ok else 1
    except (ValueError, OSError, LLMError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    return 2
