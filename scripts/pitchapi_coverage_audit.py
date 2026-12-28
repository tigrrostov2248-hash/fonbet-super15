#!/usr/bin/env python3
"""PitchAPI competition catalogue and recent team-form coverage audit."""
import json, os, re, sys, unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE="https://api.pitchapi.dev/v1"
KEY=os.environ.get("PITCHAPI_API_KEY","").strip()
ALIASES={"el guna":"el gouna","ghazl el mahalla":"ghazl al mahalla","el kana":"olympic el qanah","petrojet":"suez petrojet","hearts":"hearts gambia","harts":"hearts gambia","dutch lions":"gambian dutch lions"}
CYR=dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",["a","b","v","g","d","e","yo","zh","z","i","y","k","l","m","n","o","p","r","s","t","u","f","kh","ts","ch","sh","shch","","y","","e","yu","ya"]))
def norm(s):
 s=str(s or "").lower().replace("ё","е")
 s="".join(CYR.get(c,c) for c in s)
 s=unicodedata.normalize("NFKD",s)
 s="".join(c for c in s if c.isalnum() or c.isspace())
 s=" ".join(s.split())
 return ALIASES.get(s,s)
def get(path):
 req=Request(BASE+path,headers={"X-API-KEY":KEY,"Accept":"application/json","User-Agent":"TotoLab-PitchAPI-Coverage-Audit/1.0"})
 try:
  with urlopen(req,timeout=30) as resp:
   body=json.loads(resp.read().decode("utf-8"))
   if not isinstance(body,dict) or "data" not in body: raise RuntimeError("Unexpected response envelope")
   return body["data"]
 except HTTPError as e: raise RuntimeError(f"PitchAPI HTTP {e.code}: {e.read().decode('utf-8','replace')[:300]}")
 except (URLError,TimeoutError) as e: raise RuntimeError(f"PitchAPI connection failed: {e}")
def arr(v):
 if isinstance(v,list): return v
 if isinstance(v,dict):
  # PitchAPI shots are nested under data.periods[].shots; get() unwraps
  # the outer response envelope, so flatten the half-grouped payload here.
  periods=v.get("periods")
  if isinstance(periods,list):
   return [shot for period in periods if isinstance(period,dict)
           for shot in (period.get("shots") or []) if isinstance(shot,dict)]
  for k in ("leagues","matches","data","fixtures","results","shots"):
   if isinstance(v.get(k),list): return v[k]
 return []
def field(x,*keys):
 for k in keys:
  if x.get(k) is not None:return x[k]
 return None
def teams(m):
 h=field(m,"home_team","team_home","home") or {}
 a=field(m,"away_team","team_away","away") or {}
 if isinstance(h,dict):h=field(h,"name","team_name") or ""
 if isinstance(a,dict):a=field(a,"name","team_name") or ""
 return str(h),str(a)
def league_meta(league):
 # The live catalogue can omit country fields; resolve metadata before matching.
 lid=field(league,"id","league_id")
 if not lid:return league
 try:
  detail=get("/leagues/"+str(lid))
  if isinstance(detail,dict):
   if isinstance(detail.get("league"),dict): detail=detail["league"]
   merged=dict(league); merged.update({k:v for k,v in detail.items() if v is not None})
   return merged
 except Exception:
  pass
 return league

