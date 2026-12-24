#!/usr/bin/env python3
"""Build leak-safe Super15 analytics and walk-forward comparison vs bookmaker."""
import json
import math
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "super15-data.json"
OUT = ROOT / "super15-analytics.json"
SIGNS = ("1", "X", "2")


def norm(values):
    """Normalize a valid 1/X/2 percentage vector; reject malformed source data."""
    if not isinstance(values, list) or len(values) != 3:
        return None
    try:
        vals = [float(x) for x in values]
    except (TypeError, ValueError):
        return None
    if any(not math.isfinite(x) or x < 0 or x > 100 for x in vals):
        return None
    total = sum(vals)
    if total <= 0 or not 90 <= total <= 110:
        return None
    normalized = [x / total for x in vals]
    return normalized if abs(sum(normalized) - 1.0) <= 1e-12 else None


def _aware_datetime(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def is_verified_pre_match_quote(match, market="bookmaker"):
    """A quote is predictive input only with an explicit capture time before kickoff."""
    kickoff = _aware_datetime(match.get("startAt") or match.get("start_at") or match.get("kickoffAt"))
    timestamp_keys = {
        "bookmaker": ("bookmakerCapturedAt", "bookmakerTimestamp", "bookmakerUpdatedAt"),
        "pool": ("poolCapturedAt", "poolTimestamp", "poolUpdatedAt"),
        "pinnacle": ("pinnacleCapturedAt", "pinnacleTimestamp", "pinnacleUpdatedAt"),
    }
    if kickoff is None or market not in timestamp_keys:
        return False
    captured_value = next((match.get(key) for key in timestamp_keys[market] if match.get(key)), None)
    captured = _aware_datetime(captured_value)
    return captured is not None and captured < kickoff


def blend(a, b, weight):
    return [x * (1 - weight) + y * weight for x, y in zip(a, b)]


def smoothed(counts, prior, strength=8.0):
    n = sum(counts)
    return [(counts[i] + prior[i] * strength) / (n + strength) for i in range(3)]


def temperature_transform(probs, alpha):
    powered = [max(1e-12, p) ** alpha for p in probs]
    total = sum(powered)
    return [x / total for x in powered]


def select_temperature(history):
    """Choose a probability-sharpening exponent using earlier matches only."""
    if len(history) < 100:
        return 1.0
    best_alpha, best_loss = 1.0, float("inf")
    for step in range(11, 32):
        alpha = step / 20.0  # 0.55 .. 1.55, in 0.05 increments
        loss = 0.0
        for probs, actual in history:
            adjusted = temperature_transform(probs, alpha)
            loss -= math.log(max(1e-12, adjusted[actual]))
        loss /= len(history)
        loss += 0.01 * (alpha - 1.0) ** 2
        if loss < best_loss:
            best_alpha, best_loss = alpha, loss
    return best_alpha

def metric_add(bucket, probs, actual):
    bucket["n"] += 1
    bucket["brier"] += sum((probs[i] - (1.0 if i == actual else 0.0)) ** 2 for i in range(3))
    bucket["logloss"] += -math.log(max(1e-12, probs[actual]))
    bucket["top1"] += int(max(range(3), key=lambda i: probs[i]) == actual)


def metric_finish(bucket):
    n = bucket["n"]
    if not n:
        return {"n": 0}
    return {
        "n": n,
        "brier": round(bucket["brier"] / n, 6),
        "logloss": round(bucket["logloss"] / n, 6),
        "top1AccuracyPct": round(100 * bucket["top1"] / n, 3),
    }



def is_completed_draw(draw):
    """Only a fully resolved 15-match draw may update predictive history."""
    if not isinstance(draw, dict):
        return False
    status = str(draw.get("status") or "").lower()
    if status in ("partial", "ongoing", "upcoming", "live", "scheduled", "pending", "future", "in_progress", "in-progress", "active"):
        return False
    matches = draw.get("matches")
    return isinstance(matches, list) and len(matches) == 15 and all(
        isinstance(match, dict) and str(match.get("result") or "").upper() in SIGNS
        for match in matches
    )


def team_key(value):
    return " ".join(str(value or "").lower().replace("ё", "е").split())


def group_draws_by_date(draws):
    """Return chronological date batches; no within-date result may enter another draw's history."""
    batches = []
    for draw in draws:
        draw_date = str(draw.get("date") or "")
        if not batches or batches[-1][0] != draw_date:
            batches.append((draw_date, []))
        batches[-1][1].append(draw)
    return [batch for _, batch in batches]


def descriptive_pool_analysis(features):
    """Describe archived Pool/bookmaker differences; never treat Pool as a timed predictor."""
    groups = [
        ("gap_under_3pp", lambda gap: gap < 3),
        ("gap_3_to_5pp", lambda gap: 3 <= gap < 5),
        ("gap_5_to_8pp", lambda gap: 5 <= gap < 8),
        ("gap_8_to_12pp", lambda gap: 8 <= gap < 12),
        ("gap_12pp_plus", lambda gap: gap >= 12),
        ("pool_favorite_agrees", None),
        ("pool_favorite_differs", None),
        ("pool_draw_28_to_32pct", None),
        ("bookmaker_draw_28_to_32pct", None),
    ]
    samples = {name: [] for name, _ in groups}
    all_rows = []
    for row in features:
        actual = row.get("actual")
        book, pool = row.get("bookmaker"), row.get("pool")
        if actual not in SIGNS or not book or not pool:
            continue
        y = SIGNS.index(actual)
        gap = max(abs(float(x)) for x in row.get("poolMinusBookmakerPp") or [0, 0, 0])
        b_fav, p_fav = max(range(3), key=lambda i: book[i]), max(range(3), key=lambda i: pool[i])
        record = (book, pool, y)
        all_rows.append(record)
        for name, predicate in groups:
            if name.startswith("gap_") and predicate(gap):
                samples[name].append(record)
            elif name == "pool_favorite_agrees" and p_fav == b_fav:
                samples[name].append(record)
            elif name == "pool_favorite_differs" and p_fav != b_fav:
                samples[name].append(record)
            elif name == "pool_draw_28_to_32pct" and 0.28 <= pool[1] <= 0.32:
                samples[name].append(record)
            elif name == "bookmaker_draw_28_to_32pct" and 0.28 <= book[1] <= 0.32:
                samples[name].append(record)

    def summarize(records):
        n = len(records)
        if not n:
            return {"n": 0}
        outcomes = [0, 0, 0]
        book_top = pool_top = 0
        book_brier = pool_brier = book_logloss = pool_logloss = 0.0
        for book, pool, y in records:
            outcomes[y] += 1
            book_top += int(max(range(3), key=lambda i: book[i]) == y)
            pool_top += int(max(range(3), key=lambda i: pool[i]) == y)
            book_brier += sum((book[i] - (1.0 if i == y else 0.0)) ** 2 for i in range(3))
            pool_brier += sum((pool[i] - (1.0 if i == y else 0.0)) ** 2 for i in range(3))
            book_logloss -= math.log(max(1e-12, book[y]))
            pool_logloss -= math.log(max(1e-12, pool[y]))
        return {
            "n": n,
            "outcomePct": {SIGNS[i]: round(100 * outcomes[i] / n, 2) for i in range(3)},
            "bookmakerTop1Pct": round(100 * book_top / n, 2),
            "poolTop1Pct": round(100 * pool_top / n, 2),
            "bookmakerBrier": round(book_brier / n, 6),
            "poolBrier": round(pool_brier / n, 6),
            "bookmakerLogLoss": round(book_logloss / n, 6),
            "poolLogLoss": round(pool_logloss / n, 6),
        }

    return {
        "warning": "Descriptive only. Archived Pool capture time is unverified; these statistics are not evidence of pre-match predictive value and are excluded from the walk-forward model.",
        "allMatches": summarize(all_rows),
        "groups": {name: summarize(records) for name, records in samples.items()},
    }


def descriptive_position_analysis(features):
    """Describe bookmaker performance by coupon position and time split."""
    dates = sorted({row.get("drawDate") for row in features if row.get("drawDate")})
    midpoint = dates[len(dates) // 2] if dates else None

    def summarize(rows):
        valid = [row for row in rows if row.get("actual") in SIGNS and row.get("bookmaker")]
        n = len(valid)
        if not n:
            return {"n": 0}
        top1 = brier = logloss = 0.0
        for row in valid:
            probs = row["bookmaker"]
            actual = SIGNS.index(row["actual"])
            top1 += int(max(range(3), key=lambda i: probs[i]) == actual)
            brier += sum((probs[i] - (1.0 if i == actual else 0.0)) ** 2 for i in range(3))
            logloss -= math.log(max(1e-12, probs[actual]))
        return {
            "n": n,
            "top1AccuracyPct": round(100 * top1 / n, 2),
            "brier": round(brier / n, 6),
            "logloss": round(logloss / n, 6),
        }

    positions = {}
    for position in range(1, 16):
        rows = [row for row in features if row.get("matchOrder") == position]
        positions[str(position)] = {
            "all": summarize(rows),
            "earlier": summarize([row for row in rows if midpoint and row.get("drawDate") < midpoint]),
            "later": summarize([row for row in rows if midpoint and row.get("drawDate") >= midpoint]),
        }
    return {
        "splitDate": midpoint,
        "warning": "Descriptive diagnostics only. Per-position samples are small and should not be used as predictive adjustments without prospective validation.",
        "positions": positions,
    }



def bookmaker_calibration_analysis(features):
    """Describe archived bookmaker probability calibration; diagnostics only."""
    valid = [r for r in features if r.get("actual") in SIGNS and r.get("bookmaker")]
    bins = [("under_30",0,.30),("30_to_35",.30,.35),("35_to_40",.35,.40),
            ("40_to_45",.40,.45),("45_to_50",.45,.50),("50_to_60",.50,.60),("60_plus",.60,1.01)]
    top = {n:{"n":0,"pred":0.0,"hits":0} for n,_,_ in bins}
    classes = {sg:{n:{"n":0,"pred":0.0,"hits":0} for n,_,_ in bins} for sg in SIGNS}
    for r in valid:
        p=r["bookmaker"]; y=SIGNS.index(r["actual"]); k=max(range(3),key=lambda i:p[i])
        for name,lo,hi in bins:
            if lo <= p[k] < hi:
                b=top[name]; b["n"]+=1; b["pred"]+=p[k]; b["hits"]+=int(k==y); break
        for i,sg in enumerate(SIGNS):
            for name,lo,hi in bins:
                if lo <= p[i] < hi:
                    b=classes[sg][name]; b["n"]+=1; b["pred"]+=p[i]; b["hits"]+=int(i==y); break
    def finish(b):
        n=b["n"]
        return {"n":n,"meanPredictedPct":round(100*b["pred"]/n,2),"observedPct":round(100*b["hits"]/n,2)} if n else {"n":0}
    return {
        "warning":"Descriptive calibration diagnostic on archived bookmaker probabilities. Small bins are noisy; do not use as a model adjustment without a separate walk-forward test.",
        "sampleSize":len(valid),
        "topChoiceConfidence":{n:finish(b) for n,b in top.items()},
        "classProbabilityBins":{sg:{n:finish(b) for n,b in group.items()} for sg,group in classes.items()}
    }



def draw_calibration_research(features):
    """All-match draw calibration research with descriptive strata and a chronological holdout."""
    valid = []
    for r in features:
        if r.get("actual") not in SIGNS or not r.get("bookmaker"):
            continue
        p = r["bookmaker"]
        pool = r.get("pool")
        gap = r.get("poolMinusBookmakerPp")
        valid.append({
            "date": str(r.get("drawDate") or ""),
            "league": str(r.get("league") or ""),
            "sport": str(r.get("league") or "").split(".")[0].strip(),
            "x": float(p[1]) * 100,
            "favorite": max(float(p[0]), float(p[2])) * 100,
            "draw": int(r["actual"] == "X"),
            "poolX": float(pool[1]) * 100 if pool and len(pool) == 3 else None,
            "gapX": float(gap[1]) if gap and len(gap) == 3 else None,
        })

    def wilson(k, n, z=1.96):
        if not n:
            return None
        q = k / n
        den = 1 + z*z/n
        mid = (q + z*z/(2*n)) / den
        half = z * math.sqrt(q*(1-q)/n + z*z/(4*n*n)) / den
        return [round(100*(mid-half), 2), round(100*(mid+half), 2)]

    def summarize(rows):
        n = len(rows)
        k = sum(x["draw"] for x in rows)
        mean = sum(x["x"] for x in rows) / n if n else 0.0
        ci = wilson(k, n)
        return {
            "matches": n,
            "draws": k,
            "observedDrawPct": round(100*k/n, 2) if n else None,
            "meanBookmakerXPct": round(mean, 2) if n else None,
            "differencePp": round(100*k/n-mean, 2) if n else None,
            "observedDrawWilson95Pct": ci,
            "differenceWilson95Pp": [round(ci[0]-mean, 2), round(ci[1]-mean, 2)] if ci else None,
        }

    x_bins = [
        ("under_25", lambda x: x < 25),
        ("25_to_under_28", lambda x: 25 <= x < 28),
        ("28_to_under_31", lambda x: 28 <= x < 31),
        ("31_to_under_34", lambda x: 31 <= x < 34),
        ("34_to_under_37", lambda x: 34 <= x < 37),
        ("37_plus", lambda x: x >= 37),
    ]
    def grouped(rows, key, bins):
        return {name: summarize([r for r in rows if pred(r[key])]) for name, pred in bins}

    ordered = sorted(valid, key=lambda r: r["date"])
    date_values = sorted({r["date"] for r in ordered if r["date"]})
    thirds = []
    if date_values:
        cuts = [0, len(date_values)//3, (2*len(date_values))//3, len(date_values)]
        for i in range(3):
            ds = set(date_values[cuts[i]:cuts[i+1]])
            subset = [r for r in ordered if r["date"] in ds and 25 <= r["x"] < 34]
            thirds.append({
                "period": i+1,
                "from": min(ds) if ds else None,
                "to": max(ds) if ds else None,
                **summarize(subset),
            })

    favorite_bins = [
        ("under_40", lambda x: x < 40),
        ("40_to_under_45", lambda x: 40 <= x < 45),
        ("45_to_under_50", lambda x: 45 <= x < 50),
        ("50_plus", lambda x: x >= 50),
    ]
    league_groups = defaultdict(list)
    for r in valid:
        parts = [x.strip() for x in r["league"].split(".")]
        league_key = ".".join(parts[:2]) if len(parts) >= 2 else r["league"]
        league_groups[league_key].append(r)
    leagues = [
        {"league": name, **summarize(rows)}
        for name, rows in league_groups.items() if len(rows) >= 25
    ]
    leagues.sort(key=lambda x: x["matches"], reverse=True)

    # Joint bookmaker draw-probability x favorite-strength strata.
    # These are exploratory cells; small samples are retained but flagged.
    interaction = []
    favorite_interaction_bins = [
        ("under_40", lambda x: x < 40),
        ("40_to_under_45", lambda x: 40 <= x < 45),
        ("45_plus", lambda x: x >= 45),
    ]
    interaction_x_bins = [
        ("under_28", lambda x: x < 28),
        ("28_to_under_31", lambda x: 28 <= x < 31),
        ("31_to_under_34", lambda x: 31 <= x < 34),
        ("34_plus", lambda x: x >= 34),
    ]
    for x_name, x_pred in interaction_x_bins:
        for fav_name, fav_pred in favorite_interaction_bins:
            cell = [r for r in valid if x_pred(r["x"]) and fav_pred(r["favorite"])]
            interaction.append({
                "bookmakerXBand": x_name,
                "favoriteBand": fav_name,
                **summarize(cell),
                "sampleWarning": "Small sample; do not use as a predictive rule." if len(cell) < 50 else None,
            })

    # Track the previously selected 31-34% X band across the same three
    # calendar thirds to see whether the apparent uplift persists over time.
    x31_34_thirds = []
    if date_values:
        for i in range(3):
            ds = set(date_values[cuts[i]:cuts[i+1]])
            subset = [r for r in ordered if r["date"] in ds and 31 <= r["x"] < 34]
            x31_34_thirds.append({
                "period": i+1,
                "from": min(ds) if ds else None,
                "to": max(ds) if ds else None,
                **summarize(subset),
            })

    gap_bins = [
        ("pool_x_5pp_or_more_below_book", lambda x: x <= -5),
        ("pool_x_2_to_5pp_below_book", lambda x: -5 < x <= -2),
        ("pool_x_within_2pp", lambda x: -2 < x < 2),
        ("pool_x_2_to_5pp_above_book", lambda x: 2 <= x < 5),
        ("pool_x_5pp_or_more_above_book", lambda x: x >= 5),
    ]
    pool_rows = [r for r in valid if r["gapX"] is not None]
    pool_gap = {
        name: summarize([r for r in pool_rows if pred(r["gapX"])])
        for name, pred in gap_bins
    }
    pool_gap_controlled = {
        name: summarize([r for r in pool_rows if pred(r["gapX"]) and 25 <= r["x"] < 34])
        for name, pred in gap_bins
    }

    # Chronological holdout: select one fixed bookmaker-X band on the first 2/3,
    # then evaluate that same band once on the final 1/3.
    split_idx = max(1, (2*len(date_values))//3) if date_values else 0
    split_date = date_values[split_idx] if split_idx < len(date_values) else None
    train = [r for r in ordered if split_date and r["date"] < split_date]
    test = [r for r in ordered if split_date and r["date"] >= split_date]
    train_candidates = []
    for name, pred in x_bins:
        group = [r for r in train if pred(r["x"])]
        if len(group) >= 50:
            result = summarize(group)
            train_candidates.append({"band": name, **result})
    selected = max(train_candidates, key=lambda x: x["differencePp"]) if train_candidates else None
    selected_pred = next((pred for name, pred in x_bins if selected and name == selected["band"]), None)
    test_group = [r for r in test if selected_pred and selected_pred(r["x"])]
    return {
        "warning": "Descriptive calibration, not causal proof. All valid matches are included in each probability band. Wilson intervals quantify sampling uncertainty; overlapping league/period analyses are exploratory. Archived Pool capture timestamps are unverified, so Pool results are descriptive only and never predictive inputs.",
        "sampleSize": len(valid),
        "allMatches": summarize(valid),
        "bookmakerXProbabilityBands": grouped(valid, "x", x_bins),
        "timeThirdsForX25to34": thirds,
        "favoriteProbabilityBands": grouped(valid, "favorite", favorite_bins),
        "bookmakerXByFavoriteInteraction": interaction,
        "timeThirdsForX31to34": x31_34_thirds,
        "leaguesMin25Matches": leagues,
        "poolBookmakerGapAll": pool_gap,
        "poolBookmakerGapWithinBookmakerX25to34": pool_gap_controlled,
        "walkForwardHoldout": {
            "selectionRule": "First two-thirds of calendar dates; choose the bookmaker-X band with the largest observed-minus-mean-bookmaker gap among fixed bands with at least 50 training matches. Evaluate unchanged band on final third.",
            "splitDate": split_date,
            "trainingCandidates": train_candidates,
            "selectedOnTraining": selected,
            "untouchedTest": {"from": split_date, "to": date_values[-1] if date_values else None, "band": selected["band"] if selected else None, **summarize(test_group)},
        },
    }


def main():
    if not ARCHIVE.exists():
        raise RuntimeError("super15-data.json not found")
    archive = json.loads(ARCHIVE.read_text(encoding="utf-8"))
    draws = archive.get("draws")
    if not isinstance(draws, list) or not draws:
        raise RuntimeError("Archive has no draws")
    if any(not isinstance(d, dict) or len(d.get("matches", [])) != 15 for d in draws):
        raise RuntimeError("Archive validation failed: every draw must contain exactly 15 matches")
    draws = sorted(draws, key=lambda d: (str(d.get("date") or ""), int(d.get("number") or d.get("id") or 0)))

    global_counts = [0, 0, 0]
    position_counts = [[0, 0, 0] for _ in range(15)]
    position_transitions = [[ [0, 0, 0] for _ in range(3)] for _ in range(15)]
    previous_position_result = [None] * 15
    league_counts = defaultdict(lambda: [0, 0, 0])
    team_counts = defaultdict(lambda: [0, 0, 0])
    team_home_counts = defaultdict(lambda: [0, 0, 0])
    team_away_counts = defaultdict(lambda: [0, 0, 0])
    team_recent = defaultdict(list)

    metrics = {
        name: {"n": 0, "brier": 0.0, "logloss": 0.0, "top1": 0}
        for name in ("bookmaker", "bookmaker_position_10",
                     "bookmaker_league_10", "bookmaker_team_10",
                     "bookmaker_temperature_walkforward")
    }
    predictive_metrics = {
        name: {"n": 0, "brier": 0.0, "logloss": 0.0, "top1": 0}
        for name in metrics
    }
    predictive_evaluated = 0
    calibration_history = []
    feature_rows = []
    evaluated = 0
    pool_evaluated = 0

    # All draws sharing a calendar date form one batch. No same-date result
    # is available to any other draw on that date because intraday order is unknown.
    date_batches = group_draws_by_date(draws)
    completed_draws_before = 0
    for draw_group in date_batches:
        current_rows = []
        temperature_alpha = select_temperature(calibration_history)
        prior_n = sum(global_counts)
        global_prior = ([x / prior_n for x in global_counts] if prior_n else [1/3, 1/3, 1/3])
        for draw in draw_group:
            draw_complete = is_completed_draw(draw)
            draw_id = draw.get("id", draw.get("number"))
            for index, match in enumerate(draw.get("matches", [])):
                actual = SIGNS.index(str(match.get("result", "")).upper()) if str(match.get("result", "")).upper() in SIGNS else None
                book = norm(match.get("bookmaker"))
                pool = norm(match.get("pool"))
                league = str(match.get("championship") or "").strip()
                home = team_key(match.get("home"))
                away = team_key(match.get("away"))
                pos_counts = position_counts[index][:]
                pos_n = sum(pos_counts)
                pos_prior = smoothed(pos_counts, global_prior)
                transition = None
                prev_result = previous_position_result[index]
                if prev_result is not None:
                    transition_counts = position_transitions[index][prev_result][:]
                    transition_n = sum(transition_counts)
                    transition = {
                        "previousResult": SIGNS[prev_result],
                        "counts": dict(zip(SIGNS, transition_counts)),
                        "n": transition_n,
                        "probabilities": smoothed(transition_counts, global_prior),
                    }
                league_prior_counts = league_counts[league][:]
                league_n = sum(league_prior_counts)
                league_prob = smoothed(league_prior_counts, global_prior)
    
                home_all = team_counts[home][:]
                away_all = team_counts[away][:]
                home_n, away_n = sum(home_all), sum(away_all)
                home_prior = smoothed(home_all, global_prior)
                away_prior = smoothed(away_all, global_prior)
                team_prob = [
                    (home_prior[0] + away_prior[2]) / 2,
                    (home_prior[1] + away_prior[1]) / 2,
                    (home_prior[2] + away_prior[0]) / 2,
                ]
                team_prob_sum = sum(team_prob)
                if team_prob_sum:
                    team_prob = [x / team_prob_sum for x in team_prob]
    
                gap = ([round((pool[i] - book[i]) * 100, 3) for i in range(3)] if book and pool else None)
                flags = []
                if gap and max(abs(x) for x in gap) >= 8:
                    flags.append("pool_bookmaker_gap_8pp")
                if pool and max(pool) >= 0.56:
                    flags.append("pool_heavy_favorite_56pct")
                if book and 0.28 <= book[1] <= 0.32:
                    flags.append("bookmaker_draw_28_32pct")
                if book and max(book) - min(book) <= 0.08:
                    flags.append("balanced_bookmaker_line")
    
                feature = {
                    "drawId": draw_id,
                    "drawNumber": draw.get("number"),
                    "drawDate": draw.get("date"),
                    "matchOrder": index + 1,
                    "match": match.get("name"),
                    "home": match.get("home"),
                    "away": match.get("away"),
                    "league": league,
                    "actual": match.get("result"),
                    "bookmaker": [round(x, 6) for x in book] if book else None,
                    "bookmakerTemperatureAlpha": round(temperature_alpha, 3),
                    "pool": [round(x, 6) for x in pool] if pool else None,
                    "poolMinusBookmakerPp": gap,
                    "flags": flags,
                    "historyAvailableBeforeDraw": {
                        "completedDraws": completed_draws_before,
                        "priorMatches": prior_n,
                    },
                    "positionHistory": {
                        "counts": dict(zip(SIGNS, pos_counts)),
                        "n": pos_n,
                        "probabilities": [round(x, 6) for x in pos_prior],
                        "transition": transition,
                    },
                    "leagueHistory": {
                        "counts": dict(zip(SIGNS, league_prior_counts)),
                        "n": league_n,
                        "probabilities": [round(x, 6) for x in league_prob],
                    },
                    "teamHistory": {
                        "home": {"matches": home_n, "counts": dict(zip(SIGNS, home_all)),
                                 "recent5": team_recent[home][-5:]},
                        "away": {"matches": away_n, "counts": dict(zip(SIGNS, away_all)),
                                 "recent5": team_recent[away][-5:]},
                        "matchPerspectivePrior": [round(x, 6) for x in team_prob],
                    },
                }
                bookmaker_pre_match = is_verified_pre_match_quote(match, "bookmaker")
                pool_pre_match = is_verified_pre_match_quote(match, "pool")
                feature["quoteProvenance"] = {
                    "bookmaker": "verified_pre_match" if bookmaker_pre_match else "unverified",
                    "pool": "verified_pre_match" if pool_pre_match else "unverified",
                }
                current_rows.append((feature, actual, book, pool, pos_prior, league_prob, team_prob,
                                     draw_complete, bookmaker_pre_match))

        for feature, actual, book, pool, pos_prior, league_prob, team_prob, draw_complete, bookmaker_pre_match in current_rows:
            feature_rows.append(feature)
            if actual is None or book is None:
                continue
            evaluated += 1
            # Historical archive scores are descriptive because quote capture time
            # is not guaranteed to precede kickoff.
            metric_add(metrics["bookmaker"], book, actual)
            metric_add(metrics["bookmaker_position_10"], blend(book, pos_prior, 0.10), actual)
            metric_add(metrics["bookmaker_league_10"], blend(book, league_prob, 0.10), actual)
            metric_add(metrics["bookmaker_team_10"], blend(book, team_prob, 0.10), actual)
            metric_add(metrics["bookmaker_temperature_walkforward"],
                       temperature_transform(book, temperature_alpha), actual)
            # Only explicitly timestamped pre-kickoff quotes may enter predictive
            # backtests or temperature calibration.
            if bookmaker_pre_match:
                predictive_evaluated += 1
                metric_add(predictive_metrics["bookmaker"], book, actual)
                metric_add(predictive_metrics["bookmaker_position_10"], blend(book, pos_prior, 0.10), actual)
                metric_add(predictive_metrics["bookmaker_league_10"], blend(book, league_prob, 0.10), actual)
                metric_add(predictive_metrics["bookmaker_team_10"], blend(book, team_prob, 0.10), actual)
                metric_add(predictive_metrics["bookmaker_temperature_walkforward"],
                           temperature_transform(book, temperature_alpha), actual)
                if draw_complete:
                    calibration_history.append((book, actual))
            if pool is not None:
                pool_evaluated += 1

        # Only now incorporate this draw's results into history for later draws.
        for draw in draw_group:
            if not is_completed_draw(draw):
                continue
            for index, match in enumerate(draw.get("matches", [])):
                result = str(match.get("result", "")).upper()
                if result not in SIGNS:
                    continue
                y = SIGNS.index(result)
                global_counts[y] += 1
                position_counts[index][y] += 1
                if previous_position_result[index] is not None:
                    position_transitions[index][previous_position_result[index]][y] += 1
                previous_position_result[index] = y
                league = str(match.get("championship") or "").strip()
                league_counts[league][y] += 1
                home = team_key(match.get("home"))
                away = team_key(match.get("away"))
                if home:
                    team_counts[home][y] += 1
                    team_home_counts[home][y] += 1
                    team_recent[home].append(result)
                if away:
                    away_y = 2 if y == 0 else (0 if y == 2 else 1)
                    team_counts[away][away_y] += 1
                    team_away_counts[away][away_y] += 1
                    team_recent[away].append(SIGNS[away_y])
            completed_draws_before += 1

    payload = {
        "schemaVersion": 1,
        "source": "Super15",
        "sourceArchive": "super15-data.json",
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "method": "walk_forward_date_batch",
        "leakagePolicy": "All draws sharing a calendar date are processed as one batch. Only earlier fully resolved 15-match draws update historical features. Partial/live/upcoming draws are excluded from training. A bookmaker/Pool/Pinnacle quote is eligible for predictive backtests only when its explicit timezone-aware capture timestamp is earlier than kickoff; current archive quotes without that provenance are descriptive only and excluded from predictive backtests and calibration.",
        "scope": {
            "draws": len(draws),
            "dateBatches": len(date_batches),
            "completedDraws": sum(1 for d in draws if is_completed_draw(d)),
            "partialDraws": sum(1 for d in draws if str(d.get("status") or "").lower() == "partial"),
            "liveDraws": sum(1 for d in draws if str(d.get("status") or "").lower() in ("ongoing", "upcoming", "live", "scheduled", "pending", "future", "in_progress", "in-progress", "active")),
            "sameDateMultiDrawBatches": sum(1 for group in date_batches if len(group) > 1),
            "firstDraw": draws[0].get("number"),
            "lastDraw": draws[-1].get("number"),
            "featureRows": len(feature_rows),
            "evaluatedMatches": evaluated,
            "matchesWithPool": pool_evaluated,
            "historicalWindow": "All validated draws currently present in super15-data.json",
        },
        "availableFields": {
            "perMatch": ["bookmaker probabilities", "pool probabilities", "pool-minus-bookmaker gap",
                         "position history", "position transition", "league prior", "team prior",
                         "recent team results", "pattern flags"],
            "sameDrawPool": "Stored in the archive, but its exact pre-match capture time is unverified; use for descriptive analysis only, never as a walk-forward predictor.",
            "notAvailableHistorically": ["intraday pool changes", "15-minute/1-hour money flows",
                                         "late bookmaker line movement", "large-ticket waves",
                                         "time-stamped pre-kickoff snapshots"],
        },
        "poolDescriptiveAnalysis": descriptive_pool_analysis(feature_rows),
        "positionDescriptiveAnalysis": descriptive_position_analysis(feature_rows),
        "bookmakerCalibrationAnalysis": bookmaker_calibration_analysis(feature_rows),
        "drawCalibrationResearch": draw_calibration_research(feature_rows),
        "backtest": {
            "baseline": "Only bookmaker probabilities with verified pre-kickoff capture timestamps",
            "metrics": {name: metric_finish(bucket) for name, bucket in predictive_metrics.items()},
            "preMatchVerifiedMatches": predictive_evaluated,
            "archiveDescriptiveMetrics": {name: metric_finish(bucket) for name, bucket in metrics.items()},
            "note": "Predictive metrics and temperature calibration use only explicit timezone-aware bookmaker capture timestamps earlier than kickoff. The current archives have no such verified timestamps, so predictive metrics remain unavailable. archiveDescriptiveMetrics score stored historical quote snapshots after the fact and must not be interpreted as pre-match predictive performance. Pool remains descriptive only. No generator changes are made.",
        },
        "features": feature_rows,
    }
    temp = OUT.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, OUT)
    print("Analytics ready: draws=%d, date_batches=%d, rows=%d, evaluated=%d, pool=%d" %
          (len(draws), len(date_batches), len(feature_rows), evaluated, pool_evaluated))
    for name, result in payload["backtest"]["metrics"].items():
        print("%s: %s" % (name, result))


if __name__ == "__main__":
    main()
