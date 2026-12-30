#!/usr/bin/env python3
"""Fetch and validate the complete public TotoBrief Fonbet archive.

The output is replaced only after every listed draw has been fetched and validated.
"""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

BASE = "https://totobrief.com/api/v1"
SOURCE = "fonbet-main"
OUTPUT = Path("totobrief-data.json")
TIMEOUT = 30
MAX_PAGES = 5000
HEADERS = {"Accept": "application/json", "User-Agent": "TotoLab-Archive-Sync/1.0"}
QUOTE_KEYS = {
    "bookmaker": ("bk_win_1", "bk_draw", "bk_win_2"),
    "pool": ("pool_win_1", "pool_draw", "pool_win_2"),
    "odds": ("norm_win_1", "norm_draw", "norm_win_2"),
}


def get_json(session: requests.Session, url: str) -> Any:
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            response = session.get(url, timeout=TIMEOUT, headers=HEADERS)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Request failed after retries: {url}: {last_error}")


def rows_from(payload: Any) -> list[dict]:
    if isinstance(payload, list):
        return payload
    for key in ("data", "drawings"):
        value = payload.get(key) if isinstance(payload, dict) else None
        if isinstance(value, list):
            return value
        if isinstance(value, dict) and isinstance(value.get("data"), list):
            return value["data"]
    return []


def as_percentages(quotes: dict, keys: tuple[str, str, str], context: str) -> list[float]:
    raw = [quotes.get(key) for key in keys]
    # Older TotoBrief drawings can have no published quote set. Represent
    # that absence as [], never as fabricated 0% probabilities.
    if all(value is None for value in raw):
        return []
    if any(value is None for value in raw):
        raise ValueError(f"{context}: incomplete quote set for {keys[0].split('_')[0]}")
    values = []
    for key, value in zip(keys, raw):
        number = float(value)
        if not 0 <= number <= 100:
            raise ValueError(f"{context}: quote {key} outside 0..100: {number}")
        values.append(round(number, 2))
    total = sum(values)
    if total == 0:
        return []
    # Historical Pool totals can vary slightly (e.g. 98%). Preserve source.
    if not 90 <= total <= 110:
        raise ValueError(f"{context}: implausible {keys[0].split('_')[0]} quote sum {total:.2f}")
    return values


def as_decimal_odds(quotes: dict, keys: tuple[str, str, str], context: str) -> list[float]:
    """Preserve Pinnacle decimal odds from TotoBrief norm_* separately; these are not probabilities."""
    raw = [quotes.get(key) for key in keys]
    if all(value is None for value in raw):
        return []
    if any(value is None for value in raw):
        return []
    # Historical archive entries can contain malformed decimal odds
    # (zero, text, NaN, infinity, or values outside a plausible range).
    # Odds are auxiliary metadata: mark the set unavailable and keep valid
    # Pool/Bookmaker probabilities and the rest of the archive intact.
    try:
        values = [float(value) for value in raw]
    except (TypeError, ValueError, OverflowError):
        return []
    import math
    if any(not math.isfinite(value) or not (1.0 < value < 1000.0) for value in values):
        return []
    return [round(value, 3) for value in values]


def normalize_draw(row: dict, detail: dict) -> dict:
    events = detail.get("events")
    if not isinstance(events, list) or len(events) != 15:
        raise ValueError(
            f"Draw {detail.get('number', row.get('number', '?'))}: "
            f"expected 15 events, got {len(events) if isinstance(events, list) else 'no events'}"
        )
    events = sorted(events, key=lambda event: int(event.get("order") or 0))
    matches = []
    for index, event in enumerate(events, 1):
        context = f"draw {detail.get('number', row.get('number', '?'))}, match {index}"
        name = str(event.get("name") or event.get("name_en") or "").strip()
        if not name:
            raise ValueError(f"{context}: missing match name")
        quotes = event.get("quotes") or {}
        bookmaker = as_percentages(quotes, QUOTE_KEYS["bookmaker"], context)
        pool = as_percentages(quotes, QUOTE_KEYS["pool"], context)
        odds = as_decimal_odds(quotes, QUOTE_KEYS["odds"], context)
        raw_result = event.get("result")
        result = str(raw_result).strip().upper() if raw_result is not None else None
        if result not in ("1", "X", "2"):
            result = None
        matches.append({
            "order": index,
            "name": name.replace("–", "—").replace(" - ", " — "),
            "championship": event.get("championship") or "",
            "home": event.get("home") or "",
            "away": event.get("away") or "",
            "score": event.get("score"),
            # Preserve the exact source value for audit; result is the strict
            # normalized 1/X/2 value used by analytics, or None when unknown.
            "rawResult": raw_result,
            "eventStatus": event.get("status") or event.get("state") or "",
            "result": result,
            "bookmaker": bookmaker,
            "pool": pool,
            "odds": odds,
            "eventId": event.get("id"),
            "startAt": event.get("start_at") or "",\n            "rawEvent": event,
        })
    draw_id = detail.get("id") or row.get("id")
    if draw_id is None:
        raise ValueError("A drawing has no stable ID")
    return {
        "id": str(draw_id),
        "number": str(detail.get("number") or row.get("number") or ""),
        "date": detail.get("ended_at") or row.get("ended_at") or row.get("date") or "",
        "source": "TotoBrief fonbet-main",
        "status": detail.get("status") or row.get("status") or "",
        "jackpot": detail.get("jackpot") or row.get("jackpot"),
        "poolSum": detail.get("pool_sum") or row.get("pool_sum"),
        "matches": matches,
    }


