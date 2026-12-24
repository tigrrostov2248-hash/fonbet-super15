const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const sandbox={window:{}};
vm.runInNewContext(fs.readFileSync("source-health.js","utf8"),sandbox,{filename:"source-health.js"});
const api=sandbox.window.TotoSourceHealth;
const toto=JSON.parse(fs.readFileSync("totobrief-data.json","utf8"));
const super15=JSON.parse(fs.readFileSync("super15-data.json","utf8"));
test("both archives have exactly 15 ordered named events in every draw",()=>{
 for(const archive of [toto,super15]) for(const draw of archive.draws){
  assert.equal(draw.matches.length,15,"draw "+draw.number);
  assert.equal(JSON.stringify(draw.matches.map(x=>x.order).sort((a,b)=>a-b)),JSON.stringify(Array.from({length:15},(_,i)=>i+1)));
  assert.ok(draw.matches.every(x=>String(x.name||"").trim()),"missing event name in draw "+draw.number);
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
 assert.equal(a.missingPinnacle,a.matches);
 assert.equal(b.missingPinnacle,b.matches);
});
test("recent draw numbers are cross-checked by event position and date",()=>{
 const rows=api.crossAudit(toto,super15);
 for(const n of [73,74,75]){
  const row=rows.find(x=>String(x.number)===String(n));
  assert.ok(row,"missing cross-source draw "+n);
  assert.equal(row.status,"matched");
  assert.equal(row.superMatches,15);
  assert.equal(row.totoMatches,15);
  assert.equal(row.matched,15,"event-name matching failed in draw "+n);
 }
});
test("reused draw numbers from older seasons are not falsely matched",()=>{
 const rows=api.crossAudit(toto,super15);
 for(const n of [2,3,4]){
  const row=rows.find(x=>String(x.number)===String(n));
  assert.ok(row,"missing audit row "+n);
  assert.equal(row.status,"date_mismatch");
  assert.equal(row.matched,null);
 }
});
test("missing and malformed quote sets are counted without source substitution",()=>{
 const result=api.audit({draws:[{id:1,number:1,matches:[
  {order:1,name:"A — B",bookmaker:[40,30,30],pool:[40,30,30]},
  {order:2,name:"C — D",bookmaker:[40,30,30],pool:[]},
  {order:3,name:"E — F",bookmaker:[40,30,30],pool:[10,10,10]}
 ]}]});
 assert.equal(result.pinnacle,0);
 assert.equal(result.missingPinnacle,3);
 assert.equal(result.missingPool,1);
 assert.equal(result.invalidPool,1);
});
