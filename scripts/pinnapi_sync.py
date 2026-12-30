#!/usr/bin/env python3
"""Fetch a timestamped prematch PinnAPI snapshot without exposing its key."""
from __future__ import annotations

import json
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

BASE = "https://pinnapi.com/kit/v1/prematch/fixtures"
SPORT_IDS = tuple(range(1, 14))
OUTPUT = Path("pinnapi-data.json")
TIMEOUT = 25
HEADERS_BASE = {"Accept": "application/json", "User-Agent": "TotoLab-PinnAPI-Sync/1.0"}


def parse_odds(event: dict[str, Any]) -> list[float]:
    """Return full-time 1X2 decimal odds; reject 2-way and non-match markets."""
    period = (event.get("periods") or {}).get("num_0") or {}
    market = period.get("money_line") or {}
    raw = [market.get("home"), market.get("draw"), market.get("away")]
    if any(value is None for value in raw):
        return []
    try:
        values = [float(value) for value in raw]
    except (TypeError, ValueError, OverflowError):
        return []
    if any(not math.isfinite(value) or not 1.0 < value < 1000.0 for value in values):
        return []
    return [round(value, 3) for value in values]


def odds_to_probabilities(odds: list[float]) -> list[float]:
    if len(odds) != 3:
        return []
    implied = [1.0 / value for value in odds]
    total = sum(implied)
    if not math.isfinite(total) or total <= 0:
        return []
    return [round(value * 100.0 / total, 6) for value in implied]


class PinnAPIAuthError(RuntimeError):
    """Raised when the provider rejects the configured API key."""


def fetch_sport(session: requests.Session, api_key: str, sport_id: int) -> dict[str, Any]:
    url = BASE
    params = {"sport_id": sport_id, "when_stale": "hide"}
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            response = session.get(
                url, params=params,
                headers={**HEADERS_BASE, "x-portal-apikey": api_key},
                timeout=TIMEOUT,
            )
            if response.status_code in (401, 403):
                raise PinnAPIAuthError(
                    "PinnAPI authentication failed (HTTP %s). Check the repository secret PINNAPI_API_KEY."
                    % response.status_code
                )
            if response.status_code == 429:
                wait = min(int(response.headers.get("Retry-After", "30")), 60)
                time.sleep(wait)
                continue
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
                raise ValueError(f"sport {sport_id}: invalid response envelope")
            return payload
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"sport {sport_id}: request failed: {last_error}")


def is_standard_match_market(event: dict[str, Any]) -> bool:
    # PinnAPI exposes side markets (e.g. bookings) in the same money_line shape.
    # Keep only ordinary match-result fixtures, not cards/corners/player props.
    ancillary = ("booking", "corner", "card", "player", "shots", "fouls", "offsides",
                 "throw-in", "throw in", "total goals", "team total", "to qualify",
                 "outright", "special market", "first half", "second half", "1st half", "2nd half")
    fields = " ".join(str(event.get(key) or "") for key in
                      ("league_name", "home", "away", "name", "name_en")).casefold()
    return not any(term in fields for term in ancillary)


def normalize_event(event: dict[str, Any], sport_id: int, captured_at: str) -> dict[str, Any] | None:
    if event.get("event_type") not in (None, "prematch"):
        return None
    if not is_standard_match_market(event):
        return None
    if event.get("is_have_odds") is False:
        return None
    home = str(event.get("home") or "").strip()
    away = str(event.get("away") or "").strip()
    starts = str(event.get("starts") or event.get("start_ts") or "").strip()
    event_id = event.get("event_id")
    odds = parse_odds(event)
    if not home or not away or not starts or event_id is None or not odds:
        return None
    try:
        kickoff = datetime.fromisoformat(starts.replace("Z", "+00:00"))
        captured = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if kickoff.tzinfo is None or captured.tzinfo is None or kickoff <= captured:
        return None
    return {
        "eventId": str(event_id),
        "sportId": sport_id,
        "sportName": str(event.get("p_sport") or event.get("sport_name") or ""),
        "league": str(event.get("league_name") or ""),
        "home": home,
        "away": away,
        "starts": starts,
        "odds": odds,
        "probabilities": odds_to_probabilities(odds),
        "capturedAt": captured_at,
        "sourceLast": event.get("last"),\n        "rawEvent": event,
    }


def build_snapshot(api_key: str, session: requests.Session | None = None) -> dict[str, Any]:
    if not api_key.strip():
        raise RuntimeError("PINNAPI_API_KEY is empty")
    own_session = session is None
    session = session or requests.Session()
    captured_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    events: list[dict[str, Any]] = []
    sport_status: list[dict[str, Any]] = []
    try:
        for sport_id in SPORT_IDS:
            try:
                payload = fetch_sport(session, api_key, sport_id)
                stale = bool(payload.get("stale", False))
                rows = payload["events"] if not stale else []
                added = 0
                for event in rows:
                    normalized = normalize_event(event, sport_id, captured_at)
                    if normalized:
                        events.append(normalized)
                        added += 1
                sport_status.append({
                    "sportId": sport_id,
                    "ok": True,
                    "stale": stale,
                    "events": len(rows),
                    "threeWayPrematch": added,
                    "lastChange": payload.get("last_change"),
                })
            except PinnAPIAuthError:
                raise
            except Exception as exc:
                sport_status.append({"sportId": sport_id, "ok": False, "error": str(exc)[:300]})
        # A failed sport must not erase a previously valid published snapshot.
        successful = sum(1 for item in sport_status if item["ok"])
        if successful == 0:
            raise RuntimeError("PinnAPI returned no successful sport responses")
        unique: dict[str, dict[str, Any]] = {}
        for event in events:
            unique[f'{event["sportId"]}:{event["eventId"]}'] = event
        return {
            "source": "PinnAPI",
            "provider": "pinnapi.com (independent third-party service; not Pinnacle official API)",
            "capturedAt": captured_at,
            "stale": False,
            "successfulSports": successful,
            "requestedSports": len(SPORT_IDS),
            "eventCount": len(unique),
            "sportStatus": sport_status,
            "events": sorted(unique.values(), key=lambda item: (item["starts"], item["sportId"], item["home"])),
        }
    finally:
        if own_session:
            session.close()


def main() -> None:
    api_key = os.environ.get("PINNAPI_API_KEY", "")
    snapshot = build_snapshot(api_key)
    temporary = OUTPUT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    json.loads(temporary.read_text(encoding="utf-8"))
    temporary.replace(OUTPUT)
    print(
        f'PinnAPI snapshot saved: {snapshot["eventCount"]} three-way prematch events; '
        f'{snapshot["successfulSports"]}/{snapshot["requestedSports"]} sports responded.'
    )


if __name__ == "__main__":
    main()
