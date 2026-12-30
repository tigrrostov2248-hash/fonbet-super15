#!/usr/bin/env python3
"""Collect complete GOAL API responses for the active TotoBrief draw."""
from __future__ import annotations
import json, os, re, sys, time
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
import requests

BASE="https://api.goal-api.com/v1"
INPUT=Path("totobrief-data.json")
OUTPUT=Path("goalapi-data.json")
TIMEOUT=25
MAX_REQUESTS=125

CYRILLIC=str.maketrans({"а":"a","б":"b","в":"v","г":"g","д":"d","е":"e","ё":"yo","ж":"zh","з":"z","и":"i","й":"i","к":"k","л":"l","м":"m","н":"n","о":"o","п":"p","р":"r","с":"s","т":"t","у":"u","ф":"f","х":"kh","ц":"ts","ч":"ch","ш":"sh","щ":"shch","ъ":"","ы":"y","ь":"","э":"e","ю":"yu","я":"ya"})
ALIASES={"liverpul":"liverpool","aston villa":"aston villa","estoril":"estoril","alverka":"alverca","motervell":"motherwell","kilmarnok":"kilmarnock","falkirk":"falkirk","karrik reindzhers":"carrick rangers","glentoran":"glentoran","benfika 2":"benfica b","sporting 2 lisabon":"sporting b","luzitaniya loroza":"lusitania lourosa","leiriya":"leiria","kartakhines":"cartagines","deportivo saprissa":"deportivo saprissa","al kuva al dzhaviya":"al quwa al jawiya","al dzholan":"al jolan","navruz":"navruz","erbil":"erbil","vidad kasablanka":"wydad casablanca","far rabat":"far rabat","difaa el dzhadida":"difaa el jadida","magreb fes":"maghreb fes","yunik global":"unique global","gambiya armed forsis":"gambia armed forces","semger":"samger","stiv biko":"steve biko","yunisport bafang":"unisport bafang","kolomb dzha lobo":"colombe dja"}
def norm(value):
    text=str(value or "").casefold().translate(CYRILLIC).replace("&"," and ")
    text=re.sub(r"[^a-z0-9]+"," ",text).strip()
    return re.sub(r"[^a-z0-9]+","",ALIASES.get(text,text))

def split_match(match):
    home=str(match.get("home") or "").strip()
    away=str(match.get("away") or "").strip()
    if home and away: return home,away
    parts=re.split(r"\s+[—–-]\s+",str(match.get("name") or ""),maxsplit=1)
    return (parts[0],parts[1]) if len(parts)==2 else ("","")

def team_name(value):
    if isinstance(value,dict):
        return value.get("name") or value.get("teamName") or value.get("team_name") or ""
    return str(value or "")

def team_obj(row,side):
    keys=("homeTeam","home_team","home") if side=="home" else ("awayTeam","away_team","away")
    for key in keys:
        if key in row: return row[key] or {}
    return {}

def score_pair(target,fixture):
    home,away=target
    fh=team_name(team_obj(fixture,"home"))
    fa=team_name(team_obj(fixture,"away"))
    if not fh or not fa:return 0.0
    direct=min(SequenceMatcher(None,norm(home),norm(fh)).ratio(),SequenceMatcher(None,norm(away),norm(fa)).ratio())
    reverse=min(SequenceMatcher(None,norm(home),norm(fa)).ratio(),SequenceMatcher(None,norm(away),norm(fh)).ratio())
    return max(direct,reverse)

class Client:
    def __init__(self,key):
        self.key=key; self.session=requests.Session(); self.calls=0
    def close(self): self.session.close()
    def get(self,path):
        if self.calls>=MAX_REQUESTS: raise RuntimeError("GOAL API request safety budget reached")
        url=BASE+path
        try:
            r=self.session.get(url,headers={"Authorization":"Bearer "+self.key,"Accept":"application/json","User-Agent":"TotoLab-Provider-Collector/1.0"},timeout=TIMEOUT)
            self.calls+=1
            status=r.status_code
            try: body=r.json()
            except Exception: body={"rawText":r.text[:3000]}
            return {"httpStatus":status,"ok":200<=status<300,"capturedAt":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),"body":body}
        except Exception as exc:
            self.calls+=1
            return {"httpStatus":0,"ok":False,"capturedAt":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),"error":type(exc).__name__+": "+str(exc)[:300]}

