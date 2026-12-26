const test=require("node:test");
const assert=require("node:assert/strict");
const bt=require("../stage7-backtest.js");
const match=(result="1")=>({bookmaker:[50,30,20],p:[],result});
const draw=(date,number,result="1",id=number)=>({id,number,date,source:"TotoBrief",matches:Array.from({length:15},()=>match(result))});
test("normalizes date-only and ISO timestamps",()=>{
 assert.equal(bt.dateKey("2026-12-01"),"2026-12-01");
 assert.equal(bt.dateKey("2026-12-01T22:15:00.000000Z"),"2026-12-01");
 assert.equal(bt.dateKey("bad"),null);
});
test("excludes incomplete and undated draws",()=>{
 const valid=draw("2026-12-01","1");
 const partial=draw("2026-12-02","2");partial.matches[14].result=null;
 const undated=draw("","3");
 assert.equal(bt.normalizeDraws([valid,partial,undated]).length,1);
});
test("prior history excludes same-day and future draws",()=>{
 const rows=bt.normalizeDraws([
  draw("2026-12-01T08:00:00Z","1","1"),
  draw("2026-12-02T08:00:00Z","2","X"),
  draw("2026-12-02T18:00:00Z","3","2"),
  draw("2026-12-03T08:00:00Z","4","1")
 ]);
 const prior=bt.priorHistory(rows,rows[2]);
 assert.deepEqual(prior.map(x=>x.number),["1"]);
});
test("generator returns unique columns within a 1000 ruble set",()=>{
 const rows=Array.from({length:15},()=>match("1"));
 const cols=bt.buildColumns(rows,20,"market",[1,1,1],bt.rng(42));
 assert.equal(cols.length,20);
 assert.equal(new Set(cols.map(x=>x.join(""))).size,20);
 assert.equal(cols.length*50,1000);
});
test("walk-forward windows use only earlier calendar dates",()=>{
 const rows=bt.normalizeDraws(Array.from({length:40},(_,i)=>draw(new Date(Date.UTC(2026,0,i+1)).toISOString().slice(0,10),String(i+1),"1")));
 const result=bt.evaluateWindow(rows,"80/20",{repeats:1,columnsPerSet:2,minHistory:30});
 assert.equal(result.ok,true);
 assert.equal(result.train80Draws,32);
 assert.equal(result.targetDraws,8);
 assert.equal(result.scoredDraws,8);
 assert.ok(result.strategies.every(x=>x.virtualSets===8));
});
test("last 100 and 200 are marked unavailable when history is short",()=>{
 const rows=bt.normalizeDraws(Array.from({length:40},(_,i)=>draw(new Date(Date.UTC(2026,0,i+1)).toISOString().slice(0,10),String(i+1),"1")));
 assert.equal(bt.evaluateWindow(rows,100).ok,false);
 assert.equal(bt.evaluateWindow(rows,200).reason,"insufficient_draws");
});

test("full-history walk-forward tests every draw after the minimum prior history",()=>{
 const rows=bt.normalizeDraws(Array.from({length:40},(_,i)=>draw(new Date(Date.UTC(2026,0,i+1)).toISOString().slice(0,10),String(i+1),"1")));
 const result=bt.evaluateWindow(rows,"all",{repeats:1,columnsPerSet:2,minHistory:30});
 assert.equal(result.ok,true);
 assert.equal(result.targetDraws,10);
 assert.equal(result.scoredDraws,10);
 assert.equal(result.firstTargetDate,"2026-01-31");
 assert.equal(result.strategies[0].minPriorDraws,30);
});

const fs=require("node:fs");
const path=require("node:path");
const root=path.resolve(__dirname,"..");
test("real TotoBrief and Super15 archives both load into Stage 7",()=>{
 const brief=JSON.parse(fs.readFileSync(path.join(root,"totobrief-data.json"),"utf8"));
 const super15=JSON.parse(fs.readFileSync(path.join(root,"super15-data.json"),"utf8"));
 const report=bt.run(brief.draws,super15.draws,{repeats:1,columnsPerSet:2,minHistory:30});
 assert.ok(report.totoBrief.completeDraws>=500, "TotoBrief archive should contain hundreds of completed draws");
 assert.ok(report.super15.completeDraws>=50, "Super15 archive should contain its completed draws");
 assert.equal(report.totoBrief.completeDraws,595);
 assert.equal(report.super15.completeDraws,63);
 assert.equal(report.totoBrief.fullHistory.scoredDraws,565);
 assert.equal(report.super15.fullHistory.scoredDraws,33);
});
test("same archive and options produce identical repeated results",()=>{
 const brief=JSON.parse(fs.readFileSync(path.join(root,"totobrief-data.json"),"utf8"));
 const super15=JSON.parse(fs.readFileSync(path.join(root,"super15-data.json"),"utf8"));
 const options={repeats:1,columnsPerSet:5,minHistory:30};
 const first=bt.run(brief.draws,super15.draws,options);
 const second=bt.run(brief.draws,super15.draws,options);
 assert.deepEqual(first,second);
});
test("all windows report insufficient history instead of fabricated scores",()=>{
 const small=bt.normalizeDraws(Array.from({length:20},(_,i)=>draw(new Date(Date.UTC(2026,0,i+1)).toISOString().slice(0,10),String(i+1),"1")));
 const result=bt.evaluateWindow(small,"all",{repeats:1,columnsPerSet:2,minHistory:30});
 assert.equal(result.scoredDraws,0);
 assert.equal(result.strategies[0].virtualSets,0);
 assert.equal(bt.evaluateWindow(small,100).reason,"insufficient_draws");
});
