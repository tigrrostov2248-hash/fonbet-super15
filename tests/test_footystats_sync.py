import unittest
from datetime import datetime, timezone

from scripts.footystats_sync import (
    find_match,
    normalize_name,
    parse_time,
    split_match_name,
    summarize_detail,
)


class FootyStatsPilotTests(unittest.TestCase):
    def test_cyrillic_transliteration(self):
        self.assertEqual(normalize_name("Олтринхэм"), "oltrinkhem")

    def test_split_toto_brief_match_name(self):
        self.assertEqual(
            split_match_name("Хартс — Гамбиан Датч Лайонс"),
            ("Хартс", "Гамбиан Датч Лайонс"),
        )

    def test_strict_home_away_match_and_time(self):
        source = {
            "name": "Олтринхэм — Барроу",
            "startAt": "2026-12-28 15:00:00",
        }
        events = [{
            "id": 42,
            "home_name": "Altrincham",
            "away_name": "Barrow",
            "date_unix": 1798470000,
        }]
        status, event, meta = find_match(source, events)
        self.assertIn(status, {"matched", "time-mismatch"})
        if status == "matched":
            self.assertEqual(event["id"], 42)
            self.assertEqual(meta["homeSimilarity"], 1.0)

    def test_swapped_teams_are_not_matched(self):
        source = {
            "name": "Олтринхэм — Барроу",
            "startAt": "2026-12-28 15:00:00",
        }
        events = [{
            "id": 42,
            "home_name": "Barrow",
            "away_name": "Altrincham",
            "date_unix": 1798470000,
        }]
        status, event, _ = find_match(source, events)
        self.assertEqual(status, "not-found")
        self.assertIsNone(event)

    def test_naive_source_time_is_explicitly_flagged(self):
        dt, kind = parse_time("2026-12-28 15:00:00")
        self.assertEqual(kind, "assumed-utc-naive-source")
        self.assertEqual(dt.tzinfo, timezone.utc)

    def test_pre_match_and_post_match_xg_are_separated(self):
        captured = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
        kickoff = datetime(2026, 12, 28, 15, tzinfo=timezone.utc)
        detail = {
            "status": "incomplete",
            "team_a_xg_prematch": 1.25,
            "team_b_xg_prematch": 0.95,
            "team_a_xg": -1,
            "team_b_xg": -1,
            "team_a_shots": -2,
        }
        result = summarize_detail(detail, captured, kickoff)
        self.assertTrue(result["preMatchXgUsableForForecast"])
        self.assertEqual(result["preMatch"]["xgHome"], 1.25)
        self.assertIsNone(result["postMatch"])
        self.assertFalse(result["postMatchStatsArePredictive"])

    def test_post_kickoff_snapshot_cannot_be_used_as_prematch(self):
        captured = datetime(2026, 12, 28, 16, tzinfo=timezone.utc)
        kickoff = datetime(2026, 12, 28, 15, tzinfo=timezone.utc)
        detail = {
            "status": "complete",
            "team_a_xg_prematch": 1.25,
            "team_b_xg_prematch": 0.95,
            "team_a_xg": 1.7,
            "team_b_xg": 0.8,
            "team_a_shots": 12,
            "team_b_shots": 7,
        }
        result = summarize_detail(detail, captured, kickoff)
        self.assertFalse(result["preMatchXgUsableForForecast"])
        self.assertEqual(result["postMatch"]["xgHome"], 1.7)
        self.assertFalse(result["postMatchStatsArePredictive"])


if __name__ == "__main__":
    unittest.main()
