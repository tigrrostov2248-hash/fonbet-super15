import unittest

from scripts.super15_analytics import is_completed_draw


def make_draw(status, resolved):
    matches = []
    for index in range(15):
        matches.append({
            "result": ("1", "X", "2")[index % 3] if index < resolved else None
        })
    return {"status": status, "matches": matches}


class CompletedDrawEligibilityTests(unittest.TestCase):
    def test_only_fully_resolved_draws_update_history(self):
        self.assertTrue(is_completed_draw(make_draw("completed", 15)))
        self.assertFalse(is_completed_draw(make_draw("partial", 14)))
        self.assertFalse(is_completed_draw(make_draw("ongoing", 15)))
        self.assertFalse(is_completed_draw(make_draw("upcoming", 0)))

    def test_missing_status_is_accepted_only_when_all_15_results_exist(self):
        complete = make_draw("", 15)
        partial = make_draw("", 14)
        self.assertTrue(is_completed_draw(complete))
        self.assertFalse(is_completed_draw(partial))

    def test_invalid_or_incomplete_match_arrays_are_rejected(self):
        self.assertFalse(is_completed_draw({"status": "completed", "matches": []}))
        self.assertFalse(is_completed_draw({"status": "completed", "matches": [{}] * 14}))
        self.assertFalse(is_completed_draw(None))


if __name__ == "__main__":
    unittest.main()
