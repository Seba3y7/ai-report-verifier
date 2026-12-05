import tempfile
import unittest
from pathlib import Path

from report_verifier.compute import compute_metrics, load_dataset
from report_verifier.verify import extract_numbers, verify_report

FIXTURE = """order_id,order_date,region,product,units,unit_price_usd,refunded
A1,2026-01-05,Cairo,Widget,2,10.00,0
A2,2026-01-06,Giza,Gadget,1,5.00,0
A3,2026-02-03,Cairo,Widget,3,10.00,0
A4,2026-02-04,Giza,Gadget,1,5.00,1
"""

GOOD = """# Report

Revenue was $55.00 across 3 orders and 6 units, an average order value of $18.33.
Cairo led with $50.00, or 90.9% of revenue. Widget brought in $50.00.
Revenue in 2026-02 was $30.00, an increase of 20.0% on $25.00 in 2026-01.
1 order was refunded, worth $5.00.
"""


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / "sales.csv"
        path.write_text(FIXTURE, encoding="utf-8")
        self.metrics = compute_metrics(load_dataset(path))

    def kinds(self, text):
        return [finding.kind for finding in verify_report(text, self.metrics).findings]

    def test_good_report_passes(self):
        result = verify_report(GOOD, self.metrics)
        self.assertTrue(result.ok, result.findings)
        self.assertEqual(result.findings, [])

    def test_changed_figure_is_flagged(self):
        text = GOOD.replace("$55.00", "$58.00")
        result = verify_report(text, self.metrics)
        self.assertFalse(result.ok)
        self.assertIn("unsupported_number", [f.kind for f in result.findings])
        self.assertTrue(any("$58.00" in f.raw for f in result.findings))

    def test_small_rounding_still_matches_but_large_drift_does_not(self):
        self.assertTrue(verify_report(GOOD.replace("$55.00", "$55.00"), self.metrics).ok)
        self.assertTrue(verify_report(GOOD.replace("$55.00", "$55.01"), self.metrics).ok)
        self.assertFalse(verify_report(GOOD.replace("$55.00", "$55.60"), self.metrics).ok)

    def test_count_must_match_exactly(self):
        self.assertFalse(verify_report(GOOD.replace("6 units", "7 units"), self.metrics).ok)

    def test_missing_figure_is_flagged(self):
        text = GOOD.replace("1 order was refunded, worth $5.00.", "Refunds were minimal.")
        kinds = self.kinds(text)
        self.assertIn("missing_metric", kinds)

    def test_wrong_direction_is_flagged(self):
        text = GOOD.replace("an increase of 20.0%", "a decrease of 20.0%")
        self.assertIn("direction_mismatch", self.kinds(text))

    def test_dates_and_month_tokens_are_not_treated_as_figures(self):
        result = verify_report(GOOD, self.metrics)
        self.assertTrue(result.ok)
        values = [token.value for token in extract_numbers(GOOD)]
        self.assertNotIn(2026.0, values)

    def test_list_markers_are_ignored(self):
        text = GOOD + "\n1. First point\n2. Second point\n"
        self.assertTrue(verify_report(text, self.metrics).ok)

    def test_thousands_separators_and_percent_are_parsed(self):
        values = {token.value for token in extract_numbers("$1,234.50 and 12.5% and -3.0%")}
        self.assertEqual(values, {1234.5, 12.5, -3.0})

    def test_finding_carries_context(self):
        result = verify_report(GOOD.replace("$55.00", "$58.00"), self.metrics)
        finding = next(f for f in result.findings if f.kind == "unsupported_number")
        self.assertIn("Revenue", finding.context)


if __name__ == "__main__":
    unittest.main()
