#!/usr/bin/env python3
"""Reproduce Super15 bookmaker model metrics and cluster-bootstrap checks.

Run from repository root:
    python scripts/reproduce_bookmaker_validation.py

The source analytics JSON stores probabilities/priors rounded to six decimals.
Therefore reproduced point estimates can differ from the original full-precision
walk-forward values by tiny amounts (well below the report's displayed precision).
The bootstrap uses a fixed seed so this script is deterministic.
"""
import json
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "super15-analytics.json"
SEED = 20261222
BOOTSTRAP_REPS = 20_000
SIGNS = {"1": 0, "X": 1, "2": 2}
class LCG:
    """Small cross-language deterministic generator matching the validation notebook."""
    def __init__(self, seed):
        self.state = seed

    def randrange(self, upper):
        self.state = (1664525 * self.state + 1013904223) & 0xFFFFFFFF
        return int((self.state / 4294967296) * upper)


MODEL_NAMES = ("bookmaker", "position_10", "league_10", "team_10", "temperature_walkforward")


def blend(book, prior):
    return [0.9 * a + 0.1 * b for a, b in zip(book, prior)]


def temperature(book, alpha):
    powered = [max(1e-12, p) ** alpha for p in book]
    total = sum(powered)
    return [p / total for p in powered]


def losses(probs, actual):
    return {
        "brier": sum((p - (1.0 if i == actual else 0.0)) ** 2 for i, p in enumerate(probs)),
        "logloss": -math.log(max(1e-12, probs[actual])),
        "top1": int(max(range(3), key=lambda i: probs[i]) == actual),
    }


def percentile(values, p):
    values = sorted(values)
    return values[int(p * (len(values) - 1))]


def summarize(records):
    n = len(records)
    return {
        "n": n,
        "brier": sum(x["brier"] for x in records) / n,
        "logloss": sum(x["logloss"] for x in records) / n,
        "top1_pct": 100 * sum(x["top1"] for x in records) / n,
    }


