#!/usr/bin/env python3
"""Read-only live coverage pilot for Footy Ferret's free football API.

The collector audits the active TotoBrief draw only. It never writes to the
forecast model and never treats provider data as predictive until coverage,
identity and timestamp checks are independently accepted.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

BASE = "https://footyferret.com/api/v1"
INPUT = Path("totobrief-data.json")
OUTPUT = Path("footyferret-audit.json")
TIMEOUT = 25
MAX_CALLS = 70
ALIASES = {
    "эль гуна": "El Gouna",
    "газль эль махалла": "Ghazl El Mahalla",
    "эль кана": "El Kanah",
    "петроджет": "Petrojet",
    "тамуорт": "Tamworth",
    "киддерминстер": "Kidderminster Harriers",
    "олтринхэм": "Altrincham",
    "барроу": "Barrow",
    "бедфорд таун": "Bedford Town",
    "кингз линн таун": "King's Lynn Town",
    "скарборо атлетик": "Scarborough Athletic",
    "воркшоп таун": "Worksop Town",
    "оксфорд сити": "Oxford City",
    "херефорд": "Hereford",
    "спеннимур таун": "Spennymoor Town",
    "хебберн таун": "Hebburn Town",
    "биллерикей таун": "Billericay Town",
    "челмсфорд сити": "Chelmsford City",
    "дагенем энд редбридж": "Dagenham Redbridge",
    "мейдстон юнайтед": "Maidstone United",
    "брейнтри таун": "Braintree Town",
    "фолкстоун инвикта": "Folkestone Invicta",
    "хэмптон энд ричмонд боро": "Hampton Richmond Borough",
    "хемел хемпстед таун": "Hemel Hempstead Town",
    "брентвуд таун": "Brentwood Town",
    "эвели": "Aveley",
    "маккаби ирони ашдод": "Maccabi Ironi Ashdod",
    "хапоэль азор": "Hapoel Azor",
    "хартс": "Hearts Gambia",
    "гамбиан датч лайонс": "Gambian Dutch Lions",
}

def norm(value: Any) -> str:
    return re.sub(r"[^a-z0-9а-яё]+", " ", str(value or "").casefold()).strip()

def split_teams(match: dict[str, Any]) -> tuple[str, str]:
    name = str(match.get("name") or "")
    parts = re.split(r"\s+[—–-]\s+", name, maxsplit=1)
    if len(parts) != 2:
        return "", ""
    return parts[0].strip(), parts[1].strip()

def english_name(value: str) -> str:
    return ALIASES.get(norm(value), value)

def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return None
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None

def active_draw(archive: dict[str, Any]) -> dict[str, Any] | None:
    draws = archive.get("draws") or []
    active = [d for d in draws if str(d.get("status", "")).lower() == "active" and len(d.get("matches") or []) == 15]
    if active:
        return max(active, key=lambda d: str(d.get("date") or ""))
    candidates = [d for d in draws if len(d.get("matches") or []) == 15]
    return max(candidates, key=lambda d: str(d.get("date") or "")) if candidates else None

class Client:
    def __init__(self, session: requests.Session | None = None):
        self.session = session or requests.Session()
        self.own_session = session is None
        self.calls = 0
        self.last_request_at = 0.0

    def close(self):
        if self.own_session:
            self.session.close()

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.calls >= MAX_CALLS:
            raise RuntimeError("Footy Ferret pilot request ceiling reached")
        # The provider limits a public IP to 15 requests per 10 seconds.
        wait = 0.8 - (time.monotonic() - self.last_request_at)
        if wait > 0:
            time.sleep(wait)
        response = None
        for attempt in range(3):
            response = self.session.get(BASE + path, params=params, timeout=TIMEOUT,
                                        headers={"Accept": "application/json", "User-Agent": "TotoLab-Free-Data-Audit/1.0"})
            self.calls += 1
            self.last_request_at = time.monotonic()
            if response.status_code != 429 or attempt == 2:
                break
            retry_after = response.headers.get("Retry-After", "10")
            try:
                delay = min(15.0, max(1.0, float(retry_after)))
            except (TypeError, ValueError):
                delay = 10.0
            time.sleep(delay)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("error"):
            raise RuntimeError(str((payload or {}).get("error") or "Invalid JSON envelope")[:250])
        return payload

def collect(archive: dict[str, Any], session: requests.Session | None = None) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    captured = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    draw = active_draw(archive)
    if not draw:
        raise RuntimeError("No 15-match TotoBrief draw found")
    client = Client(session)
    try:
        catalog_payload = client.get("/competitions.json")
        catalog = (catalog_payload.get("data") or {}).get("competitions") or []
        items = []
        for match in draw.get("matches") or []:
            home_raw, away_raw = split_teams(match)
            home, away = english_name(home_raw), english_name(away_raw)
            kickoff = parse_time(match.get("startAt"))
            row: dict[str, Any] = {
                "order": match.get("order"), "sourceName": match.get("name"),
                "championship": match.get("championship"), "kickoff": match.get("startAt"),
                "query": f"{home} {away}".strip(), "expectedHome": home, "expectedAway": away,
                "status": "unmatched", "teamPages": {}, "meetings": [], "upcomingFixture": None,
                "availability": {"table": "unknown", "recentForm": "unknown", "h2h": "unknown",
                                 "lineups": "not-checked", "absences": "not-provided-as-a-verified-list"},
            }
            if not home or not away:
                row["reason"] = "Could not split source team names"
                items.append(row)
                continue
            try:
                search = client.get("/search.json", {"q": f"{home} {away}"})
                data = search.get("data") or {}
                results = [r for r in data.get("results") or [] if r.get("kind") == "team"]
                row["searchMatch"] = data.get("match")
                row["searchNote"] = data.get("note")
                pair_search_ok = data.get("match") == "two_teams" and len(results) == 2 and not any(r.get("found_by") for r in results)
                if pair_search_ok:
                    a, b = results[0], results[1]
                    pair_matches = data.get("matches") or []
                else:
                    # Fallback: resolve each side independently. Accept only one exact,
                    # non-fuzzy team record per query; never choose among same-name clubs.
                    resolved = []
                    for team_name in (home, away):
                        single = client.get("/search.json", {"q": team_name, "kind": "team"})
                        sd = single.get("data") or {}
                        candidates = [r for r in sd.get("results") or [] if r.get("kind") == "team"]
                        if sd.get("match") != "all_words" or len(candidates) != 1 or candidates[0].get("found_by"):
                            resolved = []
                            break
                        resolved.append(candidates[0])
                    if len(resolved) != 2:
                        row["reason"] = "Pair and individual searches did not resolve both teams uniquely"
                        row["searchResults"] = results[:4]
                        items.append(row)
                        continue
                    a, b = resolved
                    compare = client.get("/compare.json", {"a": a["slug"], "b": b["slug"]})
                    pair_matches = (compare.get("data") or {}).get("meetings") or []
                    row["searchMatch"] = "individual-team-search"
                row["teams"] = [{"name": a.get("name"), "slug": a.get("slug")},
                                {"name": b.get("name"), "slug": b.get("slug")}]
                if not a.get("slug") or not b.get("slug"):
                    row["reason"] = "One team has no API slug"
                    items.append(row)
                    continue
                finished = []
                upcoming = None
                for candidate in pair_matches:
                    dt = parse_time(candidate.get("kickoff_utc"))
                    state = candidate.get("state")
                    if state == "finished" and dt and dt < now:
                        finished.append(candidate)
                    if state == "scheduled" and dt and kickoff and abs((dt-kickoff).total_seconds()) <= 4*3600:
                        ch = norm(candidate.get("home", {}).get("name"))
                        ca = norm(candidate.get("away", {}).get("name"))
                        if {ch, ca} == {norm(a.get("name")), norm(b.get("name"))}:
                            upcoming = candidate
                row["meetings"] = finished[:10]
                row["availability"]["h2h"] = "available" if finished else "no-meetings-returned"
                row["status"] = "teams-matched"
                for side, team in (("a", a), ("b", b)):
                    try:
                        team_payload = client.get(f"/teams/{quote(team['slug'], safe='-')}.json")
                        td = team_payload.get("data") or {}
                        # Keep only completed results before the upcoming kickoff (or capture time).
                        cutoff = kickoff or now
                        results_before = []
                        for result in td.get("results") or []:
                            dt = parse_time(result.get("kickoff_utc"))
                            if result.get("state") == "finished" and dt and dt < cutoff:
                                results_before.append(result)
                        form = [x for x in (td.get("form") or []) if (parse_time(x.get("kickoff_utc")) or now) < cutoff]
                        row["teamPages"][side] = {
                            "team": td.get("team"), "competition": td.get("competition"),
                            "standing": td.get("standing"), "table": td.get("table"),
                            "tableSeason": td.get("table_season"), "tableSinceUtc": td.get("since_utc"),
                            "form": form[:5], "results": results_before[:5],
                            "upcoming": td.get("upcoming") or [],
                            "teamNewsReads": td.get("reads") or [],
                            "sourceUpdatedUtc": team_payload.get("updated_utc"),
                            "sourceUrl": team_payload.get("url"),
                        }
                    except Exception as exc:
                        row["teamPages"][side] = {"status": "unavailable", "error": str(exc)[:220]}
                has_table = any((v.get("standing") or v.get("table")) for v in row["teamPages"].values() if isinstance(v, dict))
                has_form = any(v.get("results") or v.get("form") for v in row["teamPages"].values() if isinstance(v, dict))
                row["availability"]["table"] = "available" if has_table else "not-returned"
                row["availability"]["recentForm"] = "available" if has_form else "not-returned"
                # Independently cross-check the fixture on both team pages.
                home_page = row["teamPages"].get("a") or {}
                away_page = row["teamPages"].get("b") or {}
                home_team_slug = (home_page.get("team") or {}).get("slug")
                away_team_slug = (away_page.get("team") or {}).get("slug")
                home_upcoming = home_page.get("upcoming") or []
                away_upcoming = away_page.get("upcoming") or []
                verified = None
                if kickoff and home_team_slug and away_team_slug:
                    for candidate in home_upcoming:
                        dt = parse_time(candidate.get("kickoff_utc"))
                        if not dt or abs((dt-kickoff).total_seconds()) > 4*3600:
                            continue
                        if (candidate.get("home") or {}).get("slug") != home_team_slug:
                            continue
                        if (candidate.get("away") or {}).get("slug") != away_team_slug:
                            continue
                        slug = candidate.get("slug")
                        if any(x.get("slug") == slug for x in away_upcoming):
                            verified = candidate
                            break
                if verified:
                    upcoming = verified
                    row["upcomingFixture"] = verified
                else:
                    upcoming = None
                    row["upcomingFixture"] = None
                    row["fixtureStatus"] = "pair-found-but-exact-upcoming-fixture-not-verified"
                row["availability"]["lineups"] = "available-for-fixture" if upcoming and upcoming.get("lineups", 0) > 0 else "not-confirmed"
            except Exception as exc:
                row["reason"] = str(exc)[:250]
            items.append(row)
            # Respect the provider's published 15 requests / 10 seconds limit.
            time.sleep(0.7)
        return {
            "provider": "Footy Ferret",
            "source": "https://footyferret.com/api/v1",
            "capturedAt": captured,
            "draw": {"id": draw.get("id"), "number": draw.get("number"), "date": draw.get("date")},
            "competitionCount": len(catalog),
            "competitionNames": [{"name": c.get("name"), "country": c.get("country"), "season": c.get("season"),
                                  "slug": c.get("slug"), "holds": c.get("holds"), "xgTable": c.get("xg_table")}
                                 for c in catalog],
            "matchCount": len(items),
            "teamsMatchedCount": sum(x.get("status") == "teams-matched" for x in items),
            "exactUpcomingFixtureCount": sum(bool(x.get("upcomingFixture")) for x in items),
            "requestCount": client.calls,
            "policy": {
                "predictiveUse": "disabled-until-coverage-and-timestamp-audit",
                "completedFormOnly": True,
                "postKickoffDataExcludedFromForm": True,
                "h2hOnlyFinishedBeforeCapture": True,
                "lineupsRequireProviderTimestampAndPreKickoffConfirmation": True,
                "personalNonCommercialUseOnly": True,
                "providerAttributionRequired": True,
            },
            "matches": items,
        }
    finally:
        client.close()

def main() -> int:
    if not INPUT.exists():
        print(f"Missing {INPUT}", file=sys.stderr)
        return 2
    archive = json.loads(INPUT.read_text(encoding="utf-8"))
    snapshot = collect(archive)
    OUTPUT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Footy Ferret audit saved: {snapshot['teamsMatchedCount']}/{snapshot['matchCount']} team pairs; "
          f"{snapshot['exactUpcomingFixtureCount']} exact upcoming fixtures; {snapshot['requestCount']} API calls.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
