import unittest
from datetime import datetime, timezone

from scripts.super15_snapshots import append_snapshots, build_snapshot_records


class Super15SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.archive = {"draws": [{
            "id": 77, "number": 77, "date": "2026-12-26", "status": "upcoming",
            "matches": [
                {"order": 1, "name": "A — B", "home": "A", "away": "B",
                 "time": "26.12 18:00", "result": None,
                 "bookmaker": [40, 30, 30], "pool": [42, 30, 28]},
                {"order": 2, "name": "C — D", "home": "C", "away": "D",
                 "time": "26.12 20:00", "result": None,
                 "bookmaker": [40, 30, 30], "pool": []},
                {"order": 3, "name": "E — F", "home": "E", "away": "F",
                 "time": "26.12 21:00", "result": "1",
                 "bookmaker": [40, 30, 30], "pool": [40, 30, 30]}
            ]
        }, {
            "id": 76, "number": 76, "status": "completed",
            "matches": [{"order": 1, "result": "X", "bookmaker": [40, 30, 30], "pool": [40, 30, 30]}]
        }]}

    def test_captures_live_unresolved_quotes_and_marks_timezone_unverified(self):
        records = build_snapshot_records(self.archive, "2026-12-26T10:00:00+03:00")
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["capturedAt"], "2026-12-26T07:00:00+00:00")
        self.assertIsNone(records[0]["kickoffTimezone"])
        self.assertFalse(records[0]["provenance"]["eligibleForPredictiveBacktest"])
        self.assertIsNone(records[1]["pool"])

    def test_does_not_capture_completed_draws_or_resolved_matches(self):
        records = build_snapshot_records(self.archive, "2026-12-26T07:00:00Z")
        self.assertEqual([item["matchOrder"] for item in records], [1, 2])

    def test_append_is_idempotent_for_same_capture_draw_and_match(self):
        timestamp = "2026-12-26T07:00:00Z"
        first, added = append_snapshots(self.archive, {"records": []}, timestamp)
        second, added_again = append_snapshots(self.archive, first, timestamp)
        self.assertEqual(len(added), 2)
        self.assertEqual(len(added_again), 0)
        self.assertEqual(second["recordCount"], 2)

    def test_rejects_naive_capture_timestamp(self):
        with self.assertRaises(ValueError):
            build_snapshot_records(self.archive, "2026-12-26T07:00:00")

    def test_rejects_invalid_quote_sets_without_fabricating_values(self):
        self.archive["draws"][0]["matches"][0]["bookmaker"] = [0, 0, 0]
        self.archive["draws"][0]["matches"][0]["pool"] = [float("nan"), 50, 50]
        records = build_snapshot_records(self.archive, "2026-12-26T07:00:00Z")
        self.assertEqual([item["matchOrder"] for item in records], [2])


if __name__ == "__main__":
    unittest.main()
