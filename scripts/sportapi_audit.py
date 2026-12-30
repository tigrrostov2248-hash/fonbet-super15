#!/usr/bin/env python3
"""Read-only SportAPI coverage audit for the active TotoBrief 15-match draw."""
from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

import requests

BASE = "https://sportapi.ai/api"
KEY = os.environ.get("SPORTAPI_API_KEY", "").strip()
INPUT = Path("totobrief-data.json")
OUTPUT = Path("sportapi-data.json")

# Russian names that cannot be reliably recovered by mechanical transliteration.
# Keys are normalized Russian team names; values are accepted SportAPI spellings.
TEAM_ALIASES = {
    "ливерпуль": ("liverpool",),
    "эшторил": ("estoril",),
    "алверка": ("alverca",),
    "абердин": ("aberdeen",),
    "мотеруэлл": ("motherwell",),
    "килмарнок": ("kilmarnock",),
    "фалкирк": ("falkirk",),
    "каррик рейнджерс": ("carrick rangers",),
    "гленторан": ("glentoran",),
    "бенфика 2": ("benfica b", "benfica ii", "benfica 2"),
    "спортинг 2 лиссабон": ("sporting b", "sporting cp b", "sporting lisbon b", "sporting 2"),
    "лузитания лороза": ("lusitania lourosa",),
    "лейрия": ("leiria", "ud leiria"),
    "картахинес": ("cartagines",),
    "депортиво саприсса": ("deportivo saprissa", "saprissa"),
    "аль кува аль джавия": ("al quwa al jawiya", "al-quwa al-jawiya"),
    "аль джолан": ("al jolan", "al jolaan"),
    "навруз": ("navruz", "navbahor"),
    "эрбиль": ("erbil",),
    "видад касабланка": ("wydad casablanca", "wydad"),
    "фар рабат": ("far rabat", "far raba"),
    "дифаа эль джадида": ("difaa el jadida", "difaâ el jadida"),
    "магреб фес": ("maghreb fes", "maghreb de fes"),
    "юник глобал": ("unique global",),
    "гамбия армед форсес": ("gambia armed forces", "armed forces"),
    "сэмджер": ("samger",),
    "стив бико": ("steve biko",),
    "юниспорт бафанг": ("unisport bafang",),
    "коломб джа лобо": ("colombe dja", "colombe du dja"),
}

CYRILLIC = {
    "а":"a","б":"b","в":"v","г":"g","д":"d","е":"e","ё":"e","ж":"zh","з":"z",
    "и":"i","й":"y","к":"k","л":"l","м":"m","н":"n","о":"o","п":"p","р":"r",
    "с":"s","т":"t","у":"u","ф":"f","х":"kh","ц":"ts","ч":"ch","ш":"sh",
    "щ":"shch","ъ":"","ы":"y","ь":"","э":"e","ю":"yu","я":"ya",
}


def norm(value):
    value = unicodedata.normalize("NFKD", str(value or "")).lower()
    value = "".join(CYRILLIC.get(ch, ch) for ch in value)
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = value.replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def split_match_name(value):
    """Split TotoBrief's human-readable 'Home — Away' fixture label."""
    parts = re.split(r"\s+[—–-]\s+", str(value or "").strip(), maxsplit=1)
    if len(parts) != 2 or not all(part.strip() for part in parts):
        return None
    return parts[0].strip(), parts[1].strip()


def team_variants(value):
    raw = str(value or "").strip()
    normalized_raw = re.sub(r"\s+", " ", raw.lower()).strip()
    variants = {norm(raw)}
    variants.update(norm(alias) for alias in TEAM_ALIASES.get(normalized_raw, ()))
    # Also allow aliases keyed by normalized form when punctuation/case differs.
    for key, aliases in TEAM_ALIASES.items():
        if norm(key) == norm(raw):
            variants.update(norm(alias) for alias in aliases)
    return {item for item in variants if item}


