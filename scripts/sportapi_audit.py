#!/usr/bin/env python3
"""Read-only SportAPI coverage audit for the active TotoBrief 15-match draw."""
from __future__ import annotations
import json, os, re, sys, time, unicodedata
from datetime import datetime
from pathlib import Path
import requests

BASE = "https://sportapi.ai/api"
KEY = os.environ.get("SPORTAPI_API_KEY", "").strip()
INPUT = Path("totobrief-data.json")
OUTPUT = Path("sportapi-data.json")
ALIASES = {
  1: (("el gouna", "el gouna fc"), ("ghazl el mahalla", "ghazl el mahallah")),
  2: (("el kanah", "el kana", "el-kanah"), ("petrojet",)),
  3: (("tamworth",), ("kidderminster harriers", "kidderminster")),
  4: (("altrincham",), ("barrow",)),
  5: (("bedford town",), ("kings lynn town", "king's lynn town")),
  6: (("scarborough athletic", "scarborough"), ("worksop town", "worksop")),
  7: (("oxford city",), ("hereford", "hereford fc")),
  8: (("spennymoor town", "spennymoor"), ("hebburn town",)),
  9: (("billericay town", "billericay"), ("chelmsford city",)),
  10: (("dagenham and redbridge", "dagenham redbridge", "dagenham"), ("maidstone united", "maidstone")),
  11: (("braintree town", "braintree"), ("folkestone invicta", "folkestone")),
  12: (("hampton and richmond borough", "hampton richmond", "hampton & richmond"), ("hemel hempstead town", "hemel hempstead")),
  13: (("brentwood town", "brentwood"), ("aveley",)),
  14: (("maccabi ironi ashdod", "ironi ashdod"), ("hapoel azor", "azor")),
  15: (("hearts", "hart fc", "hart academy"), ("gambian dutch lions", "dutch lions")),
}
LEAGUE_HINTS = {
  "Egypt Premier League": ("egypt", "premier"),
  "England National League": ("england", "national league"),
  "England National League North": ("england", "national league north"),
  "England National League South": ("england", "national league south"),
  "England Isthmian Premier": ("england", "isthmian"),
  "Israel Liga Alef": ("israel", "liga alef"),
  "Gambia First Division": ("gambia", "first division"),
}

def norm(s):
  s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
  s = s.replace("&", " and ")
  return re.sub(r"[^a-z0-9]+", " ", s).strip()

def pair_matches(row, fixture):
  i = int(row.get("order") or 0)
  aliases = ALIASES.get(i)
  if not aliases:
    return False
  h, a = norm(fixture.get("home_team")), norm(fixture.get("away_team"))
  return any(norm(x) == h or norm(x) in h for x in aliases[0]) and any(norm(x) == a or norm(x) in a for x in aliases[1])

def get_json(session, url):
  r = session.get(url, headers={"X-Api-Key": KEY, "Accept": "application/json",
       "User-Agent": "TotoLab-SportAPI-Audit/1.0"}, timeout=30)
  if r.status_code in (401,403):
    raise RuntimeError(f"AUTH_FAILED_HTTP_{r.status_code}")
  if r.status_code == 429:
    raise RuntimeError("RATE_LIMIT_HTTP_429")
  r.raise_for_status()
  payload = r.json()
  if not isinstance(payload, dict) or payload.get("success") is not True:
    raise RuntimeError("INVALID_API_RESPONSE_ENVELOPE")
  return payload, r.headers

