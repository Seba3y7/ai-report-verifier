"""Pipeline: dataset -> figures -> narrative -> verification."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .compute import compute_metrics, load_dataset
from .llm import write_report
from .verify import verify_report


@dataclass
class PipelineResult:
    report: str
    verification: object
    writer: str
    metrics: list


def generate_report(data_path: str | Path, provider: str = "offline", **llm_kwargs) -> PipelineResult:
    dataset = load_dataset(data_path)
    metrics = compute_metrics(dataset)
    report, writer = write_report(metrics, provider=provider, **llm_kwargs)
    result = verify_report(report, metrics, context_numbers=dataset.years())
    return PipelineResult(report=report, verification=result, writer=writer, metrics=metrics)


def write_outputs(result: PipelineResult, report_path: str | Path,
                  verification_path: str | Path | None = None, block_on_mismatch: bool = True) -> dict:
    """Write the report and verification result; return the paths that were written."""
    report_path = Path(report_path)
    written = {}
    if result.verification.ok or not block_on_mismatch:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(result.report, encoding="utf-8")
        written["report"] = str(report_path)
    else:
        rejected = report_path.with_suffix(".rejected" + report_path.suffix)
        rejected.parent.mkdir(parents=True, exist_ok=True)
        rejected.write_text(result.report, encoding="utf-8")
        written["rejected_report"] = str(rejected)
    if verification_path:
        verification_path = Path(verification_path)
        verification_path.parent.mkdir(parents=True, exist_ok=True)
        verification_path.write_text(
            json.dumps(result.verification.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        written["verification"] = str(verification_path)
    return written
