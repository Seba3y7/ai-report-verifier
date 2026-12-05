"""Report writers.

Two writers produce the narrative:

* ``offline`` - a deterministic template writer using the standard library only.
  It is the default and needs no network or API key.
* ``openai`` - an OpenAI-compatible chat completion. It is used only when a key
  is supplied (``OPENAI_API_KEY`` or ``--api-key``), and its output goes through
  exactly the same verification as the offline writer.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .compute import Metric


class LLMError(RuntimeError):
    """Raised when the remote writer cannot produce a report."""


def _by_key(metrics: list) -> dict:
    return {metric.key: metric for metric in metrics}


def offline_report(metrics: list) -> str:
    """Build a markdown report from the metrics, citing only computed figures."""
    m = _by_key(metrics)
    region_rows = [metric for metric in metrics if metric.key.startswith("revenue_")]
    lines = [
        "# Regional sales report",
        "",
        "## Headline",
        "",
        (
            f"Completed orders brought in {m['total_revenue'].display} of revenue across "
            f"{m['order_count'].display} orders and {m['units_sold'].display} units, "
            f"an average order value of {m['average_order_value'].display}."
        ),
        "",
        "## Regions",
        "",
        (
            f"{m['best_region'].display} was the highest-revenue region at "
            f"{m['best_region_revenue'].display}, or {m['best_region_share'].display} of total revenue."
        ),
        "",
        "| Region | Revenue |",
        "| --- | --- |",
    ]
    for metric in region_rows:
        region = metric.label.replace("Revenue in ", "")
        lines.append(f"| {region} | {metric.display} |")
    lines += [
        "",
        "## Product",
        "",
        (
            f"{m['top_product'].display} was the highest-revenue product at "
            f"{m['top_product_revenue'].display}."
        ),
        "",
        "## Trend",
        "",
    ]
    if "month_over_month_growth" in m:
        growth = m["month_over_month_growth"]
        change = "increase" if growth.value >= 0 else "decrease"
        lines.append(
            f"Revenue in {m['latest_month'].display} was "
            f"{m['latest_month_revenue'].display}, an {change} of {growth.display} "
            f"on {m['previous_month_revenue'].display} in "
            f"{m['previous_month'].display}."
        )
    else:
        lines.append("The data covers a single month, so no month-over-month change is reported.")
    lines += [
        "",
        "## Refunds",
        "",
        (
            f"{m['refunded_orders'].display} orders were refunded, worth "
            f"{m['refunded_revenue'].display} at list price. Refunded orders are excluded "
            "from the revenue figures above."
        ),
        "",
        "_All figures above are computed from the source data; none are written by the model._",
        "",
    ]
    return "\n".join(lines)


SYSTEM_PROMPT = (
    "You are a data analyst writing a short markdown report. Use only the figures "
    "in the supplied metrics. Do not calculate new numbers, do not estimate, and do "
    "not mention any figure that is not in the metrics. Every number you write must "
    "appear in the metrics exactly as given in its display field."
)


def build_prompt(metrics: list) -> str:
    payload = [
        {"label": metric.label, "value": metric.value, "display": metric.display, "kind": metric.kind}
        for metric in metrics
    ]
    return (
        "Write a markdown report with sections: Headline, Regions, Product, Trend, Refunds. "
        "Cite the figures using their display strings. Keep it under 250 words.\n\n"
        "Metrics:\n" + json.dumps(payload, indent=2)
    )


def openai_report(metrics: list, api_key: str, model: str, base_url: str) -> str:
    body = json.dumps(
        {
            "model": model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_prompt(metrics)},
            ],
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise LLMError(f"LLM request failed with HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise LLMError(f"LLM request failed: {exc}") from exc
    try:
        return payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError("LLM response did not contain a chat completion") from exc


def write_report(metrics: list, provider: str = "offline", api_key: str | None = None,
                 model: str | None = None, base_url: str | None = None) -> tuple:
    """Return ``(markdown, writer_name)`` for the chosen provider."""
    if provider == "offline":
        return offline_report(metrics), "offline-template"
    if provider == "openai":
        key = api_key or os.environ.get("OPENAI_API_KEY")
        if not key:
            raise LLMError("provider 'openai' needs an API key (OPENAI_API_KEY or --api-key)")
        return (
            openai_report(
                metrics,
                api_key=key,
                model=model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
                base_url=base_url or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            ),
            "openai-compatible",
        )
    raise LLMError(f"unknown provider: {provider}")
