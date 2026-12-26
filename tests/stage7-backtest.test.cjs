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
