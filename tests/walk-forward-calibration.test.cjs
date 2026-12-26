const test=require("node:test");
const assert=require("node:assert/strict");
const c=require("../walk-forward-calibration.js");
test("reject invalid or missing probabilities",()=>{
  assert.equal(c.probabilities([50,30,9]),null);
  assert.equal(c.probabilities([48,26,24]).reduce((a,b)=>a+b,0),1);
  assert.equal(c.probabilities([50,null,50]),null);
  assert.equal(c.probabilities([50,30,20]).reduce((a,b)=>a+b,0),1);
});
test("scores known outcomes",()=>{
  const s=c.score([0.5,0.3,0.2],"1");
  assert.ok(Math.abs(s.brier-0.38)<1e-10);
  assert.ok(Math.abs(s.logLoss+Math.log(0.5))<1e-10);
  assert.equal(s.correct,1);
  assert.equal(c.score([0.5,0.3,0.2],null),null);
});
test("sort dates and exclude unfinished matches",()=>{
  const m={bookmaker:[50,30,20],result:"1"};
  const r=c.run([{date:"2026-12-02",matches:[m,{...m,result:null}]},{date:"2026-12-01",matches:[{...m,result:"X"}]}]);
  assert.equal(r.summary.n,2);
  assert.equal(r.skipped,1);
  assert.equal(r.rows[0].date,"2026-12-01");
  assert.equal(r.calibration[1].bins[3].n,2);
  assert.equal(r.calibration[1].bins[3].frequency,0.5);
});

test("accepts ISO timestamps and batches draws on the same calendar date",()=>{
  const make=(date,result)=>({date,matches:[{bookmaker:[50,30,20],result}]});
  const r=c.run([
    make("2026-12-02T18:45:00.000000Z","1"),
    make("2026-12-01T22:15:00+03:00","X"),
    make("2026-12-02T19:00:00.000000Z","2"),
    make("not-a-date","1")
  ]);
  assert.equal(c.dateKey("2026-12-02T18:45:00.000000Z"),"2026-12-02");
  assert.equal(c.dateKey("2026-12-02"),"2026-12-02");
  assert.equal(c.dateKey("not-a-date"),null);
  assert.equal(r.summary.n,3);
  assert.equal(r.skipped,1);
  assert.deepEqual(r.rows.map(x=>x.date),["2026-12-01","2026-12-02","2026-12-02"]);
});
