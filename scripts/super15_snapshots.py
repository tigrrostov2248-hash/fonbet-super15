#!/usr/bin/env python3
"""Append immutable, timestamped observations of live Super15 quotes.

Capture timestamps describe when TotoLab observed the page, not when the
bookmaker/Pool last changed the quote. Kickoff timezone is deliberately unset
until the source's displayed-time timezone is independently verified.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "super15-data.json"
OUTPUT = ROOT / "super15-snapshots.json"
LIVE_STATUSES = {"ongoing", "upcoming", "live", "scheduled", "pending", "future", "active", "in_progress", "in-progress"}


def valid_quotes(value):
    if not isinstance(value, list) or len(value) != 3:
        return False
    try:
        numbers = [float(item) for item in value]
    except (TypeError, ValueError):
        return False
    if any(not math.isfinite(item) or item < 0 or item > 100 for item in numbers):
        return False
    total = sum(numbers)
    return total > 0 and 90 <= total <= 110


def build_snapshot_records(archive, captured_at):
    captured = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    if captured.tzinfo is None or captured.utcoffset() is None:
        raise ValueError("captured_at must include an explicit timezone")
    records = []
    for draw in archive.get("draws", []):
        if str(draw.get("status", "")).lower() not in LIVE_STATUSES:
            continue
        for match in draw.get("matches", []):
            if match.get("result") is not None:
                continue
            bookmaker = match.get("bookmaker")
            pool = match.get("pool")
            if not valid_quotes(bookmaker) and not valid_quotes(pool):
                continue
            records.append({
                "capturedAt": captured.astimezone(timezone.utc).isoformat(timespec="seconds"),
                "captureSource": "TotoLab scheduled observation of super15.ru",
                "drawId": draw.get("id", draw.get("number")),
                "drawNumber": draw.get("number", draw.get("id")),
                "matchOrder": match.get("order"),
                "match": match.get("name"),
                "home": match.get("home"),
                "away": match.get("away"),
                "kickoffDate": draw.get("date"),
                "kickoffTimeRaw": match.get("time"),
                "kickoffTimezone": None,
                "bookmaker": bookmaker if valid_quotes(bookmaker) else None,
                "pool": pool if valid_quotes(pool) else None,
                "provenance": {
                    "captureTimestamp": "TotoLab observation time; not bookmaker update time",
                    "kickoffTimezoneVerified": False,
                    "eligibleForPredictiveBacktest": False
                }
            })
    return records


def append_snapshots(archive, existing, captured_at):
    records = list(existing.get("records", []))
    known = {
        (item.get("capturedAt"), str(item.get("drawId")), str(item.get("matchOrder")))
        for item in records
    }
    added = []
    for item in build_snapshot_records(archive, captured_at):
        key = (item["capturedAt"], str(item["drawId"]), str(item["matchOrder"]))
        if key not in known:
            records.append(item)
            added.append(item)
            known.add(key)
    records.sort(key=lambda item: (
        item.get("capturedAt", ""),
        int(item.get("drawNumber") or 0),
        int(item.get("matchOrder") or 0)
    ))
    return {
        "schemaVersion": 1,
        "source": "Super15",
        "updatedAt": datetime.fromisoformat(captured_at.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat(timespec="seconds"),
        "capturePolicy": "Append-only observations. Capture time is TotoLab observation time. Kickoff timezone is unverified; no snapshot is predictive-backtest eligible until timezone and pre-kickoff ordering are verified.",
        "recordCount": len(records),
        "records": records
    }, added


def main():
    if not ARCHIVE.exists():
        raise RuntimeError(f"Missing validated archive: {ARCHIVE}")
    archive = json.loads(ARCHIVE.read_text(encoding="utf-8"))
    if not isinstance(archive.get("draws"), list):
        raise RuntimeError("Super15 archive has no draws list")
    existing = {"records": []}
    if OUTPUT.exists():
        existing = json.loads(OUTPUT.read_text(encoding="utf-8"))
        if not isinstance(existing.get("records"), list):
            raise RuntimeError("Existing snapshot file is invalid; refusing overwrite")
    captured_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload, added = append_snapshots(archive, existing, captured_at)
    temp = OUTPUT.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    temp.replace(OUTPUT)
    print(f"Snapshot capture: added={len(added)}, total={payload['recordCount']}, capturedAt={captured_at}")
    if added:
        print(f"Draws captured: {sorted({item['drawNumber'] for item in added})}")


if __name__ == "__main__":
    main()
