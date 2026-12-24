#!/usr/bin/env python3
"""Audit 1/X/2 probabilities, source coverage, outcome frequencies and timing provenance.

This module deliberately separates normalization from provenance: a probability
vector can sum to 100% after normalization without becoming a verified pre-match
quote. Un-timestamped Pool/bookmaker snapshots remain descriptive only.
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIGNS = ("1", "X", "2")
SOURCES = {
    "super15": ROOT / "super15-data.json",
    "totobrief": ROOT / "totobrief-data.json",
}


def normalize_1x2(values):
    """Return normalized decimal probabilities, or None for invalid vectors."""
    if not isinstance(values, list) or len(values) != 3:
        return None
    try:
        nums = [float(value) for value in values]
    except (TypeError, ValueError):
        return None
    if any(not math.isfinite(value) or value < 0 or value > 100 for value in nums):
        return None
    total = sum(nums)
    if total <= 0 or not 90 <= total <= 110:
        return None
    result = [value / total for value in nums]
    # Floating point tolerance only; the returned values must sum to 1.
    if abs(sum(result) - 1.0) > 1e-12:
        return None
    return result


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def quote_provenance(match):
    """Only explicit, timezone-aware per-match capture timestamps can prove pre-match."""
    kickoff = _parse_time(match.get("startAt") or match.get("start_at") or match.get("kickoffAt"))
    if kickoff is None:
        return {"classification": "unverified", "reason": "missing_timezone_aware_kickoff"}
    output = {}
    for source, keys in {
        "bookmaker": ("bookmakerCapturedAt", "bookmakerTimestamp", "bookmakerUpdatedAt"),
        "pool": ("poolCapturedAt", "poolTimestamp", "poolUpdatedAt"),
        "pinnacle": ("pinnacleCapturedAt", "pinnacleTimestamp", "pinnacleUpdatedAt"),
    }.items():
        captured = next((match.get(key) for key in keys if match.get(key)), None)
        captured_at = _parse_time(captured)
        if captured_at is None:
            output[source] = {"classification": "unverified", "reason": "missing_explicit_capture_timestamp"}
        elif captured_at < kickoff:
            output[source] = {"classification": "verified_pre_match", "capturedAt": captured_at.isoformat()}
        else:
            output[source] = {"classification": "post_kickoff_or_invalid", "capturedAt": captured_at.isoformat()}
    return output


def wilson_interval(successes, total, z=1.96):
    if total <= 0:
        return None
    p = successes / total
    denom = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt((p * (1 - p) / total) + z * z / (4 * total * total)) / denom
    return [round(100 * (center - margin), 2), round(100 * (center + margin), 2)]


def _summarize(rows):
    n = len(rows)
    counts = Counter(row["result"] for row in rows)
    return {
        "matches": n,
        "counts": {sign: counts[sign] for sign in SIGNS},
        "frequencyPct": {sign: round(100 * counts[sign] / n, 2) if n else None for sign in SIGNS},
        "wilson95Pct": {sign: wilson_interval(counts[sign], n) for sign in SIGNS},
    }


def audit_archives(archives):
    source_stats = {}
    outcome_rows = []
    probability_bands = defaultdict(list)
    provenance_counts = Counter()
    source_comparison = {"bookmaker_vs_pool": {"comparableRows": 0, "warning": "Pool timestamps are not verified; this comparison is descriptive only."},
                         "pinnacle": {"availableRows": 0, "status": "not_present_in_archives"}}
    comparison_rows = []
    comparison_rows_by_archive = defaultdict(list)

    for source_name, archive in archives.items():
        draws = archive.get("draws", []) if isinstance(archive, dict) else []
        stats = {"draws": len(draws), "matches": 0, "bookmaker": {"valid": 0, "missing": 0, "invalid": 0, "sumBuckets": Counter()},
                 "pool": {"valid": 0, "missing": 0, "invalid": 0, "sumBuckets": Counter()},
                 "pinnacle": {"valid": 0, "missing": 0, "invalid": 0}}
        for draw in draws:
            for match in draw.get("matches", []) if isinstance(draw, dict) else []:
                stats["matches"] += 1
                result = str(match.get("result") or "").upper()
                if result in SIGNS:
                    outcome_rows.append({"source": source_name, "result": result, "match": match})
                for market in ("bookmaker", "pool", "pinnacle"):
                    raw = match.get(market)
                    if raw is None or raw == []:
                        stats[market]["missing"] += 1
                        continue
                    normalized = normalize_1x2(raw)
                    if normalized is None:
                        stats[market]["invalid"] += 1
                    else:
                        stats[market]["valid"] += 1
                        if market in ("bookmaker", "pool"):
                            total = sum(float(v) for v in raw)
                            stats[market]["sumBuckets"][str(round(total))] += 1
                if result in SIGNS:
                    probs = normalize_1x2(match.get("bookmaker"))
                    if probs:
                        top_index = max(range(3), key=lambda i: probs[i])
                        band = min(9, int(probs[top_index] * 10))
                        probability_bands[(source_name, "top1", band)].append((probs[top_index], result == SIGNS[top_index]))
                prov = quote_provenance(match)
                for market in ("bookmaker", "pool", "pinnacle"):
                    classification = prov.get(market, {}).get("classification", "unverified")
                    provenance_counts[f"{source_name}.{market}.{classification}"] += 1
                book_p = normalize_1x2(match.get("bookmaker"))
                pool_p = normalize_1x2(match.get("pool"))
                if book_p and pool_p:
                    source_comparison["bookmaker_vs_pool"]["comparableRows"] += 1
                    if result in SIGNS:
                        item = (book_p, pool_p, SIGNS.index(result))
                        comparison_rows.append(item)
                        comparison_rows_by_archive[source_name].append(item)

        for market in ("bookmaker", "pool"):
            stats[market]["sumBuckets"] = dict(stats[market]["sumBuckets"])
        source_stats[source_name] = stats

    if comparison_rows:
        n = len(comparison_rows)
        metrics = {}
        for market_index, market_name in enumerate(("bookmaker", "pool")):
            brier = logloss = top1 = 0.0
            for book_p, pool_p, actual in comparison_rows:
                probs = book_p if market_index == 0 else pool_p
                brier += sum((probs[i] - (1.0 if i == actual else 0.0)) ** 2 for i in range(3))
                logloss -= math.log(max(1e-15, probs[actual]))
                top1 += int(max(range(3), key=lambda i: probs[i]) == actual)
            metrics[market_name] = {
                "n": n,
                "brier": round(brier / n, 6),
                "logLoss": round(logloss / n, 6),
                "top1AccuracyPct": round(100 * top1 / n, 2),
            }
        source_comparison["bookmaker_vs_pool"].update({
            "scoredComparableRows": n,
            "metrics": metrics,
            "interpretation": "Matched-row historical comparison only; not evidence of pre-match predictive value because Pool capture time is unverified."
        })
    else:
        source_comparison["bookmaker_vs_pool"]["scoredComparableRows"] = 0

    per_archive_metrics = {}
    for archive_name, rows in comparison_rows_by_archive.items():
        n = len(rows)
        market_metrics = {}
        for market_index, market_name in enumerate(("bookmaker", "pool")):
            brier = logloss = top1 = 0.0
            for book_p, pool_p, actual in rows:
                probs = book_p if market_index == 0 else pool_p
                brier += sum((probs[i] - (1.0 if i == actual else 0.0)) ** 2 for i in range(3))
                logloss -= math.log(max(1e-15, probs[actual]))
                top1 += int(max(range(3), key=lambda i: probs[i]) == actual)
            market_metrics[market_name] = {
                "n": n,
                "brier": round(brier / n, 6),
                "logLoss": round(logloss / n, 6),
                "top1AccuracyPct": round(100 * top1 / n, 2),
            }
        per_archive_metrics[archive_name] = {"scoredComparableRows": n, "metrics": market_metrics}
    source_comparison["bookmaker_vs_pool"]["byArchive"] = per_archive_metrics

    # All completed outcomes are descriptive labels; never feed these frequencies
    # into a prediction without a chronological train/test boundary.
    frequency_by_archive = {}
    for name in archives:
        frequency_by_archive[name] = _summarize([r for r in outcome_rows if r["source"] == name])

    bands = {}
    for (source, kind, band), rows in probability_bands.items():
        n = len(rows)
        hits = sum(1 for _, hit in rows if hit)
        bands.setdefault(source, {})[f"{band*10:02d}_{(band+1)*10:02d}"] = {
            "n": n,
            "meanTopProbabilityPct": round(100 * sum(p for p, _ in rows) / n, 2),
            "observedTopOutcomePct": round(100 * hits / n, 2),
            "wilson95Pct": wilson_interval(hits, n),
        }

    return {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "policy": {
            "normalization": "Valid 1/X/2 vectors are normalized proportionally to sum exactly 100%; raw source values remain unchanged in archives.",
            "preMatchRule": "Only explicit timezone-aware per-market capture timestamps earlier than kickoff qualify as verified pre-match data.",
            "futureLeakage": "Outcome frequencies are descriptive only. Predictive use requires strictly earlier completed draws and date-batched walk-forward evaluation.",
            "pool": "Pool has no verified capture timestamps in current archives; descriptive comparison only, excluded from predictive conclusions.",
            "pinnacle": "Pinnacle is not present in current archives and is never substituted with another source.",
        },
        "sources": source_stats,
        "outcomeFrequencies": frequency_by_archive,
        "topChoiceCalibration": bands,
        "sourceComparison": source_comparison,
        "preMatchProvenance": dict(provenance_counts),
    }


def main():
    archives = {}
    for name, path in SOURCES.items():
        if path.exists():
            archives[name] = json.loads(path.read_text(encoding="utf-8"))
    if not archives:
        raise RuntimeError("No source archives found")
    output = audit_archives(archives)
    (ROOT / "probability-audit.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({name: {"draws": data["draws"], "matches": data["matches"],
                            "bookmaker": data["bookmaker"], "pool": data["pool"]}
                      for name, data in output["sources"].items()}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
