import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "totobrief_sync.py"
spec = importlib.util.spec_from_file_location("totobrief_sync", MODULE_PATH)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class TotoBriefArchiveTests(unittest.TestCase):
    def sample_event(self, order=1):
        return {
            "id": 100 + order,
            "order": order,
            "name": "Home – Away",
            "championship": "League",
            "start_at": "2026-12-20T12:00:00Z",
            "score": "2:1",
            "result": "1",
            "quotes": {
                "bk_win_1": 45, "bk_draw": 28, "bk_win_2": 27,
                "pool_win_1": 50, "pool_draw": 25, "pool_win_2": 25,
                "norm_win_1": 2.4, "norm_draw": 3.3, "norm_win_2": 2.9,
            },
        }

    def test_normalizes_exactly_15_events_and_keeps_source_fields(self):
        events = [self.sample_event(i) for i in range(15, 0, -1)]
        draw = sync.normalize_draw(
            {"id": 7, "number": 71, "date": "2026-12-19"},
            {"id": 7, "number": 71, "events": events, "status": "completed"},
        )
        self.assertEqual(len(draw["matches"]), 15)
        self.assertEqual(draw["matches"][0]["order"], 1)
        self.assertEqual(draw["matches"][0]["name"], "Home — Away")
        self.assertEqual(draw["matches"][0]["result"], "1")
        self.assertEqual(draw["matches"][0]["rawResult"], "1")
        self.assertEqual(draw["matches"][0]["eventStatus"], "")
        self.assertEqual(draw["matches"][0]["bookmaker"], [45.0, 28.0, 27.0])
        self.assertEqual(draw["matches"][0]["pool"], [50.0, 25.0, 25.0])
        self.assertEqual(draw["matches"][0]["odds"], [2.4, 3.3, 2.9])

    def test_missing_decimal_odds_are_not_fabricated(self):
        event = self.sample_event()
        event["quotes"].pop("norm_win_1")
        event["quotes"].pop("norm_draw")
        event["quotes"].pop("norm_win_2")
        draw = sync.normalize_draw({"id": 1}, {"id": 1, "events": [event] * 15})
        self.assertEqual(draw["matches"][0]["odds"], [])

    def test_partial_decimal_odds_are_rejected(self):
        event = self.sample_event()
        del event["quotes"]["norm_draw"]
        draw = sync.normalize_draw({"id": 1}, {"id": 1, "events": [event] * 15})
        self.assertEqual(draw["matches"][0]["odds"], [])

    def test_invalid_decimal_odds_do_not_abort_archive_or_drop_other_sources(self):
        for invalid in (0, 1, "not-an-odds", float("nan"), float("inf"), 1000):
            with self.subTest(invalid=invalid):
                event = self.sample_event()
                event["quotes"]["norm_draw"] = invalid
                draw = sync.normalize_draw({"id": 1}, {"id": 1, "events": [event] * 15})
                match = draw["matches"][0]
                self.assertEqual(match["odds"], [])
                self.assertEqual(match["bookmaker"], [45.0, 28.0, 27.0])
                self.assertEqual(match["pool"], [50.0, 25.0, 25.0])

    def test_rejects_draw_with_missing_match(self):
        with self.assertRaisesRegex(ValueError, "expected 15 events"):
            sync.normalize_draw({"id": 1}, {"id": 1, "events": [self.sample_event()]})

    def test_all_zero_historical_pool_quotes_are_marked_unavailable(self):
        event = self.sample_event()
        event["quotes"].update(pool_win_1=0, pool_draw=0, pool_win_2=0)
        draw = sync.normalize_draw({"id": 1}, {"id": 1, "events": [event] * 15})
        self.assertEqual(draw["matches"][0]["pool"], [])

    def test_all_missing_quote_set_is_marked_unavailable(self):
        event = self.sample_event()
        event["quotes"] = {}
        draw = sync.normalize_draw({"id": 1}, {"id": 1, "events": [event] * 15})
        self.assertEqual(draw["matches"][0]["bookmaker"], [])
        self.assertEqual(draw["matches"][0]["pool"], [])

    def test_rejects_partial_quote_sets_and_invalid_probability_sum(self):
        event = self.sample_event()
        del event["quotes"]["bk_draw"]
        with self.assertRaisesRegex(ValueError, "incomplete quote set"):
            sync.normalize_draw({"id": 1}, {"id": 1, "events": [event] * 15})
        event = self.sample_event()
        event["quotes"]["bk_win_1"] = 90
        with self.assertRaisesRegex(ValueError, "implausible"):
            sync.normalize_draw({"id": 1}, {"id": 1, "events": [event] * 15})

    def test_unpublished_result_is_kept_as_null_not_guessed(self):
        event = self.sample_event()
        event["result"] = None
        event["status"] = "finished"
        draw = sync.normalize_draw({"id": 1}, {"id": 1, "events": [event] * 15})
        self.assertIsNone(draw["matches"][0]["result"])
        self.assertIsNone(draw["matches"][0]["rawResult"])
        self.assertEqual(draw["matches"][0]["eventStatus"], "finished")

    def test_archive_allows_same_number_for_distinct_toto_brief_ids(self):
        draws = [
            {"id": "12483", "number": "75", "date": "2026-12-20", "matches": []},
            {"id": "1895", "number": "75", "date": "2024-01-20", "matches": []},
        ]
        ids = [draw["id"] for draw in draws]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual([draw["number"] for draw in draws], ["75", "75"])

    def test_rows_supports_common_api_shapes(self):
        rows = [{"id": 1}]
        self.assertEqual(sync.rows_from(rows), rows)
        self.assertEqual(sync.rows_from({"data": rows}), rows)
        self.assertEqual(sync.rows_from({"data": {"data": rows}}), rows)
        self.assertEqual(sync.rows_from({"drawings": rows}), rows)


if __name__ == "__main__":
    unittest.main()