def main():
    payload = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows = []
    for feature in payload["features"]:
        actual = SIGNS.get(feature.get("actual"))
        book = feature.get("bookmaker")
        if actual is None or not book:
            continue
        models = [
            book,
            blend(book, feature["positionHistory"]["probabilities"]),
            blend(book, feature["leagueHistory"]["probabilities"]),
            blend(book, feature["teamHistory"]["matchPerspectivePrior"]),
            temperature(book, feature["bookmakerTemperatureAlpha"]),
        ]
        rows.append({
            "date": feature["drawDate"],
            "draw": str(feature.get("drawNumber") or feature.get("drawId")),
            "losses": [losses(p, actual) for p in models],
        })

    if len(rows) != payload["backtest"]["metrics"]["bookmaker"]["n"]:
        raise SystemExit("ERROR: evaluated row count does not match stored backtest.")

    print("RECOMPUTED WALK-FORWARD METRICS (six-decimal source features)")
    stored_keys = (
        "bookmaker", "bookmaker_position_10", "bookmaker_league_10",
        "bookmaker_team_10", "bookmaker_temperature_walkforward",
    )
    for i, name in enumerate(MODEL_NAMES):
        result = summarize([row["losses"][i] for row in rows])
        stored = payload["backtest"]["metrics"][stored_keys[i]]
        checks = (
            ("brier", result["brier"], stored["brier"]),
            ("logloss", result["logloss"], stored["logloss"]),
            ("top1AccuracyPct", result["top1_pct"], stored["top1AccuracyPct"]),
        )
        for metric, calculated, archived in checks:
            # The analytics JSON stores Top-1 accuracy rounded to two decimals;
            # Brier and LogLoss are stored to six decimals.
            tolerance = 0.005001 if metric == "top1AccuracyPct" else 0.000002
            if abs(calculated - archived) > tolerance:
                raise SystemExit(
                    f"ERROR: {name} {metric} mismatch: "
                    f"recomputed={calculated:.9f}, archived={archived:.9f}, "
                    f"tolerance={tolerance}"
                )
        print(f"{name:26s} n={result['n']:4d} "
              f"Brier={result['brier']:.9f} LogLoss={result['logloss']:.9f} "
              f"Top1={result['top1_pct']:.6f}% [MATCH]")

    dates = sorted({row["date"] for row in rows})
    split_date = dates[(2 * len(dates)) // 3]
    holdout = [row for row in rows if row["date"] >= split_date]
    print(f"\nCHRONOLOGICAL HOLDOUT: first 2/3 dates train; test from {split_date}")
    for i, name in enumerate(MODEL_NAMES):
        if i == 4:
            # The validation report freezes alpha selected on training at 1.00.
            selected = [dict(row["losses"][0]) for row in holdout]
            result = summarize(selected)
        else:
            result = summarize([row["losses"][i] for row in holdout])
        print(f"{name:26s} n={result['n']:4d} "
              f"Brier={result['brier']:.9f} LogLoss={result['logloss']:.9f} "
              f"Top1={result['top1_pct']:.6f}%")

    clusters = defaultdict(list)
    for row in rows:
        clusters[row["draw"]].append(row["losses"])
    cluster_rows = list(clusters.values())
    rng = LCG(SEED)
    diffs = {i: {"brier": [], "logloss": [], "top1": []} for i in range(1, 5)}

    for _ in range(BOOTSTRAP_REPS):
        totals = [{"brier": 0.0, "logloss": 0.0, "top1": 0, "n": 0}
                  for _ in MODEL_NAMES]
        for _ in range(len(cluster_rows)):
            cluster = cluster_rows[rng.randrange(len(cluster_rows))]
            for match in cluster:
                for i, item in enumerate(match):
                    acc = totals[i]
                    acc["brier"] += item["brier"]
                    acc["logloss"] += item["logloss"]
                    acc["top1"] += item["top1"]
                    acc["n"] += 1
        base = totals[0]
        for i in range(1, 5):
            model = totals[i]
            out = diffs[i]
            out["brier"].append(model["brier"] / model["n"] - base["brier"] / base["n"])
            out["logloss"].append(model["logloss"] / model["n"] - base["logloss"] / base["n"])
            out["top1"].append(100 * (model["top1"] - base["top1"]) / model["n"])

    print(f"\nPAIRED CLUSTER BOOTSTRAP: {BOOTSTRAP_REPS} reps, seed={SEED}, "
          f"{len(cluster_rows)} draw clusters")
    for i in range(1, 5):
        d = diffs[i]
        print(f"{MODEL_NAMES[i]:26s} "
              f"dBrier [{percentile(d['brier'], .025):+.6f}, {percentile(d['brier'], .975):+.6f}] "
              f"dLogLoss [{percentile(d['logloss'], .025):+.6f}, {percentile(d['logloss'], .975):+.6f}] "
              f"dTop1 [{percentile(d['top1'], .025):+.3f}, {percentile(d['top1'], .975):+.3f}] pp")


    # Independent holdout bootstrap. Temperature is frozen at alpha=1.00 there,
    # so it is exactly the bookmaker baseline and needs no separate interval.
    holdout_clusters = defaultdict(list)
    for row in holdout:
        holdout_clusters[row["draw"]].append(row["losses"])
    holdout_cluster_rows = list(holdout_clusters.values())
    holdout_rng = LCG(20261223)
    holdout_diffs = {i: {"brier": [], "logloss": []} for i in range(1, 4)}

    for _ in range(BOOTSTRAP_REPS):
        totals = [{"brier": 0.0, "logloss": 0.0, "n": 0} for _ in range(4)]
        for _ in range(len(holdout_cluster_rows)):
            cluster = holdout_cluster_rows[holdout_rng.randrange(len(holdout_cluster_rows))]
            for match in cluster:
                for i in range(4):
                    item = match[i]
                    totals[i]["brier"] += item["brier"]
                    totals[i]["logloss"] += item["logloss"]
                    totals[i]["n"] += 1
        base = totals[0]
        for i in range(1, 4):
            model = totals[i]
            holdout_diffs[i]["brier"].append(
                model["brier"] / model["n"] - base["brier"] / base["n"])
            holdout_diffs[i]["logloss"].append(
                model["logloss"] / model["n"] - base["logloss"] / base["n"])

    print(f"\nHOLDOUT CLUSTER BOOTSTRAP: {BOOTSTRAP_REPS} reps, seed=20261223, "
          f"{len(holdout_cluster_rows)} draw clusters")
    for i in range(1, 4):
        d = holdout_diffs[i]
        print(f"{MODEL_NAMES[i]:26s} "
              f"dBrier [{percentile(d['brier'], .025):+.6f}, {percentile(d['brier'], .975):+.6f}] "
              f"dLogLoss [{percentile(d['logloss'], .025):+.6f}, {percentile(d['logloss'], .975):+.6f}]")


if __name__ == "__main__":
    main()
