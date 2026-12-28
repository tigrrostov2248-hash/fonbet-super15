# Live pilot trigger: run after API_FOOTBALL_KEY is configured in repository Actions secrets.
#!/usr/bin/env python3
"""Build a timestamped, read-only API-Football context snapshot for the active Toto15 draw.

No provider data is fed into forecast-15.js by this first-stage collector.
Only fixtures, completed recent form, H2H, standings, injuries and near-kickoff
lineups are collected. Every section carries retrieval provenance.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import requests

BASE_URL = "https://v3.football.api-sports.io"
INPUT = Path("totobrief-data.json")
OUTPUT = Path("football-data.json")
MAX_REQUESTS = 90
TIMEOUT = 25
HEADERS = {"Accept": "application/json", "User-Agent": "TotoLab-Football-Context/1.0"}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


_CYRILLIC = str.maketrans({
    "а":"a","б":"b","в":"v","г":"g","д":"d","е":"e","ё":"yo","ж":"zh",
    "з":"z","и":"i","й":"i","к":"k","л":"l","м":"m","н":"n","о":"o",
    "п":"p","р":"r","с":"s","т":"t","у":"u","ф":"f","х":"h","ц":"ts",
    "ч":"ch","ш":"sh","щ":"shch","ъ":"","ы":"y","ь":"","э":"e","ю":"yu","я":"ya",
})
# Common Russian spellings that differ materially from literal transliteration.
_TEAM_ALIASES = {
    "oltrinkhem": "altrincham",
    "kingz linn": "kings lynn",
    "spennimur": "spennymoor",
    "billerikei": "billericay",
    "breintri": "braintree",
    "brentvud": "brentwood",
    "eveli": "aveley",
    "kharts": "hearts",
    "vorkshop": "worksop",
    "khebbern": "hebburn",
    "petrodzhet": "petrojet",
    "khemel khempsted": "hemel hempstead",
    "khempton": "hampton",
}


def normalize_name(value: Any) -> str:
    value = str(value or "").casefold().translate(_CYRILLIC).replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    tokens = [t for t in value.split() if t not in {"fc", "cf", "sc", "afc", "club"}]
    normalized = " ".join(tokens)
    for source, target in _TEAM_ALIASES.items():
        normalized = re.sub(r"(?<![a-z0-9])" + re.escape(source) + r"(?![a-z0-9])", target, normalized)
    return normalized


def similarity(a: Any, b: Any) -> float:
    left, right = normalize_name(a), normalize_name(b)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    return SequenceMatcher(None, left, right).ratio()


def match_fixture(target: dict[str, Any], fixtures: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    """Strict, ambiguity-safe team matching. Never guess on a weak or tied match."""
    home = str(target.get("name") or "").split(" — ", 1)
    if len(home) != 2:
        home = re.split(r"\s+[–—-]\s+", str(target.get("name") or ""), maxsplit=1)
    if len(home) != 2:
        return None, "invalid-team-name"
    scored = []
    for row in fixtures:
        teams = row.get("teams") or {}
        api_home = (teams.get("home") or {}).get("name", "")
        api_away = (teams.get("away") or {}).get("name", "")
        direct = min(similarity(home[0], api_home), similarity(home[1], api_away))
        reverse = min(similarity(home[0], api_away), similarity(home[1], api_home))
        score = max(direct, reverse)
        if score >= 0.68:
            scored.append((score, row))
    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored:
        return None, "not-found"
    if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.06:
        return None, "ambiguous"
    return scored[0][1], "matched"


class ApiFootballClient:
    def __init__(self, api_key: str, session: requests.Session | None = None):
        self.api_key = api_key
        self.session = session or requests.Session()
        self.own_session = session is None
        self.requests_made = 0
        self.remaining: int | None = None

    def close(self) -> None:
        if self.own_session:
            self.session.close()

    def get(self, endpoint: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        if self.requests_made >= MAX_REQUESTS:
            raise RuntimeError(f"Daily safety budget reached ({MAX_REQUESTS} requests)")
        response = self.session.get(
            BASE_URL + endpoint,
            params=params,
            headers={**HEADERS, "x-apisports-key": self.api_key},
            timeout=TIMEOUT,
        )
        self.requests_made += 1
        remaining = response.headers.get("x-ratelimit-requests-remaining")
        if remaining is not None:
            try:
                self.remaining = int(remaining)
            except ValueError:
                pass
        if response.status_code in (401, 403):
            raise RuntimeError("API-Football rejected the key (HTTP %s)." % response.status_code)
        if response.status_code == 429:
            raise RuntimeError("API-Football daily/minute quota reached (HTTP 429).")
        response.raise_for_status()
        payload = response.json()
        errors = payload.get("errors") if isinstance(payload, dict) else None
        if errors:
            raise RuntimeError("API-Football API error: " + json.dumps(errors, ensure_ascii=False)[:500])
        rows = payload.get("response") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise RuntimeError(f"Invalid API-Football response for {endpoint}")
        return rows


def active_draw(archive: dict[str, Any]) -> dict[str, Any]:
    draws = archive.get("draws") or []
    candidates = [d for d in draws if isinstance(d.get("matches"), list) and len(d["matches"]) == 15]
    if not candidates:
        raise RuntimeError("TotoBrief archive has no valid 15-match draw")
    active = [d for d in candidates if str(d.get("status", "")).casefold() in {"active", "current", "open"}]
    return max(active or candidates, key=lambda d: parse_datetime(d.get("date")) or datetime.min.replace(tzinfo=timezone.utc))


def fixture_date(value: Any) -> str | None:
    dt = parse_datetime(value)
    return dt.date().isoformat() if dt else None


def compact_fixture(row: dict[str, Any]) -> dict[str, Any]:
    fixture = row.get("fixture") or {}
    teams = row.get("teams") or {}
    league = row.get("league") or {}
    goals = row.get("goals") or {}
    return {
        "fixtureId": fixture.get("id"),
        "date": fixture.get("date"),
        "status": (fixture.get("status") or {}).get("short"),
        "home": (teams.get("home") or {}).get("name"),
        "away": (teams.get("away") or {}).get("name"),
        "homeGoals": goals.get("home"),
        "awayGoals": goals.get("away"),
        "leagueId": league.get("id"),
        "league": league.get("name"),
        "season": league.get("season"),
    }


def collect(api_key: str, archive: dict[str, Any], session: requests.Session | None = None) -> dict[str, Any]:
    if not api_key.strip():
        raise RuntimeError("API_FOOTBALL_KEY is not configured")
    draw = active_draw(archive)
    now = utc_now()
    captured = iso(now)
    client = ApiFootballClient(api_key, session)
    try:
        matches = draw["matches"]
        dates = sorted({d for m in matches if (d := fixture_date(m.get("startAt")))})
        fixtures_by_date: dict[str, list[dict[str, Any]]] = {}
        date_errors: dict[str, str] = {}
        for date in dates:
            try:
                fixtures_by_date[date] = client.get("/fixtures", {"date": date, "timezone": "UTC"})
            except Exception as exc:
                date_errors[date] = str(exc)[:300]

        results = []
        standings_cache: dict[tuple[int, int], Any] = {}
        for index, target in enumerate(matches, start=1):
            date = fixture_date(target.get("startAt"))
            row, status = match_fixture(target, fixtures_by_date.get(date or "", []))
            item: dict[str, Any] = {
                "position": index,
                "name": target.get("name", ""),
                "kickoff": target.get("startAt"),
                "capturedAt": captured,
                "matchStatus": status,
                "provider": "API-Football",
            }
            if row is None:
                item["missingReason"] = date_errors.get(date or "", status)
                results.append(item)
                continue

            compact = compact_fixture(row)
            fixture_id = compact.get("fixtureId")
            home_team = (row.get("teams") or {}).get("home") or {}
            away_team = (row.get("teams") or {}).get("away") or {}
            league = row.get("league") or {}
            item.update({"matchStatus": "matched", "fixture": compact, "teamMatchStatus": "both-teams-matched"})

            # Recent form: only completed fixtures whose final whistle predates this snapshot.
            form = {}
            for side, team in (("home", home_team), ("away", away_team)):
                team_id = team.get("id")
                if not team_id:
                    form[side] = {"status": "missing-team-id", "matches": []}
                    continue
                try:
                    history = client.get("/fixtures", {"team": team_id, "last": 5, "timezone": "UTC"})
                    finished = []
                    for old in history:
                        old_compact = compact_fixture(old)
                        ended = parse_datetime((old.get("fixture") or {}).get("date"))
                        short = ((old.get("fixture") or {}).get("status") or {}).get("short")
                        if ended and ended < now and short in {"FT", "AET", "PEN"}:
                            finished.append(old_compact)
                    form[side] = {"status": "ok", "matches": finished[:5], "retrievedAt": captured}
                except Exception as exc:
                    form[side] = {"status": "unavailable", "error": str(exc)[:200]}
            item["recentForm"] = form

            # H2H is context only; dates are preserved for age-aware interpretation.
            try:
                h2h = client.get("/fixtures/headtohead", {
                    "h2h": f'{home_team.get("id")}-{away_team.get("id")}',
                    "last": 10,
                    "timezone": "UTC",
                })
                item["headToHead"] = {
                    "status": "ok",
                    "matches": [compact_fixture(x) for x in h2h
                                if parse_datetime((x.get("fixture") or {}).get("date")) < now
                                and ((x.get("fixture") or {}).get("status") or {}).get("short") in {"FT", "AET", "PEN"}],
                    "retrievedAt": captured,
                }
            except Exception as exc:
                item["headToHead"] = {"status": "unavailable", "error": str(exc)[:200]}

            if fixture_id:
                try:
                    injuries = client.get("/injuries", {"fixture": fixture_id})
                    item["absences"] = {"status": "ok", "items": injuries, "retrievedAt": captured}
                except Exception as exc:
                    item["absences"] = {"status": "unavailable", "error": str(exc)[:200]}

                kickoff = parse_datetime(compact.get("date"))
                if kickoff and timedelta(0) < kickoff - now <= timedelta(minutes=45):
                    try:
                        lineups = client.get("/fixtures/lineups", {"fixture": fixture_id})
                        item["lineups"] = {"status": "ok", "items": lineups, "retrievedAt": captured}
                    except Exception as exc:
                        item["lineups"] = {"status": "unavailable", "error": str(exc)[:200]}

            league_id, season = league.get("id"), league.get("season")
            if league_id and season:
                key = (int(league_id), int(season))
                if key not in standings_cache:
                    try:
                        standings_cache[key] = {
                            "status": "ok",
                            "items": client.get("/standings", {"league": key[0], "season": key[1]}),
                            "retrievedAt": captured,
                        }
                    except Exception as exc:
                        standings_cache[key] = {"status": "unavailable", "error": str(exc)[:200]}
                item["standings"] = standings_cache[key]
            results.append(item)

        return {
            "schemaVersion": 1,
            "source": "API-Football",
            "provider": "API-Sports API-Football v3",
            "draw": {"id": draw.get("id"), "number": draw.get("number"), "date": draw.get("date")},
            "capturedAt": captured,
            "requestCount": client.requests_made,
            "requestBudget": MAX_REQUESTS,
            "providerRemainingRequests": client.remaining,
            "matchCount": len(results),
            "matchedCount": sum(1 for x in results if x["matchStatus"] == "matched"),
            "matches": results,
            "policy": {
                "predictiveUse": "disabled-until-coverage-and-timestamp-audit",
                "completedFormOnly": True,
                "postKickoffDataExcludedFromForm": True,
                "xg": "not collected by this initial integration",
                "pool": "not used",
                "odds": "Pinnacle/TotoBrief remain separate sources",
            },
        }
    finally:
        client.close()


def main() -> None:
    key = os.environ.get("API_FOOTBALL_KEY", "")
    if not key:
        print("API_FOOTBALL_KEY is not configured; collector skipped without changing data.")
        return
    archive = json.loads(INPUT.read_text(encoding="utf-8"))
    snapshot = collect(key, archive)
    temporary = OUTPUT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    json.loads(temporary.read_text(encoding="utf-8"))
    temporary.replace(OUTPUT)
    print(
        f'API-Football snapshot saved: {snapshot["matchedCount"]}/{snapshot["matchCount"]} matches; '
        f'{snapshot["requestCount"]}/{snapshot["requestBudget"]} requests used.'
    )


if __name__ == "__main__":
    main()
