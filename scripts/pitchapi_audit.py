#!/usr/bin/env python3
"""Read-only PitchAPI live audit for the active TotoBrief draw."""
from __future__ import annotations
import json, os, re, sys, unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = "https://api.pitchapi.dev/v1"
KEY = os.environ.get("PITCHAPI_API_KEY", "").strip()
ALIASES = {
    "oltrinkhem": "altrincham", "oltrinhem": "altrincham",
    "kingz linn taun": "kings lynn town", "king's lynn town": "kings lynn town",
    "hearts": "hearts gambia", "harts": "hearts gambia",
    "dutch lions": "gambian dutch lions",
    "el guna": "el gouna fc", "el gouna": "el gouna fc",
    "ghazl el mahalla": "ghazl al mahalla", "gazl el mahalla": "ghazl al mahalla",
    "el kana": "olympic el qanah fc", "el qanah": "olympic el qanah fc",
    "petrojet": "suez petrojet",
}
CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
               ["a","b","v","g","d","e","yo","zh","z","i","y","k","l","m","n","o","p","r","s","t","u","f","kh","ts","ch","sh","shch","","y","","e","yu","ya"]))

def norm(s):
    s = str(s or "").lower().replace("ё","е")
    s = "".join(CYR.get(c,c) for c in s)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if c.isalnum() or c.isspace())
    s = " ".join(s.split())
    return ALIASES.get(s, s)

def get(path):
    req = Request(BASE + path, headers={"X-API-KEY": KEY, "Accept":"application/json", "User-Agent":"TotoLab-PitchAPI-Audit/1.0"})
    try:
        with urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            if not isinstance(body, dict) or "data" not in body:
                raise RuntimeError("Unexpected PitchAPI response envelope")
            return body["data"], dict(resp.headers)
    except HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"PitchAPI HTTP {e.code}: {detail}") from e
    except (URLError, TimeoutError) as e:
        raise RuntimeError(f"PitchAPI connection failed: {e}") from e

def rows(value):
    if isinstance(value, list): return value
    if isinstance(value, dict):
        for k in ("matches","data","fixtures","shots"):
            if isinstance(value.get(k), list): return value[k]
    return []

def teams(m):
    h = m.get("home_team") or m.get("team_home") or m.get("home") or {}
    a = m.get("away_team") or m.get("team_away") or m.get("away") or {}
    if isinstance(h, dict): h = h.get("name") or h.get("team_name") or ""
    if isinstance(a, dict): a = a.get("name") or a.get("team_name") or ""
    return str(h), str(a)

def parse_draw():
    payload = json.loads(Path("totobrief-data.json").read_text(encoding="utf-8"))
    active = next((d for d in payload.get("draws",[]) if str(d.get("status","")).lower()=="active"), None)
    if not active: raise RuntimeError("No active TotoBrief draw in totobrief-data.json")
    matches = active.get("matches",[])
    if len(matches) != 15: raise RuntimeError(f"Active draw has {len(matches)} matches, expected 15")
    return active, matches

def score(a,b):
    return SequenceMatcher(None, norm(a), norm(b)).ratio()

def main():
    if not KEY: raise RuntimeError("Repository secret API_PITCHAPI was not mapped to PITCHAPI_API_KEY")
    # Authentication and key validity are tested by this first request.
    active, source_matches = parse_draw()
    date = str(active.get("date",""))[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date): raise RuntimeError(f"Invalid active draw UTC date: {date}")
    fixtures, headers = get(f"/date/{date}?{urlencode({'status':'all'})}")
    candidates = rows(fixtures)
    report = {
        "provider":"PitchAPI", "capturedAt":datetime.now(timezone.utc).isoformat(),
        "drawNumber":active.get("number"), "drawId":active.get("id"), "utcDate":date,
        "apiAuthenticated":True, "fixtureCountForDate":len(candidates),
        "quota":{"limit":headers.get("X-Quota-Limit"),"remaining":headers.get("X-Quota-Remaining"),"reset":headers.get("X-Quota-Reset")},
        "matches":[]
    }
    for source in source_matches:
        name = source.get("name","")
        parts = re.split(r"\s+[—–-]\s+", name, maxsplit=1)
        home, away = (parts+[ "", "" ])[:2]
        ranked=[]
        for item in candidates:
            ph,pa=teams(item)
            s=(score(home,ph)+score(away,pa))/2
            reverse=(score(home,pa)+score(away,ph))/2
            ranked.append((max(s,reverse),s,reverse,item,ph,pa))
        ranked.sort(key=lambda x:x[0], reverse=True)
        best=ranked[0] if ranked else None
        entry={"position":source.get("order"),"sourceMatch":name,"status":"not-found","candidate":None,"shotsStatus":"not-requested"}
        if best and best[0] >= 0.78 and best[1] > best[2] and (len(ranked)==1 or best[0]-ranked[1][0] >= 0.06):
            item=best[3]
            mid=item.get("id")
            entry.update({"status":"matched","candidate":f"{best[4]} — {best[5]}","matchId":mid,"similarity":round(best[1],3)})
            if mid:
                try:
                    shot_data, shot_headers = get(f"/matches/{mid}/shots")
                    shot_list = rows(shot_data)
                    if isinstance(shot_data, dict) and not shot_list and isinstance(shot_data.get("periods"), list):
                        shot_list = [shot for period in shot_data["periods"] for shot in (period.get("shots") or [])]
                    # Preserve only summary metadata; raw API payload may be large.
                    xg_values=[]
                    for sh in shot_list:
                        if isinstance(sh,dict) and isinstance(sh.get("expected_goals"),(int,float)):
                            xg_values.append(float(sh["expected_goals"]))
                    entry["shotsStatus"]="available" if shot_list else "empty"
                    entry["shotCount"]=len(shot_list)
                    entry["shotLevelXgCount"]=len(xg_values)
                    entry["xgTotal"]=round(sum(xg_values),4) if xg_values else None
                    entry["quotaRemainingAfterShots"]=shot_headers.get("X-Quota-Remaining")
                except Exception as exc:
                    entry["shotsStatus"]="error"
                    entry["shotsError"]=str(exc)[:300]
        elif best:
            entry["status"]="ambiguous" if best[0]>=0.65 else "not-found"
            entry["bestCandidate"]=f"{best[4]} — {best[5]}"
            entry["bestSimilarity"]=round(best[0],3)
        report["matches"].append(entry)
    out=Path("pitchapi-audit.json")
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    matched=sum(x["status"]=="matched" for x in report["matches"])
    shots=sum(x["shotsStatus"]=="available" for x in report["matches"])
    print(f"PitchAPI authenticated. Draw {active.get('number')}: fixtures on UTC date={len(candidates)}, matched={matched}/15, shots endpoints with data={shots}.")
    print(f"Quota remaining: {report['quota']['remaining']}")
    for x in report["matches"]:
        print(f"{x['position']:>2}. {x['sourceMatch']} | {x['status']} | {x.get('candidate') or x.get('bestCandidate','')} | shots={x['shotsStatus']}")
    if matched == 0: print("WARNING: API key works, but no TotoBrief fixture could be matched on this UTC date.")
if __name__=="__main__":
    try: main()
    except Exception as exc:
        print(f"PitchAPI audit failed: {exc}",file=sys.stderr)
        sys.exit(1)