def main():
  if not KEY:
    raise RuntimeError("SPORTAPI_API_KEY secret is missing or empty")
  if not INPUT.exists():
    raise RuntimeError("totobrief-data.json not found")
  source = json.loads(INPUT.read_text(encoding="utf-8"))
  draws = source.get("draws") or []
  active = next((d for d in draws if str(d.get("status","")).lower() in ("active","open","current")), None)
  if not active:
    raise RuntimeError("No active TotoBrief draw found")
  matches = sorted(active.get("matches") or [], key=lambda x:int(x.get("order") or 0))
  if len(matches) != 15:
    raise RuntimeError(f"Expected 15 active coupon matches, got {len(matches)}")
  dates = sorted({str(m.get("startAt",""))[:10] for m in matches if m.get("startAt")})
  if not dates:
    dates = [str(active.get("date",""))[:10]]
  report = {"provider":"SportAPI.ai","checkedAt":datetime.utcnow().isoformat(timespec="seconds")+"Z",
    "drawNumber":active.get("number"),"drawId":active.get("id"),"dates":dates,
    "apiKeyAccepted":False,"catalogue":{},"fixtureMatches":[],"summary":{},
    "rawResponses":{"leagues":None,"fixturesByDate":{}},"requestLog":[]}
  with requests.Session() as s:
    leagues, lh = get_json(s, BASE+"/leagues")
    report["rawResponses"]["leagues"] = leagues
    report["requestLog"].append({"endpoint":"/leagues","status":"success","capturedAt":report["checkedAt"]})
    report["apiKeyAccepted"] = True
    league_rows=[]
    for country in leagues.get("data",[]):
      for league in country.get("leagues",[]):
        league_rows.append({"country":country.get("country"),"name":league.get("name"),
          "id":league.get("id"),"has_standings":league.get("has_standings"),
          "has_fixtures":league.get("has_fixtures"),"fixtures_count":league.get("fixtures_count"),
          "teams_count":league.get("teams_count")})
    report["catalogue"]={"leagueCount":len(league_rows),"leagues":league_rows,
      "rateLimitRemaining":lh.get("X-RateLimit-Remaining"),
      "monthRemaining":lh.get("X-RateLimit-Month-Remaining")}
    fixtures=[]
    for day in dates:
      payload, headers = get_json(s, BASE+"/fixtures/date/"+day)
      report["rawResponses"]["fixturesByDate"][day] = payload
      report["requestLog"].append({"endpoint":"/fixtures/date/"+day,"status":"success","capturedAt":report["checkedAt"]})
      fixtures.extend(payload.get("data") or [])
      report.setdefault("dateChecks",[]).append({"date":day,"fixtureCount":len(payload.get("data") or []),
        "rateLimitRemaining":headers.get("X-RateLimit-Remaining")})
    # Exact alias matching only; never count a league-only or one-team match as a hit.
    for row in matches:
      candidates=[f for f in fixtures if pair_matches(row,f)]
      best=candidates[0] if candidates else None
      report["fixtureMatches"].append({"order":row.get("order"),"totoBriefName":row.get("name"),
        "competition":row.get("championship"),"matched":bool(best),
        "sportApiFixtureId":best.get("id") if best else None,
        "sportApiLeague":best.get("league_name") if best else None,
        "sportApiHome":best.get("home_team") if best else None,
        "sportApiAway":best.get("away_team") if best else None,
        "kickoffUtc":best.get("kickoff_utc") if best else None,
        "updatedAt":best.get("updated_at") if best else None})
    counts={}
    for f in report["fixtureMatches"]:
      counts[f["competition"]]=counts.get(f["competition"],{"total":0,"matched":0})
      counts[f["competition"]]["total"]+=1
      counts[f["competition"]]["matched"]+=int(f["matched"])
    report["summary"]={"matchesTotal":15,"matchesFound":sum(x["matched"] for x in report["fixtureMatches"]),
      "competitions":counts,"dateFixturesReturned":len(fixtures)}
  OUTPUT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\\n",encoding="utf-8")
  print("SportAPI key accepted; active TotoBrief draw", report["drawNumber"])
  print("Fixtures found: %d/15" % report["summary"]["matchesFound"])
  for x in report["fixtureMatches"]:
    print("%02d %s: %s" % (x["order"], "FOUND" if x["matched"] else "NOT FOUND", x["totoBriefName"]))
  print("Full raw provider snapshot written to sportapi-data.json (no API key or secret value included).")

if __name__=="__main__":
  try: main()
  except Exception as exc:
    print("SPORTAPI_AUDIT_FAILED:", str(exc)[:300], file=sys.stderr)
    sys.exit(1)
