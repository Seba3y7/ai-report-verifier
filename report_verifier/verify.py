"""Check every number in a generated report against the computed figures.

The check is deliberately mechanical: numbers are extracted from the prose and
matched against the metric values within a small tolerance. A number that does
not match any computed figure is reported as unsupported, and a required figure
that never appears is reported as missing. This catches fabricated or
mis-rounded figures; it does not judge whether the prose is sensible.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .compute import Metric

NUMBER_RE = re.compile(r"[-+]?\$?\d[\d,]*(?:\.\d+)?%?")
ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
MONTH_RE = re.compile(r"\b\d{4}-\d{2}\b")
LIST_MARKER_RE = re.compile(r"(?m)^\s*(?:[-*+]\s+)?\d{1,2}[.)]\s")

REL_TOLERANCE = 0.005
ABS_TOLERANCE = 0.01

INCREASE_WORDS = ("increas", "grew", "grow", "rose", "rise", "gain", "climb")
DECREASE_WORDS = ("decreas", "declin", "fell", "fall", "drop", "lower", "shrank", "shrink", "down")


@dataclass
class NumberToken:
    raw: str
    value: float
    start: int
    end: int
    context: str


@dataclass
class Finding:
    kind: str  # unsupported_number | missing_metric | direction_mismatch
    detail: str
    raw: str = ""
    context: str = ""


@dataclass
class VerificationResult:
    ok: bool
    numbers_checked: int
    numbers_matched: int
    findings: list
    metrics: list

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "numbers_checked": self.numbers_checked,
            "numbers_matched": self.numbers_matched,
            "findings": [
                {"kind": f.kind, "detail": f.detail, "raw": f.raw, "context": f.context}
                for f in self.findings
            ],
            "metrics": self.metrics,
        }

    def render(self) -> str:
        status = "PASSED" if self.ok else "FAILED"
        lines = [
            f"Verification {status}: {self.numbers_matched}/{self.numbers_checked} numbers matched a computed figure."
        ]
        if not self.findings:
            lines.append("No unsupported numbers, missing figures or direction mismatches.")
        for finding in self.findings:
            lines.append(f"- [{finding.kind}] {finding.detail}")
            if finding.context:
                lines.append(f"  context: ...{finding.context}...")
        return "\n".join(lines)


def _normalise(raw: str) -> float | None:
    cleaned = raw.replace("$", "").replace(",", "").replace("%", "").replace("+", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _mask(text: str) -> str:
    """Blank out spans that are not claims about the data, keeping offsets stable."""
    masked = ISO_DATE_RE.sub(lambda m: " " * len(m.group(0)), text)
    masked = MONTH_RE.sub(lambda m: " " * len(m.group(0)), masked)
    return LIST_MARKER_RE.sub(lambda m: " " * len(m.group(0)), masked)


def extract_numbers(text: str) -> list:
    masked = _mask(text)
    tokens = []
    for match in NUMBER_RE.finditer(masked):
        value = _normalise(match.group(0))
        if value is None:
            continue
        start, end = match.span()
        tokens.append(
            NumberToken(
                raw=text[start:end],
                value=value,
                start=start,
                end=end,
                context=text[max(0, start - 60) : min(len(text), end + 60)].replace("\n", " ").strip(),
            )
        )
    return tokens


def _matches(token_value: float, metric: Metric) -> bool:
    if metric.value is None:
        return False
    if metric.kind == "count":
        return abs(token_value - metric.value) < 1e-9
    return abs(token_value - metric.value) <= max(ABS_TOLERANCE, REL_TOLERANCE * abs(metric.value))


def _sentences(text: str) -> list:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def verify_report(report_text: str, metrics: list, context_numbers=()) -> VerificationResult:
    """Return a verification result for ``report_text`` against ``metrics``."""
    numeric_metrics = [m for m in metrics if m.value is not None and m.kind != "text"]
    text_metrics = [m for m in metrics if m.kind == "text"]

    allowed_context = {float(n) for n in context_numbers}
    tokens = extract_numbers(report_text)

    findings = []
    matched_keys = set()
    matched_tokens = 0

    for token in tokens:
        hits = [m for m in numeric_metrics if _matches(token.value, m)]
        if hits:
            matched_tokens += 1
            for metric in hits:
                matched_keys.add(metric.key)
            continue
        if token.value in allowed_context:
            matched_tokens += 1
            continue
        findings.append(
            Finding(
                kind="unsupported_number",
                detail=f"{token.raw} does not match any computed figure",
                raw=token.raw,
                context=token.context,
            )
        )

    lowered = report_text.lower()
    for metric in text_metrics:
        if metric.required and metric.display.lower() not in lowered:
            findings.append(
                Finding(
                    kind="missing_metric",
                    detail=f"required figure not mentioned: {metric.label} ({metric.display})",
                    raw=metric.display,
                )
            )
    for metric in numeric_metrics:
        if metric.required and metric.key not in matched_keys:
            findings.append(
                Finding(
                    kind="missing_metric",
                    detail=f"required figure not mentioned: {metric.label} ({metric.display})",
                    raw=metric.display,
                )
            )

    growth = next((m for m in metrics if m.key == "month_over_month_growth"), None)
    if growth is not None and growth.value is not None:
        for sentence in _sentences(report_text):
            if growth.display not in sentence:
                continue
            low = sentence.lower()
            says_up = any(word in low for word in INCREASE_WORDS)
            says_down = any(word in low for word in DECREASE_WORDS)
            if growth.value < 0 and says_up and not says_down:
                findings.append(
                    Finding(
                        kind="direction_mismatch",
                        detail=f"prose says revenue increased but the computed change is {growth.display}",
                        raw=growth.display,
                        context=sentence.strip(),
                    )
                )
            if growth.value > 0 and says_down and not says_up:
                findings.append(
                    Finding(
                        kind="direction_mismatch",
                        detail=f"prose says revenue fell but the computed change is {growth.display}",
                        raw=growth.display,
                        context=sentence.strip(),
                    )
                )

    return VerificationResult(
        ok=not findings,
        numbers_checked=len(tokens),
        numbers_matched=matched_tokens,
        findings=findings,
        metrics=[m.to_dict() for m in metrics],
    )