def fetch_archive(session: requests.Session) -> list[dict]:
    supported = get_json(session, f"{BASE}/community/supported-drawings")
    if not isinstance(supported, list) or SOURCE not in supported:
        raise RuntimeError(f"TotoBrief source {SOURCE!r} is unavailable: {supported!r}")

    archive: dict[str, dict] = {}
    expected_total = None
    last_page = None
    for page in range(1, MAX_PAGES + 1):
        listing = get_json(session, f"{BASE}/community/{SOURCE}/drawings?page={page}")
        rows = rows_from(listing)
        meta = listing.get("meta") or listing.get("pagination") or listing if isinstance(listing, dict) else {}
        if isinstance(meta, dict):
            total = meta.get("total")
            pages = meta.get("last_page")
            if total is not None:
                expected_total = int(total)
            if pages is not None:
                last_page = int(pages)
        if not rows:
            if last_page and page <= last_page:
                raise RuntimeError(f"Empty page {page} before advertised last page {last_page}")
            break
        pending = []
        for row in rows:
            drawing_id = row.get("id")
            if drawing_id is None:
                raise ValueError(f"Listing page {page} contains a drawing without ID")
            key = str(drawing_id)
            if key not in archive:
                pending.append((key, row))

        def fetch_one(item: tuple[str, dict]) -> tuple[str, dict]:
            key, row = item
            with requests.Session() as detail_session:
                detail_payload = get_json(detail_session, f"{BASE}/community/drawing-info/{key}")
            detail = detail_payload.get("data", detail_payload) if isinstance(detail_payload, dict) else {}
            return key, normalize_draw(row, detail)

        # Bounded concurrency speeds up the archive without flooding TotoBrief.
        with ThreadPoolExecutor(max_workers=4) as executor:
            for key, draw in executor.map(fetch_one, pending):
                archive[key] = draw
        if last_page and page >= last_page:
            break
        if not last_page and len(rows) < 50:
            break
    else:
        raise RuntimeError(f"Reached safety limit of {MAX_PAGES} pages")

    if not archive:
        raise RuntimeError("TotoBrief returned an empty archive")
    if expected_total is not None and len(archive) < expected_total:
        raise RuntimeError(f"Incomplete archive: fetched {len(archive)} of {expected_total} drawings")
    draws = list(archive.values())
    draws.sort(key=lambda draw: (draw.get("date") or "", int(draw.get("number") or 0)), reverse=True)
    return draws


def main() -> None:
    with requests.Session() as session:
        draws = fetch_archive(session)
    numbers = [draw["number"] for draw in draws if draw["number"]]
    ids = [draw["id"] for draw in draws]
    if len(ids) != len(set(ids)):
        duplicates = sorted({value for value in ids if ids.count(value) > 1})
        raise RuntimeError(f"Duplicate drawing IDs detected: {duplicates[:20]}")
    # TotoBrief reuses draw numbers across historical seasons/series.
    # Stable drawing IDs, not human-readable numbers, are the unique key.
    payload = {
        "source": "TotoBrief",
        "sourceId": SOURCE,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "drawCount": len(draws),
        "matchCount": len(draws) * 15,
        "draws": draws,
    }
    temporary = OUTPUT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    json.loads(temporary.read_text(encoding="utf-8"))
    temporary.replace(OUTPUT)
    print(f"Validated and saved {len(draws)} TotoBrief draws / {len(draws) * 15} matches to {OUTPUT}")


if __name__ == "__main__":
    main()
