import unittest

from scripts.probability_audit import audit_archives, normalize_1x2, quote_provenance


class ProbabilityNormalizationTests(unittest.TestCase):
    def test_normalizes_valid_vectors_to_one_hundred_percent(self):
        for values in ([47, 28, 25], [39, 29, 32], [42, 28, 30], [30, 30, 30]):
            normalized = normalize_1x2(list(values))
            self.assertIsNotNone(normalized)
            self.assertAlmostEqual(sum(normalized), 1.0, places=12)

    def test_rejects_missing_partial_negative_nonfinite_and_implausible_vectors(self):
        for values in (None, [], [50, 50], [50, None, 50], [-1, 50, 51], [111, 0, 0], [10, 10, 10], [float("nan"), 50, 50]):
            self.assertIsNone(normalize_1x2(values))

    def test_preserves_proportions_when_source_sum_is_not_exactly_one_hundred(self):
        normalized = normalize_1x2([48, 26, 24])
        self.assertAlmostEqual(normalized[0], 0.4897959183673469)
        self.assertAlmostEqual(normalized[1], 0.2653061224489796)
        self.assertAlmostEqual(normalized[2], 0.24489795918367346)


class ProvenanceTests(unittest.TestCase):
    def test_only_explicit_pre_kickoff_timestamps_are_verified(self):
        match = {
            "startAt": "2026-12-26T15:00:00Z",
            "bookmakerCapturedAt": "2026-12-26T14:00:00Z",
            "poolCapturedAt": "2026-12-26T16:00:00Z",
        }
        result = quote_provenance(match)
        self.assertEqual(result["bookmaker"]["classification"], "verified_pre_match")
        self.assertEqual(result["pool"]["classification"], "post_kickoff_or_invalid")
        self.assertEqual(result["pinnacle"]["classification"], "unverified")

    def test_missing_capture_time_is_not_assumed_pre_match(self):
        result = quote_provenance({"startAt": "2026-12-26T15:00:00Z"})
        self.assertEqual(result["bookmaker"]["classification"], "unverified")
        self.assertEqual(result["pool"]["classification"], "unverified")


class SourceAuditTests(unittest.TestCase):
    def test_audit_separates_sources_and_does_not_fabricate_pinnacle(self):
        archive = {"draws": [{"matches": [
            {"result": "1", "bookmaker": [50, 30, 20], "pool": [45, 30, 25]},
            {"result": "X", "bookmaker": [40, 30, 30], "pool": [], "pinnacle": []},
            {"result": None, "bookmaker": [30, 30, 40], "pool": [30, 30, 40]},
        ]}]}
        report = audit_archives({"sample": archive})
        self.assertEqual(report["sources"]["sample"]["bookmaker"]["valid"], 3)
        self.assertEqual(report["sources"]["sample"]["pool"]["valid"], 2)
        self.assertEqual(report["sources"]["sample"]["pinnacle"]["valid"], 0)
        self.assertEqual(report["outcomeFrequencies"]["sample"]["matches"], 2)
        self.assertEqual(report["sourceComparison"]["bookmaker_vs_pool"]["comparableRows"], 2)
        self.assertEqual(report["sourceComparison"]["bookmaker_vs_pool"]["scoredComparableRows"], 1)
        self.assertEqual(report["sourceComparison"]["bookmaker_vs_pool"]["byArchive"]["sample"]["scoredComparableRows"], 1)
        self.assertEqual(report["sourceComparison"]["bookmaker_vs_pool"]["byArchive"]["sample"]["metrics"]["bookmaker"]["n"], 1)
        self.assertEqual(report["sources"]["sample"]["bookmaker"]["missing"], 0)


if __name__ == "__main__":
    unittest.main()
