import tempfile
import unittest
from pathlib import Path

from report_verifier.compute import compute_metrics, load_dataset, metrics_by_key

FIXTURE = """order_id,order_date,region,product,units,unit_price_usd,refunded
A1,2026-01-05,Cairo,Widget,2,10.00,0
A2,2026-01-06,Giza,Gadget,1,5.00,0
A3,2026-02-03,Cairo,Widget,3,10.00,0
A4,2026-02-04,Giza,Gadget,1,5.00,1
"""


def fixture_path(tmp: str, text: str = FIXTURE) -> Path:
    path = Path(tmp) / "sales.csv"
    path.write_text(text, encoding="utf-8")
    return path


class ComputeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def metrics(self, text: str = FIXTURE) -> dict:
        return metrics_by_key(compute_metrics(load_dataset(fixture_path(self.tmp.name, text))))

    def test_headline_figures(self):
        m = self.metrics()
        self.assertEqual(m["total_revenue"].value, 55.0)
        self.assertEqual(m["order_count"].value, 3.0)
        self.assertEqual(m["units_sold"].value, 6.0)
        self.assertEqual(m["average_order_value"].value, 18.33)

    def test_refunded_rows_are_excluded_from_revenue(self):
        m = self.metrics()
        self.assertEqual(m["refunded_revenue"].value, 5.0)
        self.assertEqual(m["refunded_orders"].value, 1.0)

    def test_region_and_product_winners(self):
        m = self.metrics()
        self.assertEqual(m["best_region"].display, "Cairo")
        self.assertEqual(m["best_region_revenue"].value, 50.0)
        self.assertEqual(m["best_region_share"].value, 90.9)
        self.assertEqual(m["top_product"].display, "Widget")
        self.assertEqual(m["top_product_revenue"].value, 50.0)

    def test_month_over_month_growth(self):
        m = self.metrics()
        self.assertEqual(m["previous_month_revenue"].value, 25.0)
        self.assertEqual(m["latest_month_revenue"].value, 30.0)
        self.assertEqual(m["month_over_month_growth"].value, 20.0)
        self.assertEqual(m["month_over_month_growth"].display, "20.0%")

    def test_years_used_for_context_allowlist(self):
        dataset = load_dataset(fixture_path(self.tmp.name))
        self.assertEqual(dataset.years(), [2026])

    def test_missing_column_is_rejected(self):
        bad = "order_id,order_date,region,product,units,refunded\nA1,2026-01-05,Cairo,Widget,2,0\n"
        with self.assertRaisesRegex(ValueError, "unit_price_usd"):
            load_dataset(fixture_path(self.tmp.name, bad))

    def test_non_numeric_units_is_rejected(self):
        bad = FIXTURE.replace(",2,10.00,", ",two,10.00,")
        with self.assertRaisesRegex(ValueError, "must be an integer"):
            load_dataset(fixture_path(self.tmp.name, bad))

    def test_bad_date_is_rejected(self):
        bad = FIXTURE.replace("2026-01-05", "05/01/2026")
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            load_dataset(fixture_path(self.tmp.name, bad))


if __name__ == "__main__":
    unittest.main()
