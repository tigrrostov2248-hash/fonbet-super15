import unittest
from datetime import datetime, timezone
from unittest.mock import Mock

from scripts.api_football_sync import (
    active_draw, compact_fixture, match_fixture, normalize_name, parse_datetime,
    similarity, collect,
)


def fixture(fid, home, away, date="2026-12-29T12:00:00+00:00", home_id=1, away_id=2):
    return {
        "fixture": {"id": fid, "date": date, "status": {"short": "NS"}},
        "teams": {"home": {"id": home_id, "name": home}, "away": {"id": away_id, "name": away}},
        "league": {"id": 39, "name": "Premier League", "season": 2026},
        "goals": {"home": None, "away": None},
    }


class ApiFootballSyncTests(unittest.TestCase):
    def test_normalizes_team_alias_noise(self):
        self.assertEqual(normalize_name("Manchester United FC"), "manchester united")
        self.assertGreaterEqual(similarity("Man Utd", "Man Utd"), 1.0)

    def test_matches_cyrillic_toto_names_to_latin_provider_names(self):
        target = {"name": "Эль-Гуна — Газль Эль-Махалла"}
        row = fixture(7, "El Gouna FC", "Ghazl El Mahallah")
        found, status = match_fixture(target, [row])
        self.assertEqual(status, "matched")
        self.assertEqual(found["fixture"]["id"], 7)

    def test_fixture_match_requires_both_teams_and_rejects_ambiguity(self):
        target = {"name": "Manchester United — Liverpool"}
        one = fixture(1, "Manchester United", "Liverpool")
        found, status = match_fixture(target, [one])
        self.assertEqual(status, "matched")
        self.assertEqual(found["fixture"]["id"], 1)
        _, status = match_fixture(target, [one, fixture(2, "Manchester United", "Liverpool")])
        self.assertEqual(status, "ambiguous")

    def test_fixture_match_does_not_match_one_team_only(self):
        found, status = match_fixture(
            {"name": "Manchester United — Liverpool"},
            [fixture(1, "Manchester United", "Chelsea")],
        )
        self.assertIsNone(found)
        self.assertEqual(status, "not-found")

    def test_active_draw_prefers_active_15_match_draw(self):
        archive = {"draws": [
            {"number": 1, "status": "finished", "matches": [{}] * 15, "date": "2026-12-20T00:00:00Z"},
            {"number": 2, "status": "active", "matches": [{}] * 15, "date": "2026-12-21T00:00:00Z"},
        ]}
        self.assertEqual(active_draw(archive)["number"], 2)

    def test_parse_datetime_assumes_utc_only_for_naive_values(self):
        self.assertEqual(parse_datetime("2026-12-28T10:00:00").tzinfo, timezone.utc)

    def test_snapshot_is_read_only_until_15_fixture_coverage_is_verified(self):
        archive = {"draws": [{
            "id": "test", "number": 9, "status": "active",
            "date": "2026-12-28T00:00:00Z",
            "matches": [{"name": "Unknown A — Unknown B", "startAt": "2026-12-29T12:00:00Z"} for _ in range(15)],
        }]}
        session = Mock()
        response = Mock()
        response.headers = {}
        response.json.return_value = {"response": []}
        response.status_code = 200
        session.get.return_value = response
        snapshot = collect("test-key", archive, session=session)
        self.assertEqual(snapshot["matchedCount"], 0)
        self.assertEqual(snapshot["matchCount"], 15)
        self.assertEqual(snapshot["policy"]["predictiveUse"], "disabled-until-coverage-and-timestamp-audit")


if __name__ == "__main__":
    unittest.main()
