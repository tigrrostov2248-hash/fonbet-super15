import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "super15_analytics.py"
SPEC = importlib.util.spec_from_file_location("super15_analytics", MODULE_PATH)
analytics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(analytics)


class DateBatchTests(unittest.TestCase):
    def test_draws_on_same_date_share_one_batch(self):
        draws = [
            {"number": 1, "date": "2026-12-20"},
            {"number": 2, "date": "2026-12-20"},
            {"number": 3, "date": "2026-12-21"},
        ]
        batches = analytics.group_draws_by_date(draws)
        self.assertEqual([[d["number"] for d in batch] for batch in batches], [[1, 2], [3]])

    def test_date_batches_keep_chronological_input_order(self):
        draws = [
            {"number": 1, "date": "2026-12-20"},
            {"number": 2, "date": "2026-12-21"},
            {"number": 3, "date": "2026-12-22"},
        ]
        batches = analytics.group_draws_by_date(draws)
        self.assertEqual(len(batches), 3)
        self.assertEqual([batch[0]["date"] for batch in batches],
                         ["2026-12-20", "2026-12-21", "2026-12-22"])

    def test_empty_input_returns_no_batches(self):
        self.assertEqual(analytics.group_draws_by_date([]), [])


if __name__ == "__main__":
    unittest.main()
