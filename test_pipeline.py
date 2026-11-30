"""End-to-end and boundary tests with temporary source/warehouse files."""
import csv
import sqlite3
import tempfile
import unittest
from pathlib import Path

from retailflow.generator import generate_sources
from retailflow.pipeline import _cents, quality_checks, report, run_pipeline


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.raw = self.base / "raw"
        self.db = self.base / "warehouse.db"
        generate_sources(self.raw, row_count=100)

    def test_expected_invalid_and_duplicate_rows(self):
        result = run_pipeline(self.raw, self.db)
        self.assertEqual(result["source_rows"], 101)
        self.assertEqual(result["accepted_rows"], 97)
        self.assertEqual(result["rejected_rows"], 3)
        self.assertEqual(result["duplicate_rows"], 1)
        self.assertEqual(result["fact_count"], 97)
        self.assertTrue(all(quality_checks(self.db).values()))

    def test_rerun_is_idempotent(self):
        run_pipeline(self.raw, self.db)
        before = report(self.db)
        rerun = run_pipeline(self.raw, self.db)
        after = report(self.db)
        self.assertEqual(before["orders_in_warehouse"], after["orders_in_warehouse"])
        self.assertEqual(before["total_revenue"], after["total_revenue"])
        self.assertEqual(rerun["fact_count"], 97)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM pipeline_runs").fetchone()[0], 2)

    def test_bad_discount_gets_quarantined(self):
        path = self.raw / "orders.csv"
        with path.open(newline="") as fp:
            rows = list(csv.DictReader(fp))
            columns = list(rows[0])
        rows[4]["discount_pct"] = "120"
        with path.open("w", newline="") as fp:
            writer = csv.DictWriter(fp, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
        summary = run_pipeline(self.raw, self.db)
        self.assertEqual(summary["rejected_rows"], 4)
        self.assertEqual(summary["accepted_rows"], 96)

    def test_cancelled_order_has_zero_revenue(self):
        run_pipeline(self.raw, self.db)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("""SELECT COUNT(*) FROM fact_orders
                WHERE order_status='cancelled' AND net_revenue_cents!=0""").fetchone()[0], 0)

    def test_money_conversion(self):
        self.assertEqual(_cents("10.20"), 1020)
        self.assertEqual(_cents("0.015"), 2)
        with self.assertRaises(ValueError):
            _cents("-1")


if __name__ == "__main__":
    unittest.main()
