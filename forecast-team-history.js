/* Walk-forward research for Super15 team-history features.
 * No live forecast integration: this module only evaluates whether archive-only
 * team form adds value. Same-date draws are excluded to avoid leakage.
 */
(function(root){
"use strict";
const SIGNS=["1","X","2"];
function normName(v){return String(v||"").normalize("NFKC").toLocaleLowerCase("ru-RU").replace(/ё/g,"е").replace(/[–—-]/g," ").replace(/[^\p{L}\p{N}]+/gu," ").trim().replace(/\s+/g," ");}
function validVector(v){if(!Array.isArray(v)||v.length!==3)return null;const a=v.map(Number),sum=a.reduce((x,y)=>x+y,0);if(a.some(x=>!Number.isFinite(x)||x<0)||sum<=0)return null;return a.map(x=>x/sum);}
function complete(d){return !!d&&Array.isArray(d.matches)&&d.matches.length===15&&d.matches.every(m=>SIGNS.includes(String(m&&m.result||"").toUpperCase()));}
function teamRecords(prior){
 const map=new Map();
 function add(name,outcome){const key=normName(name);if(!key)return;let v=map.get(key);if(!v){v={W:0,D:0,L:0,n:0};map.set(key,v);}v[outcome]++;v.n++;}
 for(const d of prior)for(const m of d.matches||[]){if(!String(m.championship||"").toLocaleLowerCase("ru-RU").startsWith("футбол"))continue;const r=String(m.result||"").toUpperCase();if(!SIGNS.includes(r))continue;add(m.home,r==="1"?"W":r==="X"?"D":"L");add(m.away,r==="2"?"W":r==="X"?"D":"L");}
 return map;
}
function teamPrior(map,name,side,minMatches=3){
 const v=map.get(normName(name));if(!v||v.n<minMatches)return null;
 const a=[v.W+1,v.D+1,v.L+1],sum=a.reduce((x,y)=>x+y,0);
 const p=a.map(x=>x/sum);
 return side==="home"?p:[p[2],p[1],p[0]];
}
function combineTeamPriors(map,m,minMatches=3){
 const h=teamPrior(map,m.home,"home",minMatches),a=teamPrior(map,m.away,"away",minMatches);
 if(!h||!a)return null;
 return [0,1,2].map(i=>(h[i]+a[i])/2);
}
function metrics(rows,key){
 let n=0,hit=0,brier=0,logLoss=0;
 for(const row of rows){const p=row[key];if(!p)continue;const actual=SIGNS.indexOf(row.actual);if(actual<0)continue;n++;if(p.indexOf(Math.max(...p))===actual)hit++;brier+=p.reduce((s,v,i)=>s+(v-(i===actual?1:0))**2,0);logLoss-=Math.log(Math.max(1e-12,p[actual]));}
 return {n,top1Pct:n?100*hit/n:null,brier:n?brier/n:null,logLoss:n?logLoss/n:null};
}
function run(archive,options={}){
 const minMatches=Number(options.minTeamMatches)||3;
 const weights=Array.isArray(options.weights)?options.weights:[0.1,0.2,0.3];
 const draws=(Array.isArray(archive)?archive:[]).filter(complete).filter(d=>/^\d{4}-\d{2}-\d{2}$/.test(String(d.date||""))).slice().sort((a,b)=>String(a.date).localeCompare(String(b.date))||Number(a.number||a.id)-Number(b.number||b.id));
 const rows=[],coverage={};
 for(let i=0;i<draws.length;i++){
  const target=draws[i],prior=draws.slice(0,i).filter(d=>String(d.date)<String(target.date));
  if(!prior.length)continue;
  const teamMap=teamRecords(prior);
  for(const m of target.matches){
   const market=validVector(m.bookmaker),actual=String(m.result||"").toUpperCase();
   if(!market||!SIGNS.includes(actual)||!m.home||!m.away)continue;
   const team=combineTeamPriors(teamMap,m,minMatches);
   const row={drawNumber:target.number,date:target.date,home:m.home,away:m.away,actual,market,team};
   rows.push(row);
   if(team)coverage[minMatches]=(coverage[minMatches]||0)+1;
  }
 }
 const baseline=metrics(rows,"market"),covered=rows.filter(r=>r.team),baselineCovered=metrics(covered,"market");
 const blends=weights.map(w=>{const sample=covered.map(r=>({...r,blend:r.market.map((p,i)=>(1-w)*p+w*r.team[i])}));return {teamWeight:w,metrics:metrics(sample,"blend"),baselineOnSameMatches:baselineCovered};});
 return {method:"strict_prior_calendar_date_team_form_blend",archiveDraws:(archive||[]).length,completedDraws:draws.length,evaluatedMatches:rows.length,minTeamMatches:minMatches,teamCoverage:covered.length,coveragePct:rows.length?100*covered.length/rows.length:0,baselineAll:baseline,baselineCovered,blends,limitations:["Only exact normalized team-name matches are used; aliases are not guessed.","Only completed draws on strictly earlier calendar dates contribute team history; same-day matches are excluded.","Super15 bookmaker quote capture timestamps are unverified, so bookmaker comparisons are descriptive research, not a verified pre-match backtest.","No changes are made to live forecast probabilities."]};
}
const api={normName,validVector,complete,teamRecords,teamPrior,combineTeamPriors,metrics,run};
if(typeof module!=="undefined"&&module.exports)module.exports=api;
if(root)root.TotoTeamHistoryResearch=api;
})(typeof window!=="undefined"?window:globalThis);