def main():
 if not KEY: raise RuntimeError("API_PITCHAPI secret is not mapped")
 payload=json.loads(Path("totobrief-data.json").read_text(encoding="utf-8"))
 active=next((d for d in payload.get("draws",[]) if str(d.get("status","")).lower()=="active"),None)
 if not active: raise RuntimeError("No active TotoBrief draw")
 sources=active.get("matches",[])
 catalogue=arr(get("/leagues"))
 targets=["egypt","national league","national league north","national league south","isthmian","liga alef","gfa league","gambia"]
 selected=[]
 for original in catalogue:
  nm=str(field(original,"name","league_name") or "")
  country=str(field(original,"country","country_name") or "")
  candidate=any(t in norm(nm+" "+country) for t in targets) or norm(nm)=="premier league"
  if not candidate: continue
  league=league_meta(original) if not country else original
  nm=str(field(league,"name","league_name") or "")
  country=str(field(league,"country","country_name") or "")
  if any(t in norm(nm+" "+country) for t in targets) or (norm(nm)=="premier league" and not country):
   selected.append(league)
 result={"provider":"PitchAPI","capturedAt":datetime.now(timezone.utc).isoformat(),"drawNumber":active.get("number"),"catalogueCount":len(catalogue),"catalogueRaw":catalogue,"selectedLeagues":[],"teams":[],"notes":[]}
 for lg in selected:
  lid=field(lg,"id","league_id")
  name=field(lg,"name","league_name")
  country=field(lg,"country","country_name")
  seasons=field(lg,"seasons","available_seasons") or []
  current=field(lg,"current_season","season")
  season=current
  if isinstance(seasons,list) and seasons:
   # Prefer the newest season marked current, otherwise first listed.
   season=next((x.get("name") or x.get("season") for x in seasons if isinstance(x,dict) and x.get("is_current")),None) or (seasons[-1].get("name") or seasons[-1].get("season") if isinstance(seasons[-1],dict) else seasons[-1])
  rec={"id":lid,"name":name,"country":country,"currentSeason":season,"seasonOptions":seasons,"countryVerified":bool(country),"matchFetch":"not-requested"}
  if lid:
   try:
    q={"status":"played"}
    if season:q["season"]=str(season)
    matches=arr(get(f"/leagues/{lid}/matches?{urlencode(q)}"))
    rec["matchFetch"]="success";rec["completedMatchesReturned"]=len(matches)
    rec["matchesWithShotStats"]=sum(1 for m in matches if field(m,"stats","statistics","shots") is not None)
    rec["teamMatches"]={}
    rec["xgAudit"]={"attempted":0,"matchesWithXg":0,"shotsWithXg":0,"errors":[]}
    for source in sources:
     nm=str(source.get("name",""))
     bits=re.split(r"\s+[—–-]\s+",nm,maxsplit=1)
     for team in bits[:2]:
      if not team:continue
      ranked=[]
      for m in matches:
       h,a=teams(m)
       sc=max(SequenceMatcher(None,norm(team),norm(h)).ratio(),SequenceMatcher(None,norm(team),norm(a)).ratio())
       if sc>=0.76:ranked.append((sc,m,h,a))
      ranked.sort(key=lambda x:x[0],reverse=True)
      if ranked:
       chosen=[]
       for sc,m,h,a in ranked[:5]:
        chosen.append({"matchId":field(m,"id"),"home":h,"away":a,"date":field(m,"date","match_date","time_utc"),"status":field(m,"status"),"scoreHome":field(m,"score_home"),"scoreAway":field(m,"score_away"),"similarity":round(sc,3),"statsFields":sorted((field(m,"stats","statistics") or {}).keys()) if isinstance(field(m,"stats","statistics"),dict) else []})
       rec["teamMatches"][team]=chosen
    checked=set()
    for team_rows in rec["teamMatches"].values():
     for row in team_rows:
      mid=row.get("matchId")
      if not mid or mid in checked: continue
      checked.add(mid); rec["xgAudit"]["attempted"]+=1
      try:
       shotdata=get("/matches/"+str(mid)+"/shots")
       shots=arr(shotdata)
       xgshots=[sh for sh in shots if field(sh,"expected_goals","xg") is not None]
       if xgshots: rec["xgAudit"]["matchesWithXg"]+=1
       rec["xgAudit"]["shotsWithXg"]+=len(xgshots)
      except Exception as e:
       if len(rec["xgAudit"]["errors"])<5: rec["xgAudit"]["errors"].append(str(e)[:180])
   except Exception as e:
    rec["matchFetch"]="error";rec["error"]=str(e)[:300]
  result["selectedLeagues"].append(rec)
 out=Path("pitchapi-coverage-audit.json");out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 print(f"PitchAPI authenticated. Catalogue: {len(catalogue)} competitions; relevant leagues: {len(selected)}.")
 for x in result["selectedLeagues"]:print(f"{x.get('country')} | {x.get('name')} | season={x.get('currentSeason')} | matches={x.get('completedMatchesReturned','?')} | {x['matchFetch']}")
 print(f"Report: {out}")
if __name__=="__main__":
 try:main()
 except Exception as e:print(f"Coverage audit failed: {e}",file=sys.stderr);sys.exit(1)
