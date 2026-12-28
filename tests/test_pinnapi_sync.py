import unittest
from datetime import datetime, timezone
from unittest.mock import Mock

from scripts.pinnapi_sync import normalize_event, odds_to_probabilities, parse_odds, build_snapshot, fetch_sport, PinnAPIAuthError


class PinnApiSyncTests(unittest.TestCase):
    def event(self, **overrides):
        value = {
            "event_id": 123,
            "event_type": "prematch",
            "is_have_odds": True,
            "home": "Home FC",
            "away": "Away FC",
            "starts": "2027-01-02T18:00:00Z",
            "periods": {"num_0": {"money_line": {"home": 2.1, "draw": 3.2, "away": 3.6}}},
        }
        value.update(overrides)
        return value

    def test_extracts_only_full_three_way_moneyline(self):
        self.assertEqual(parse_odds(self.event()), [2.1, 3.2, 3.6])
        self.assertEqual(parse_odds(self.event(periods={"num_0": {"money_line": {"home": 1.8, "away": 2.0}}})), [])

    def test_rejects_invalid_prices(self):
        self.assertEqual(parse_odds(self.event(periods={"num_0": {"money_line": {"home": 1, "draw": 3, "away": 4}}})), [])
        self.assertEqual(parse_odds(self.event(periods={"num_0": {"money_line": {"home": 2, "draw": "NaN", "away": 4}}})), [])

    def test_no_vig_probabilities_sum_to_100(self):
        probs = odds_to_probabilities([2.1, 3.2, 3.6])
        self.assertAlmostEqual(sum(probs), 100.0, places=5)
        self.assertEqual(odds_to_probabilities([2.0, 3.0]), [])

    def test_normalize_excludes_ancillary_booking_markets(self):
        self.assertIsNone(normalize_event(self.event(league_name="Australia - A League Bookings", home="Sydney FC (Bookings)"), 1, "2026-12-28T07:00:00Z"))
        self.assertIsNone(normalize_event(self.event(league_name="England - Premier League Corners"), 1, "2026-12-28T07:00:00Z"))

    def test_normalize_keeps_only_future_prematch_events(self):
        normalized = normalize_event(self.event(), 1, "2026-12-28T08:00:00Z")
        self.assertIsNotNone(normalized)
        self.assertEqual(normalized["probabilities"], odds_to_probabilities([2.1, 3.2, 3.6]))
        self.assertIsNone(normalize_event(self.event(starts="2026-12-27T18:00:00Z"), 1, "2026-12-28T08:00:00Z"))
        self.assertIsNone(normalize_event(self.event(event_type="live"), 1, "2026-12-28T08:00:00Z"))

    def test_invalid_api_key_fails_fast(self):
        session = Mock()
        response = Mock()
        response.status_code = 401
        response.headers = {}
        session.get.return_value = response
        with self.assertRaises(PinnAPIAuthError):
            fetch_sport(session, "bad-key", 1)
        self.assertEqual(session.get.call_count, 1)

    def test_snapshot_uses_all_supported_sport_ids_and_deduplicates(self):
        session = Mock()
        session.close = Mock()
        payload = {"events": [self.event()], "stale": False, "last_change": 123}
        response = Mock()
        response.status_code = 200
        response.json.return_value = payload
        response.headers = {}
        session.get.return_value = response
        snapshot = build_snapshot("test-key", session=session)
        self.assertEqual(snapshot["requestedSports"], 13)
        self.assertEqual(snapshot["successfulSports"], 13)
        self.assertEqual(snapshot["eventCount"], 13)
        self.assertTrue(all(call.kwargs["headers"]["x-portal-apikey"] == "test-key" for call in session.get.call_args_list))


if __name__ == "__main__":
    unittest.main()
