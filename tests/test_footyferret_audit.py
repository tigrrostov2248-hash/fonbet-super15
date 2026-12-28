import unittest
from unittest.mock import Mock

from scripts.footyferret_audit import active_draw, split_teams, english_name, collect

class FootyFerretAuditTests(unittest.TestCase):
    def test_splits_source_match(self):
        self.assertEqual(split_teams({"name": "Эль-Гуна — Газль Эль-Махалла"}),
                         ("Эль-Гуна", "Газль Эль-Махалла"))

    def test_uses_explicit_aliases_for_known_toto_names(self):
        self.assertEqual(english_name("Эль-Гуна"), "El Gouna")
        self.assertEqual(english_name("Гамбиан Датч Лайонс"), "Gambian Dutch Lions")

    def test_active_draw_requires_15_matches(self):
        archive = {"draws": [
            {"status": "active", "matches": [{}] * 14, "date": "2026-12-29"},
            {"status": "active", "matches": [{}] * 15, "date": "2026-12-28"},
        ]}
        self.assertEqual(len(active_draw(archive)["matches"]), 15)

    def test_snapshot_stays_read_only_when_pair_not_found(self):
        archive = {"draws": [{"id": "1", "number": "1", "status": "active",
                             "date": "2026-12-28T00:00:00Z",
                             "matches": [{"order": 1, "name": "Unknown A — Unknown B",
                                          "startAt": "2026-12-29T12:00:00Z"} for _ in range(15)]}]}
        session = Mock()
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"data": {"competitions": []}}
        session.get.return_value = response
        # The first call is the catalogue; all 15 pair searches then return a valid no-match.
        search_response = Mock()
        search_response.raise_for_status.return_value = None
        search_response.json.return_value = {"data": {"match": "none", "results": []}}
        session.get.side_effect = [response] + [search_response] * 15
        snapshot = collect(archive, session=session)
        self.assertEqual(snapshot["teamsMatchedCount"], 0)
        self.assertEqual(snapshot["matchCount"], 15)
        self.assertEqual(snapshot["policy"]["predictiveUse"], "disabled-until-coverage-and-timestamp-audit")

if __name__ == "__main__":
    unittest.main()
