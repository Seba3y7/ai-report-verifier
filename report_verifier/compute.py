"""Deterministic figures computed from a sales CSV.

Every number that ends up in a generated report comes from here, so the
verification layer has one source of truth to compare the prose against.
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

REQUIRED_COLUMNS = (
    "order_id",
    "order_date",
    "region",
    "product",
    "units",
    "unit_price_usd",
    "refunded",
)

TRUE_VALUES = {"1", "true", "yes", "y"}


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    value: float | None
    display: str
    kind: str  # "currency" | "count" | "percent" | "text"
    required: bool = True

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "value": self.value,
            "display": self.display,
            "kind": self.kind,
            "required": self.required,
        }


@dataclass
class Dataset:
    rows: list
    months: list
    regions: list
    products: list

    def years(self) -> list:
        return sorted({int(row["order_date"][:4]) for row in self.rows})


def money(value: float) -> str:
    return f"${value:,.2f}"


def count(value: int) -> str:
    return f"{value:,}"


def pct(value: float) -> str:
    return f"{value:.1f}%"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def load_dataset(path: str | Path) -> Dataset:
    path = Path(path)
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = [h.strip() for h in (reader.fieldnames or [])]
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing:
            raise ValueError(f"{path}: missing required column(s): {', '.join(missing)}")
        rows = []
        for line_no, raw in enumerate(reader, start=2):
            row = {str(k).strip(): (v or "").strip() for k, v in raw.items() if k is not None}
            try:
                row["units"] = int(row["units"])
                row["unit_price_usd"] = float(row["unit_price_usd"])
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"{path}:{line_no}: units must be an integer and unit_price_usd a number"
                ) from exc
            if row["units"] <= 0:
                raise ValueError(f"{path}:{line_no}: units must be positive")
            if row["unit_price_usd"] < 0:
                raise ValueError(f"{path}:{line_no}: unit_price_usd must not be negative")
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["order_date"]):
                raise ValueError(f"{path}:{line_no}: order_date must be YYYY-MM-DD")
            row["refunded"] = row["refunded"].lower() in TRUE_VALUES
            rows.append(row)
    if not rows:
        raise ValueError(f"{path}: no data rows")
    return Dataset(
        rows=rows,
        months=sorted({r["order_date"][:7] for r in rows}),
        regions=sorted({r["region"] for r in rows}),
        products=sorted({r["product"] for r in rows}),
    )


def compute_metrics(dataset: Dataset) -> list:
    """Return the metrics a report may cite, each with a canonical display form."""
    sales = [r for r in dataset.rows if not r["refunded"]]
    if not sales:
        raise ValueError("no non-refunded rows: cannot compute revenue metrics")

    revenue_by_region = defaultdict(float)
    revenue_by_product = defaultdict(float)
    revenue_by_month = defaultdict(float)
    for row in sales:
        amount = row["units"] * row["unit_price_usd"]
        revenue_by_region[row["region"]] += amount
        revenue_by_product[row["product"]] += amount
        revenue_by_month[row["order_date"][:7]] += amount

    refunded = [r for r in dataset.rows if r["refunded"]]
    refunded_revenue = sum(r["units"] * r["unit_price_usd"] for r in refunded)

    total_revenue = sum(revenue_by_region.values())
    order_count = len({r["order_id"] for r in sales})
    units_sold = sum(r["units"] for r in sales)
    average_order_value = total_revenue / order_count

    best_region = max(revenue_by_region.items(), key=lambda item: (item[1], item[0]))[0]
    best_region_revenue = revenue_by_region[best_region]
    best_region_share = best_region_revenue / total_revenue * 100

    top_product = max(revenue_by_product.items(), key=lambda item: (item[1], item[0]))[0]
    top_product_revenue = revenue_by_product[top_product]

    metrics = [
        Metric("total_revenue", "Total revenue", round(total_revenue, 2), money(total_revenue), "currency"),
        Metric("order_count", "Completed orders", float(order_count), count(order_count), "count"),
        Metric("units_sold", "Units sold", float(units_sold), count(units_sold), "count"),
        Metric(
            "average_order_value",
            "Average order value",
            round(average_order_value, 2),
            money(average_order_value),
            "currency",
        ),
        Metric("refunded_revenue", "Refunded revenue", round(refunded_revenue, 2), money(refunded_revenue), "currency"),
        Metric("refunded_orders", "Refunded orders", float(len(refunded)), count(len(refunded)), "count"),
        Metric("best_region", "Highest-revenue region", None, best_region, "text"),
        Metric(
            "best_region_revenue",
            "Revenue in the highest-revenue region",
            round(best_region_revenue, 2),
            money(best_region_revenue),
            "currency",
        ),
        Metric(
            "best_region_share",
            "Share of revenue from the highest-revenue region",
            round(best_region_share, 1),
            pct(best_region_share),
            "percent",
        ),
        Metric("top_product", "Highest-revenue product", None, top_product, "text"),
        Metric(
            "top_product_revenue",
            "Revenue from the highest-revenue product",
            round(top_product_revenue, 2),
            money(top_product_revenue),
            "currency",
        ),
    ]

    months = sorted(revenue_by_month)
    if len(months) >= 2:
        latest, previous = months[-1], months[-2]
        latest_revenue = revenue_by_month[latest]
        previous_revenue = revenue_by_month[previous]
        growth = (
            (latest_revenue - previous_revenue) / previous_revenue * 100
            if previous_revenue
            else 0.0
        )
        metrics.extend(
            [
                Metric("latest_month", "Latest month in the data", None, latest, "text"),
                Metric("previous_month", "Previous month in the data", None, previous, "text", required=False),
                Metric(
                    "latest_month_revenue",
                    f"Revenue in {latest}",
                    round(latest_revenue, 2),
                    money(latest_revenue),
                    "currency",
                ),
                Metric(
                    "previous_month_revenue",
                    f"Revenue in {previous}",
                    round(previous_revenue, 2),
                    money(previous_revenue),
                    "currency",
                ),
                Metric(
                    "month_over_month_growth",
                    f"Month-over-month revenue change, {previous} to {latest}",
                    round(growth, 1),
                    pct(growth),
                    "percent",
                ),
            ]
        )

    for region in dataset.regions:
        metrics.append(
            Metric(
                f"revenue_{_slug(region)}",
                f"Revenue in {region}",
                round(revenue_by_region.get(region, 0.0), 2),
                money(revenue_by_region.get(region, 0.0)),
                "currency",
                required=False,
            )
        )

    return metrics


def metrics_by_key(metrics: list) -> dict:
    return {metric.key: metric for metric in metrics}
