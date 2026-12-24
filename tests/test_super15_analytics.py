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



class ProbabilityVectorValidationTests(unittest.TestCase):
    def test_valid_vectors_are_normalized_to_one_hundred_percent(self):
        for values in ([47, 28, 25], [48, 26, 24], [39, 29, 32]):
            normalized = analytics.norm(list(values))
            self.assertIsNotNone(normalized)
            self.assertAlmostEqual(sum(normalized), 1.0, places=12)

    def test_invalid_vectors_are_rejected(self):
        for values in (None, [], [50, 50], [50, None, 50], [-1, 50, 51],
                       [101, 0, 0], [10, 10, 10], [50, 30, 9]):
            self.assertIsNone(analytics.norm(values))


class QuoteProvenanceTests(unittest.TestCase):
    def test_unverified_quotes_are_not_predictive_inputs(self):
        self.assertFalse(analytics.is_verified_pre_match_quote({
            "startAt": "2026-12-26T15:00:00Z",
            "bookmaker": [50, 30, 20],
        }, "bookmaker"))

    def test_explicit_capture_before_kickoff_is_eligible(self):
        match = {
            "startAt": "2026-12-26T15:00:00Z",
            "bookmakerCapturedAt": "2026-12-26T14:59:00Z",
        }
        self.assertTrue(analytics.is_verified_pre_match_quote(match, "bookmaker"))

    def test_capture_at_or_after_kickoff_is_not_eligible(self):
        match = {
            "startAt": "2026-12-26T15:00:00Z",
            "bookmakerCapturedAt": "2026-12-26T15:00:00Z",
        }
        self.assertFalse(analytics.is_verified_pre_match_quote(match, "bookmaker"))

if __name__ == "__main__":
    unittest.main()


class CompletedDrawEligibilityTests(unittest.TestCase):
    def test_only_fully_resolved_15_match_draws_train(self):
        from scripts.super15_analytics import is_completed_draw
        def draw(status, resolved):
            return {"status": status, "matches": [{"result": (("1", "X", "2")[i % 3] if i < resolved else None)} for i in range(15)]}
        self.assertTrue(is_completed_draw(draw("completed", 15)))
        self.assertFalse(is_completed_draw(draw("partial", 14)))
        self.assertFalse(is_completed_draw(draw("ongoing", 15)))
        self.assertFalse(is_completed_draw(draw("upcoming", 0)))
        self.assertTrue(is_completed_draw(draw("", 15)))
        self.assertFalse(is_completed_draw({"status": "completed", "matches": [{}] * 14}))
