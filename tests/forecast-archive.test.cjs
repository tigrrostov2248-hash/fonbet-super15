const assert = require("node:assert/strict");
const Archive = require("../forecast-archive.js");
function memoryStorage() {
  const values = new Map();
  return {
    getItem: key => values.has(key) ? values.get(key) : null,
    setItem: (key, value) => values.set(key, String(value))
  };
}
const storage = memoryStorage();
const entries = Array.from({length:15}, (_,i) => ({
  index:i+1, name:"Team "+(i+1)+" — Opponent "+(i+1),
  sign:i%3===0?"1":i%3===1?"X":"2",
  second:"X", probs:[0.5,0.3,0.2], sources:["Bookmaker"]
}));
const forecast = {ok:true,createdAt:"2026-12-30T08:00:00.000Z",draw:"81",
  method:"Bookmaker + Pinnacle",backtestEligible:false,verifiedPreMatchCount:0,entries};
const matches = entries.map((entry,i)=>({
  name:entry.name,result:i%3===0?"1":i%3===1?"2":"2"
}));
const saved = Archive.append(forecast,{drawNumber:"81",matches},storage);
assert.equal(saved.drawNumber,"81");
assert.equal(Archive.read(storage).length,1);
assert.deepEqual(Archive.read(storage)[0].entries,entries);
const draw = {number:"81",date:"2026-12-30T00:00:00.000Z",matches};
const evaluation = Archive.evaluate(saved,draw);
assert.equal(evaluation.checked,15);
assert.equal(evaluation.hits,10);
assert.equal(evaluation.complete,true);
assert.equal(Archive.forDraw(Archive.read(storage),draw).length,1);
const mismatch = {...draw,matches:matches.map((m,i)=>i===0?{...m,name:"Different teams"}:m)};
assert.equal(Archive.evaluate(saved,mismatch).checked,14);
assert.equal(Archive.evaluate(saved,mismatch).items[0].hit,null);
assert.throws(()=>Archive.append({ok:true,entries:[]},{},storage),/полный прогноз/);

const legacyStorage = memoryStorage();
legacyStorage.setItem("totolab_forecast15", JSON.stringify({...forecast, draw:"80"}));
const migrated = Archive.migrateLegacy(legacyStorage);
assert.equal(migrated.drawNumber,"80");
assert.equal(migrated.legacy,true);
assert.equal(Archive.read(legacyStorage).length,1);
assert.equal(Archive.migrateLegacy(legacyStorage),null);
\nconsole.log("Forecast archive tests passed");
