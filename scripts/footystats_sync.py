#!/usr/bin/env python3
"""Read-only FootyStats pilot for the active TotoBrief Super15 draw.

The collector never changes forecasts. It stores a timestamped provider snapshot
and separates pre-match fields from post-match observations.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

API_BASE = "https://api.football-data-api.com"
ARCHIVE = Path("totobrief-data.json")
OUTPUT = Path("footystats-data.json")
TIMEOUT = 25
MAX_REQUESTS = 60
MAX_TIME_DELTA_SECONDS = 4 * 60 * 60
HEADERS = {"Accept": "application/json", "User-Agent": "TotoLab-FootyStats-Pilot/1.0"}

_TRANSLIT = str.maketrans({
    "а":"a","б":"b","в":"v","г":"g","д":"d","е":"e","ё":"e","ж":"zh","з":"z",
    "и":"i","й":"i","к":"k","л":"l","м":"m","н":"n","о":"o","п":"p","р":"r",
    "с":"s","т":"t","у":"u","ф":"f","х":"h","ц":"ts","ч":"ch","ш":"sh","щ":"shch",
    "ъ":"","ы":"y","ь":"","э":"e","ю":"yu","я":"ya",
})

ALIASES = {
    "altrincham": {"oltrinhem", "oltrinkhem"},
    "barrow": {"barrou"},
    "billericay town": {"billerikei"},
    "brentwood town": {"brentvud"},
    "aveley": {"eveli"},
    "braintree": {"breintri"},
    "folkestone invicta": {"folkstoun invikta"},
    "maidstone united": {"meidston"},
    "hampton and richmond": {"hempton and richmond boro"},
    "maccabi ash dod": {"maccabi ironi ashdod"},
    "hebbern": {"hebburn"},
    "el qanah": {"olympic el qanah", "el qana", "el kana"},
    "petrojet": {"petrojet"},
    "king s lynn town": {"kings lynn town", "king s lynn town"},
    "dag and red": {"dagenham redbridge", "dagenham and redbridge"},
    "hearts": {"hart academy", "hart academy fc", "hearts gambia"},
    "dutch lions": {"gambian dutch lions", "dutch lions"},
}


class ProviderError(RuntimeError):
    pass


class ApiClient:
    def __init__(self, key: str, session: requests.Session | None = None):
        self.key = key
        self.session = session or requests.Session()
        self.requests_made = 0
        self.remaining: int | None = None

    def get(self, endpoint: str, **params: Any) -> Any:
        if self.requests_made >= MAX_REQUESTS:
            raise ProviderError(f"Local request safety limit reached ({MAX_REQUESTS})")
        self.requests_made += 1
        query = {"key": self.key, **params}
        response = self.session.get(
            f"{API_BASE}/{endpoint.lstrip('/')}",
            params=query,
            timeout=TIMEOUT,
            headers=HEADERS,
        )
        for header in ("x-ratelimit-requests-remaining", "X-RateLimit-Remaining"):
            if response.headers.get(header) is not None:
                try:
                    self.remaining = int(response.headers[header])
                except ValueError:
                    pass
        if response.status_code == 429:
            raise ProviderError("FootyStats rate limit reached (HTTP 429)")
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("success") is False:
            raise ProviderError(f"FootyStats returned an unsuccessful response: {payload!r}")
        return payload.get("data", payload)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_time(value: Any) -> tuple[datetime | None, str]:
    if value is None or value == "":
        return None, "missing"
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, timezone.utc), "unix"
        except (OverflowError, OSError, ValueError):
            return None, "invalid"
    raw = str(value).strip()
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None, "invalid"
    if dt.tzinfo is None:
        # TotoBrief's active draw startAt is naive. We retain this assumption
        # explicitly and never treat it as a confirmed source timezone.
        return dt.replace(tzinfo=timezone.utc), "assumed-utc-naive-source"
    return dt.astimezone(timezone.utc), "explicit-offset"


def normalize_name(value: Any) -> str:
    text = str(value or "").strip().lower().translate(_TRANSLIT)
    text = text.replace("&", " and ")
    text = re.sub(r"\b(fc|afc|sc|club|town|city)\b", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def alias_forms(value: str) -> set[str]:
    normalized = normalize_name(value)
    forms = {normalized}
    for key, aliases in ALIASES.items():
        key_forms = {normalize_name(key), *(normalize_name(x) for x in aliases)}
        if normalized in key_forms:
            forms.update(key_forms)
    return forms


def name_similarity(left: str, right: str) -> float:
    a, b = alias_forms(left), alias_forms(right)
    if a & b:
        return 1.0
    return max((difflib.SequenceMatcher(None, x, y).ratio() for x in a for y in b), default=0.0)


def split_match_name(name: str) -> tuple[str, str] | None:
    for separator in (" — ", " – ", " - ", " vs ", " v "):
        if separator in name:
            left, right = name.split(separator, 1)
            if left.strip() and right.strip():
                return left.strip(), right.strip()
    return None


def active_draw(archive: dict) -> dict:
    draws = archive.get("draws")
    if not isinstance(draws, list):
        raise ValueError("TotoBrief archive has no draws array")
    active = [d for d in draws if str(d.get("status", "")).lower() == "active"]
    if not active:
        raise ValueError("No active TotoBrief draw found")
    active.sort(key=lambda d: str(d.get("date") or ""), reverse=True)
    draw = active[0]
    matches = draw.get("matches")
    if not isinstance(matches, list) or len(matches) != 15:
        raise ValueError("Active draw must contain exactly 15 matches")
    return draw


def rows(payload: Any) -> list[dict]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            return [data]
    return []


def event_names(event: dict) -> tuple[str, str]:
    home = event.get("home_name") or event.get("homeName") or event.get("home")
    away = event.get("away_name") or event.get("awayName") or event.get("away")
    return str(home or ""), str(away or "")


def find_match(source_match: dict, events: list[dict]) -> tuple[str, dict | None, dict]:
    source_teams = split_match_name(str(source_match.get("name") or ""))
    if not source_teams:
        return "invalid-source-name", None, {}
    source_home, source_away = source_teams
    source_dt, source_time_kind = parse_time(source_match.get("startAt"))
    candidates = []
    same_teams_outside_time = []
    for event in events:
        home, away = event_names(event)
        if not home or not away:
            continue
        home_score = name_similarity(source_home, home)
        away_score = name_similarity(source_away, away)
        if home_score < 0.84 or away_score < 0.84:
            continue
        event_dt, event_time_kind = parse_time(event.get("date_unix") or event.get("date"))
        if source_dt is None or event_dt is None:
            same_teams_outside_time.append((event, home_score, away_score, None))
            continue
        delta = abs((event_dt - source_dt).total_seconds())
        detail = {
            "homeSimilarity": round(home_score, 3),
            "awaySimilarity": round(away_score, 3),
            "kickoffDeltaSeconds": int(delta),
            "sourceTimeInterpretation": source_time_kind,
            "providerTimeInterpretation": event_time_kind,
        }
        if delta <= MAX_TIME_DELTA_SECONDS:
            candidates.append((event, detail))
        else:
            same_teams_outside_time.append((event, home_score, away_score, delta))
    if len(candidates) == 1:
        return "matched", candidates[0][0], candidates[0][1]
    if len(candidates) > 1:
        return "ambiguous", None, {"candidateCount": len(candidates)}
    if same_teams_outside_time:
        return "time-mismatch", None, {"candidateCount": len(same_teams_outside_time)}
    return "not-found", None, {}


def safe_number(data: dict, *keys: str) -> float | int | None:
    for key in keys:
        value = data.get(key)
        if value is None or value == "" or value == -1 or value == "-1":
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number != number or number in (float("inf"), float("-inf")):
            continue
        return int(number) if number.is_integer() else number
    return None


def summarize_detail(detail: dict, captured_at: datetime, kickoff: datetime | None) -> dict:
    pre_match = {
        "xgHome": safe_number(detail, "team_a_xg_prematch"),
        "xgAway": safe_number(detail, "team_b_xg_prematch"),
        "totalXg": safe_number(detail, "total_xg_prematch"),
        "ppgHome": safe_number(detail, "pre_match_home_ppg"),
        "ppgAway": safe_number(detail, "pre_match_away_ppg"),
        "bttsPotential": safe_number(detail, "btts_potential"),
        "over25Potential": safe_number(detail, "o25_potential"),
    }
    post_match = {
        "xgHome": safe_number(detail, "team_a_xg"),
        "xgAway": safe_number(detail, "team_b_xg"),
        "totalXg": safe_number(detail, "total_xg"),
        "shotsHome": safe_number(detail, "team_a_shots"),
        "shotsAway": safe_number(detail, "team_b_shots"),
        "shotsOnTargetHome": safe_number(detail, "team_a_shotsOnTarget"),
        "shotsOnTargetAway": safe_number(detail, "team_b_shotsOnTarget"),
        "possessionHome": safe_number(detail, "team_a_possession"),
        "possessionAway": safe_number(detail, "team_b_possession"),
        "dangerousAttacksHome": safe_number(detail, "team_a_dangerous_attacks"),
        "dangerousAttacksAway": safe_number(detail, "team_b_dangerous_attacks"),
        "cornersHome": safe_number(detail, "team_a_corners"),
        "cornersAway": safe_number(detail, "team_b_corners"),
        "foulsHome": safe_number(detail, "team_a_fouls"),
        "foulsAway": safe_number(detail, "team_b_fouls"),
        "yellowCardsHome": safe_number(detail, "team_a_yellow_cards"),
        "yellowCardsAway": safe_number(detail, "team_b_yellow_cards"),
        "redCardsHome": safe_number(detail, "team_a_red_cards"),
        "redCardsAway": safe_number(detail, "team_b_red_cards"),
    }
    is_pre_kickoff = kickoff is not None and captured_at < kickoff
    has_prematch_xg = pre_match["xgHome"] is not None and pre_match["xgAway"] is not None
    status = str(detail.get("status") or "").lower()
    is_complete = status == "complete"
    return {
        "preMatch": pre_match,
        "postMatch": post_match if is_complete else None,
        "capturedBeforeKickoff": is_pre_kickoff,
        "preMatchXgUsableForForecast": bool(is_pre_kickoff and has_prematch_xg),
        "postMatchStatsArePredictive": False,
        "lineups": detail.get("lineups") if is_pre_kickoff else None,
        "h2h": detail.get("h2h"),
        "trends": detail.get("trends"),
        "providerStatus": status or "unknown",
        "injuries": {"status": "not-provided-by-footystats-api"},
    }


def build_snapshot(client: ApiClient, archive: dict) -> dict:
    draw = active_draw(archive)
    captured = utc_now()
    captured_iso = iso(captured)
    dates = set()
    for match in draw["matches"]:
        dt, _ = parse_time(match.get("startAt"))
        if dt:
            dates.add(dt.strftime("%Y-%m-%d"))
    if not dates:
        draw_dt, _ = parse_time(draw.get("date"))
        if draw_dt:
            dates.add(draw_dt.strftime("%Y-%m-%d"))

    league_payload = client.get("league-list", chosen_leagues_only="true")
    accessible_leagues = rows(league_payload)
    all_events: list[dict] = []
    for day in sorted(dates):
        payload = client.get("todays-matches", date=day, timezone="Etc/UTC")
        all_events.extend(rows(payload))

    # De-duplicate provider events by stable match ID.
    deduped = {}
    for event in all_events:
        event_id = event.get("id")
        if event_id is not None:
            deduped[str(event_id)] = event
    events = list(deduped.values())

    output_matches = []
    for source_match in draw["matches"]:
        status, event, match_meta = find_match(source_match, events)
        item = {
            "position": source_match.get("order"),
            "sourceName": source_match.get("name"),
            "sourceCompetition": source_match.get("championship"),
            "sourceKickoff": source_match.get("startAt"),
            "matchStatus": status,
            "matchMeta": match_meta,
            "provider": "FootyStats",
            "capturedAt": captured_iso,
            "predictiveUse": "disabled-until-live-coverage-and-timestamp-audit",
        }
        if event is not None:
            item["providerMatch"] = {
                "id": event.get("id"),
                "home": event_names(event)[0],
                "away": event_names(event)[1],
                "competitionId": event.get("competition_id"),
                "season": event.get("season"),
                "kickoff": iso(parse_time(event.get("date_unix") or event.get("date"))[0])
                if parse_time(event.get("date_unix") or event.get("date"))[0] else None,
                "homeTeamId": event.get("homeID"),
                "awayTeamId": event.get("awayID"),
            }
            try:
                detail = client.get("match", match_id=event["id"])
                provider_kickoff, _ = parse_time(detail.get("date_unix") or event.get("date_unix"))
                item["analytics"] = summarize_detail(detail, captured, provider_kickoff)
                item["detailStatus"] = "ok"
            except (ProviderError, requests.RequestException, ValueError, KeyError) as exc:
                item["detailStatus"] = "unavailable"
                item["detailError"] = str(exc)[:300]
        output_matches.append(item)

    return {
        "schemaVersion": 1,
        "source": "FootyStats",
        "provider": "FootyStats Football Data API",
        "draw": {"id": str(draw.get("id")), "number": str(draw.get("number")), "date": draw.get("date")},
        "capturedAt": captured_iso,
        "requestCount": client.requests_made,
        "providerRemainingRequests": client.remaining,
        "accessibleLeagueCount": len(accessible_leagues),
        "accessibleLeagues": [
            {
                "name": league.get("name"),
                "country": league.get("country"),
                "seasons": league.get("season") if isinstance(league.get("season"), list) else [],
            }
            for league in accessible_leagues
        ],
        "matchCount": len(output_matches),
        "matchedCount": sum(m["matchStatus"] == "matched" for m in output_matches),
        "matches": output_matches,
        "policy": {
            "predictiveUse": "disabled-until-coverage-and-timestamp-audit",
            "prematchXgOnlyIfCapturedBeforeKickoff": True,
            "postMatchXgAndStatsExcludedFromPrediction": True,
            "noForecastOrGeneratorChanges": True,
            "injuries": "not-provided-by-footystats-api",
            "sourceKickoffTimezone": "naive TotoBrief timestamps are interpreted as UTC for matching and flagged",
        },
    }


def main() -> int:
    key = os.environ.get("FOOTYSTATS_API_KEY", "").strip()
    if not key:
        print("FOOTYSTATS_API_KEY is not configured; FootyStats pilot skipped.")
        return 0
    if not ARCHIVE.exists():
        print(f"Required archive not found: {ARCHIVE}", file=sys.stderr)
        return 2
    try:
        archive = json.loads(ARCHIVE.read_text(encoding="utf-8"))
        client = ApiClient(key)
        snapshot = build_snapshot(client, archive)
    except (OSError, ValueError, ProviderError, requests.RequestException) as exc:
        print(f"FootyStats collection failed: {exc}", file=sys.stderr)
        return 1
    temp = OUTPUT.with_suffix(".json.tmp")
    temp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(OUTPUT)
    print(
        f"FootyStats snapshot saved: {snapshot['matchedCount']}/{snapshot['matchCount']} matches; "
        f"{snapshot['requestCount']}/{MAX_REQUESTS} local requests used."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