def main():
    key=os.environ.get("GOAL_API_KEY","").strip()
    if not key: raise RuntimeError("GOAL_API_KEY secret is missing")
    source=json.loads(INPUT.read_text(encoding="utf-8"))
    draws=source.get("draws") or []
    draw=next((d for d in draws if str(d.get("status","")).casefold() in ("active","open","current")),None)
    if not draw: raise RuntimeError("No active TotoBrief draw")
    matches=sorted(draw.get("matches") or [],key=lambda m:int(m.get("order") or 0))
    if len(matches)!=15: raise RuntimeError("Expected 15 matches")
    dates=sorted({str(m.get("startAt") or "")[:10] for m in matches if m.get("startAt")})
    if not dates: raise RuntimeError("No kickoff dates in active draw")
    client=Client(key)
    snapshot={"provider":"GOAL API","capturedAt":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),
      "draw":{"id":draw.get("id"),"number":draw.get("number"),"dates":dates},"requestBudget":MAX_REQUESTS,
      "dateResponses":{},"matches":[]}
    try:
        all_fixtures=[]
        for date in dates:
            result=client.get("/fixtures/date/"+date+"?limit=100")
            snapshot["dateResponses"][date]=result
            body=result.get("body") or {}
            data=body.get("data",[]) if isinstance(body,dict) else []
            if isinstance(data,dict): data=data.get("fixtures",data.get("items",[]))
            if isinstance(data,list): all_fixtures.extend(data)
        used=set()
        for match in matches:
            target=split_match(match)
            candidates=sorted([(score_pair(target,f),f) for f in all_fixtures],key=lambda x:x[0],reverse=True)
            valid=[x for x in candidates if x[0]>=0.82 and str(x[1].get("id") or x[1].get("fixtureId") or x[1].get("fixture_id") or "") not in used]
            item={"order":match.get("order"),"totoBriefName":match.get("name"),"kickoff":match.get("startAt"),
                  "status":"not-found","candidateCount":len(valid),"endpoints":{}}
            if len(valid)==1:
                fixture=valid[0][1]
                fid=fixture.get("id") or fixture.get("fixtureId") or fixture.get("fixture_id") or fixture.get("apiId") or fixture.get("api_id")
                home=team_obj(fixture,"home"); away=team_obj(fixture,"away")
                hid=home.get("id") if isinstance(home,dict) else None
                aid=away.get("id") if isinstance(away,dict) else None
                item.update({"status":"matched","matchScore":round(valid[0][0],4),"fixtureId":fid,"homeTeamId":hid,"awayTeamId":aid,"rawFixture":fixture})
                if fid:
                    for label,suffix in (("detail",""),("statistics","/statistics"),("lineups","/lineups"),("events","/events"),("odds","/odds"),("predictions","/predictions")):
                        item["endpoints"][label]=client.get("/fixtures/"+str(fid)+suffix)
                if hid and aid:
                    item["endpoints"]["h2h"]=client.get("/h2h/"+str(hid)+"/"+str(aid))
                if fid: used.add(str(fid))
            elif len(valid)>1:
                item.update({"status":"ambiguous","candidates":[{"score":round(x[0],4),"fixture":x[1]} for x in valid[:5]]})
            else:
                item["candidatesPreview"]=[{"score":round(x[0],4),"fixture":x[1]} for x in candidates[:3]]
            snapshot["matches"].append(item)
        snapshot["requestCount"]=client.calls
        snapshot["matchedCount"]=sum(x["status"]=="matched" for x in snapshot["matches"])
        def useful(item, endpoint, predicate):
            body=((item.get("endpoints",{}).get(endpoint) or {}).get("body") or {})
            return bool(((body.get("data") or {}) if isinstance(body,dict) else {}) and predicate(body))
        snapshot["summary"]={"matchesTotal":15,"matchesMatched":snapshot["matchedCount"],
          "statisticsAvailable":sum(useful(x,"statistics",lambda b: bool((b.get("data") or {}).get("hasStatistics")) or any((b.get("data") or {}).get("match",{}).values())) for x in snapshot["matches"]),
          "lineupsAvailable":sum(useful(x,"lineups",lambda b: bool((b.get("data") or {}).get("hasLineups"))) for x in snapshot["matches"]),
          "eventsAvailable":sum(useful(x,"events",lambda b: int(b.get("count") or 0)>0) for x in snapshot["matches"]),
          "oddsAvailable":sum(bool((x.get("endpoints",{}).get("odds") or {}).get("ok")) for x in snapshot["matches"]),
          "predictionsAvailable":sum(bool((x.get("endpoints",{}).get("predictions") or {}).get("ok")) for x in snapshot["matches"]),
          "h2hAvailable":sum(useful(x,"h2h",lambda b: bool((b.get("data") or {}).get("directMatches") or (b.get("data") or {}).get("team1Recent") or (b.get("data") or {}).get("team2Recent"))) for x in snapshot["matches"])}
        tmp=OUTPUT.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(snapshot,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        json.loads(tmp.read_text(encoding="utf-8")); tmp.replace(OUTPUT)
        print("GOAL API snapshot saved:",snapshot["matchedCount"],"/15 matched; requests:",client.calls)
    finally: client.close()

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("GOAL_API_COLLECTION_FAILED:",str(exc)[:400],file=sys.stderr); sys.exit(1)
