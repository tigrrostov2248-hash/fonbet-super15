const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const sandbox={window:{}};
vm.runInNewContext(fs.readFileSync("source-health.js","utf8"),sandbox,{filename:"source-health.js"});
const api=sandbox.window.TotoSourceHealth;
const toto=JSON.parse(fs.readFileSync("totobrief-data.json","utf8"));
const super15=JSON.parse(fs.readFileSync("super15-data.json","utf8"));
test("both archives have exactly 15 ordered events in every draw",()=>{
 for(const archive of [toto,super15]) for(const draw of archive.draws){
  assert.equal(draw.matches.length,15,"draw "+draw.number);
  assert.equal(JSON.stringify(draw.matches.map(x=>x.order).sort((a,b)=>a-b)),JSON.stringify(Array.from({length:15},(_,i)=>i+1)));
 }
});
test("source market fields remain separate; Pinnacle is never inferred",()=>{
 const a=api.audit(toto),b=api.audit(super15);
 assert.equal(a.matches,toto.draws.length*15);
 assert.equal(b.matches,super15.draws.length*15);
 assert.equal(a.pinnacle,0);
 assert.equal(b.pinnacle,0);
 assert.ok(a.book>0&&a.pool>0);
 assert.ok(b.book>0&&b.pool>0);
});
test("recent draw numbers are cross-checked by event position",()=>{
 const rows=api.crossAudit(toto,super15);
 for(const n of [73,74,75]){
  const row=rows.find(x=>String(x.number)===String(n));
  assert.ok(row,"missing cross-source draw "+n);
  assert.equal(row.superMatches,15);
  assert.equal(row.totoMatches,15);
  assert.equal(row.matched,15,"event-name matching failed in draw "+n);
 }
});
test("missing Pinnacle remains missing",()=>{
 const result=api.audit({draws:[{id:1,number:1,matches:[{order:1,bookmaker:[40,30,30],pool:[40,30,30]}]}]});
 assert.equal(result.pinnacle,0);
});