def team_name(value):
    if isinstance(value, dict):
        for key in ("name", "team_name", "teamName", "short_name", "shortName"):
            if value.get(key):
                return str(value[key])
        return ""
    return str(value or "")


def fixture_teams(fixture):
    home = fixture.get("home_team", fixture.get("homeTeam", fixture.get("home")))
    away = fixture.get("away_team", fixture.get("awayTeam", fixture.get("away")))
    return team_name(home), team_name(away)


def names_match(left, right):
    left_variants = team_variants(left)
    right_variants = team_variants(right)
    for a in left_variants:
        for b in right_variants:
            if a == b:
                return True
            if min(len(a), len(b)) >= 5 and (a in b or b in a):
                return True
            if min(len(a), len(b)) >= 7 and SequenceMatcher(None, a, b).ratio() >= 0.90:
                return True
    return False


def pair_matches(row, fixture):
    parts = split_match_name(row.get("name"))
    if not parts:
        home = str(row.get("home") or "").strip()
        away = str(row.get("away") or "").strip()
        if not home or not away:
            return False
        parts = (home, away)
    fixture_home, fixture_away = fixture_teams(fixture)
    return bool(fixture_home and fixture_away and
                names_match(parts[0], fixture_home) and
                names_match(parts[1], fixture_away))


def get_json(session, url):
    response = session.get(
        url,
        headers={"X-Api-Key": KEY, "Accept": "application/json",
                 "User-Agent": "TotoLab-SportAPI-Audit/1.1"},
        timeout=30,
    )
    if response.status_code in (401, 403):
        raise RuntimeError(f"AUTH_FAILED_HTTP_{response.status_code}")
    if response.status_code == 429:
        raise RuntimeError("RATE_LIMIT_HTTP_429")
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise RuntimeError("INVALID_API_RESPONSE_ENVELOPE")
    return payload, response.headers


def active_draw(source):
    draws = source.get("draws") or []
    active = next((draw for draw in draws
                   if str(draw.get("status", "")).lower() in ("active", "open", "current")), None)
    if active is None:
        raise RuntimeError("No active TotoBrief draw found")
    matches = sorted(active.get("matches") or [], key=lambda row: int(row.get("order") or 0))
    if len(matches) != 15:
        raise RuntimeError(f"Expected 15 active coupon matches, got {len(matches)}")
    if len({int(row.get("order") or 0) for row in matches}) != 15:
        raise RuntimeError("Active draw contains duplicate or missing match positions")
    return active, matches


