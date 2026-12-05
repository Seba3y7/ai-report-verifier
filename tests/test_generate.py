import tempfile
import unittest
from pathlib import Path

from report_verifier.compute import compute_metrics, load_dataset
from report_verifier.generate import PipelineResult, generate_report, write_outputs
from report_verifier.verify import verify_report

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "regional_sales_2026.csv"


class GenerateTests(unittest.TestCase):
    def test_pipeline_passes_on_the_sample_data(self):
        result = generate_report(DATA)
        self.assertTrue(result.verification.ok, result.verification.findings)
        self.assertGreater(result.verification.numbers_checked, 0)
        total = next(m for m in result.metrics if m.key == "total_revenue")
        self.assertIn(total.display, result.report)

    def test_blocked_report_is_written_as_rejected(self):
        metrics = compute_metrics(load_dataset(DATA))
        bad_report = generate_report(DATA).report.replace("$", "$1")
        verification = verify_report(bad_report, metrics)
        self.assertFalse(verification.ok)
        result = PipelineResult(report=bad_report, verification=verification, writer="test", metrics=metrics)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.md"
            written = write_outputs(result, out, block_on_mismatch=True)
            self.assertNotIn("report", written)
            self.assertTrue(Path(written["rejected_report"]).exists())
            self.assertFalse(out.exists())

    def test_flag_mode_writes_the_report_anyway(self):
        metrics = compute_metrics(load_dataset(DATA))
        bad_report = generate_report(DATA).report.replace("$", "$1")
        verification = verify_report(bad_report, metrics)
        result = PipelineResult(report=bad_report, verification=verification, writer="test", metrics=metrics)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.md"
            written = write_outputs(result, out, block_on_mismatch=False)
            self.assertEqual(written["report"], str(out))
            self.assertTrue(out.exists())


if __name__ == "__main__":
    unittest.main()
