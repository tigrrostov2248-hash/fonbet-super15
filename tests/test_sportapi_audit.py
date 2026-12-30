import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "sportapi_audit.py"
SPEC = importlib.util.spec_from_file_location("sportapi_audit", MODULE_PATH)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class SportApiMatchingTests(unittest.TestCase):
    def test_splits_current_toto_brief_match_label(self):
        self.assertEqual(
            audit.split_match_name("Астон Вилла — Ливерпуль"),
            ("Астон Вилла", "Ливерпуль"),
        )

    def test_uses_dynamic_names_not_historical_match_positions(self):
        row = {"order": 1, "name": "Астон Вилла — Ливерпуль"}
        fixture = {"home_team": "Aston Villa", "away_team": "Liverpool"}
        self.assertTrue(audit.pair_matches(row, fixture))

    def test_matches_cyrillic_aliases_from_current_draw(self):
        cases = [
            ("Эшторил — Алверка", "Estoril", "Alverca"),
            ("Абердин — Мотеруэлл", "Aberdeen", "Motherwell"),
            ("Видад Касабланка — ФАР Рабат", "Wydad Casablanca", "FAR Rabat"),
            ("Юниспорт Бафанг — Коломб Джа Лобо", "Unisport Bafang", "Colombe Dja"),
        ]
        for label, home, away in cases:
            with self.subTest(label=label):
                self.assertTrue(audit.pair_matches({"name": label}, {
                    "home_team": home, "away_team": away
                }))

    def test_rejects_reversed_teams(self):
        row = {"name": "Астон Вилла — Ливерпуль"}
        self.assertFalse(audit.pair_matches(row, {
            "home_team": "Liverpool", "away_team": "Aston Villa"
        }))

    def test_supports_nested_team_objects(self):
        row = {"name": "Астон Вилла — Ливерпуль"}
        fixture = {
            "homeTeam": {"name": "Aston Villa"},
            "awayTeam": {"name": "Liverpool"},
        }
        self.assertTrue(audit.pair_matches(row, fixture))

    def test_does_not_match_unrelated_teams(self):
        row = {"name": "Астон Вилла — Ливерпуль"}
        fixture = {"home_team": "Arsenal", "away_team": "Chelsea"}
        self.assertFalse(audit.pair_matches(row, fixture))


if __name__ == "__main__":
    unittest.main()