def main():
    if not KEY:
        raise RuntimeError("SPORTAPI_API_KEY secret is missing or empty")
    if not INPUT.exists():
        raise RuntimeError("totobrief-data.json not found")

    source = json.loads(INPUT.read_text(encoding="utf-8"))
    active, matches = active_draw(source)
    dates = sorted({str(row.get("startAt", ""))[:10] for row in matches if row.get("startAt")})
    if not dates:
        raise RuntimeError("Active draw has no usable match dates")

    report = {
        "provider": "SportAPI.ai",
        "matchingVersion": "dynamic-team-names-v2",
        "checkedAt": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "drawNumber": active.get("number"),
        "drawId": active.get("id"),
        "dates": dates,
        "apiKeyAccepted": False,
        "catalogue": {},
        "fixtureMatches": [],
        "summary": {},
        "rawResponses": {"leagues": None, "fixturesByDate": {}},
        "requestLog": [],
    }

    with requests.Session() as session:
        leagues, league_headers = get_json(session, BASE + "/leagues")
        report["rawResponses"]["leagues"] = leagues
        report["requestLog"].append({"endpoint": "/leagues", "status": "success", "capturedAt": report["checkedAt"]})
        report["apiKeyAccepted"] = True
        league_rows = []
        for country in leagues.get("data", []):
            for league in country.get("leagues", []):
                league_rows.append({
                    "country": country.get("country"), "name": league.get("name"),
                    "id": league.get("id"), "has_standings": league.get("has_standings"),
                    "has_fixtures": league.get("has_fixtures"),
                    "fixtures_count": league.get("fixtures_count"),
                    "teams_count": league.get("teams_count"),
                })
        report["catalogue"] = {
            "leagueCount": len(league_rows), "leagues": league_rows,
            "rateLimitRemaining": league_headers.get("X-RateLimit-Remaining"),
            "monthRemaining": league_headers.get("X-RateLimit-Month-Remaining"),
        }

        fixtures = []
        for day in dates:
            payload, headers = get_json(session, BASE + "/fixtures/date/" + day)
            report["rawResponses"]["fixturesByDate"][day] = payload
            report["requestLog"].append({"endpoint": "/fixtures/date/" + day, "status": "success", "capturedAt": report["checkedAt"]})
            day_fixtures = payload.get("data") or []
            fixtures.extend(day_fixtures)
            report.setdefault("dateChecks", []).append({
                "date": day, "fixtureCount": len(day_fixtures),
                "rateLimitRemaining": headers.get("X-RateLimit-Remaining"),
            })

        # Keep the returned provider fixture catalogue in the report so an
        # unmatched TotoBrief fixture can be distinguished from a bad alias.
        report["availableFixtures"] = []
        for fixture in fixtures:
            fixture_home, fixture_away = fixture_teams(fixture)
            report["availableFixtures"].append({
                "id": fixture.get("id"),
                "home": fixture_home,
                "away": fixture_away,
                "league": fixture.get("league_name"),
                "kickoffUtc": fixture.get("kickoff_utc"),
            })

        used_fixture_ids = set()
        for row in matches:
            candidates = [fixture for fixture in fixtures if pair_matches(row, fixture)]
            unused = [fixture for fixture in candidates
                      if str(fixture.get("id") or "") not in used_fixture_ids]
            selected = unused[0] if len(unused) == 1 else None
            if selected and selected.get("id") is not None:
                used_fixture_ids.add(str(selected["id"]))
            home, away = fixture_teams(selected or {})
            report["fixtureMatches"].append({
                "order": row.get("order"),
                "totoBriefName": row.get("name"),
                "competition": row.get("championship"),
                "matched": selected is not None,
                "candidateCount": len(candidates),
                "ambiguous": len(unused) > 1,
                "sportApiFixtureId": selected.get("id") if selected else None,
                "sportApiLeague": selected.get("league_name") if selected else None,
                "sportApiHome": home or None,
                "sportApiAway": away or None,
                "kickoffUtc": selected.get("kickoff_utc") if selected else None,
                "updatedAt": selected.get("updated_at") if selected else None,
            })

    competitions = {}
    for item in report["fixtureMatches"]:
        competition = item.get("competition") or "Unknown"
        bucket = competitions.setdefault(competition, {"total": 0, "matched": 0})
        bucket["total"] += 1
        bucket["matched"] += int(item["matched"])

    found = sum(item["matched"] for item in report["fixtureMatches"])
    report["summary"] = {
        "matchesTotal": 15,
        "matchesFound": found,
        "matchesMissing": 15 - found,
        "ambiguousMatches": sum(item["ambiguous"] for item in report["fixtureMatches"]),
        "competitions": competitions,
        "dateFixturesReturned": sum(item["fixtureCount"] for item in report.get("dateChecks", [])),
    }
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"SportAPI key accepted; active TotoBrief draw {report['drawNumber']}")
    print(f"Fixtures found: {found}/15; ambiguous: {report['summary']['ambiguousMatches']}")
    for item in report["fixtureMatches"]:
        state = "FOUND" if item["matched"] else ("AMBIGUOUS" if item["ambiguous"] else "NOT FOUND")
        print(f"{int(item['order']):02d} {state}: {item['totoBriefName']}")
    print("Full raw provider snapshot written to sportapi-data.json (no API key or secret value included).")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("SPORTAPI_AUDIT_FAILED:", str(exc)[:300], file=sys.stderr)
        sys.exit(1)
