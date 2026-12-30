const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

async function run() {
  const future = new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString();
  const capturedAt = new Date().toISOString();
  const event = {
    eventId: "p-100",
    home: "Home FC",
    away: "Away FC",
    starts: future,
    odds: [2.1, 3.2, 3.6],
    probabilities: [45.714286, 30, 24.285714],
    capturedAt,
    league: "Test League"
  };
  let payload = { source: "PinnAPI", capturedAt, stale: false, events: [event] };
  const window = {};
  const context = {
    window,
    Date,
    fetch: async () => ({ ok: true, json: async () => payload }),
    console
  };
  vm.runInNewContext(fs.readFileSync("pinnapi-client.js", "utf8"), context);

  const match = { home: "Home FC", away: "Away FC", startAt: future, p: [] };
  const result = await window.TotoPinnAPI.enrich([match, ...Array.from({ length: 14 }, () => ({ p: [40, 30, 30] }))]);
  assert.equal(result.applied, 1);
  assert.deepEqual(Array.from(match.p), [45.714286, 30, 24.285714]);
  assert.equal(match.pSource, "PinnAPI");
  assert.equal(match.pCapturedAt, capturedAt);
  assert.equal(match.pinnapiStatus.code, "present");

  const mismatch = { home: "Different Home", away: "Away FC", startAt: future, p: [] };
  const mismatchResult = await window.TotoPinnAPI.enrich([mismatch, ...Array.from({ length: 14 }, () => ({ p: [40, 30, 30] }))]);
  assert.equal(mismatchResult.applied, 0);
  assert.deepEqual(Array.from(mismatch.p), []);
  assert.equal(mismatch.pinnapiStatus.code, "not-found");

  payload = { source: "PinnAPI", capturedAt, stale: true, events: [event] };
  const staleMatch = { home: "Home FC", away: "Away FC", startAt: future, p: [] };
  const staleResult = await window.TotoPinnAPI.enrich([staleMatch, ...Array.from({ length: 14 }, () => ({ p: [40, 30, 30] }))]);
  assert.equal(staleResult.applied, 0);
  assert.match(staleResult.reason, /устарел|stale/i);
  assert.equal(staleMatch.pinnapiStatus.code, "stale");

  payload = { source: "PinnAPI", capturedAt, stale: false, events: [{
    ...event,
    eventId: "p-cyrillic",
    home: "El Gounah",
    away: "Ghazl El Mahallah"
  }] };
  const cyrillicMatch = { home: "Эль-Гуна", away: "Газль Эль-Махалла", startAt: future, p: [] };
  const cyrillicResult = await window.TotoPinnAPI.enrich([cyrillicMatch, ...Array.from({ length: 14 }, () => ({ p: [40, 30, 30] }))]);
  assert.equal(cyrillicResult.applied, 1, "Russian Fonbet team names should match Latin PinnAPI names");
  assert.equal(cyrillicMatch.pSource, "PinnAPI");

  payload = { source: "PinnAPI", capturedAt, stale: false, events: [{
    ...event,
    eventId: "p-gambia",
    home: "Hart Academy FC",
    away: "Gambian Dutch Lions"
  }] };
  const gambiaMatch = { home: "Harts", away: "Gambian Dutch Lions", startAt: future, p: [] };
  const gambiaResult = await window.TotoPinnAPI.enrich([gambiaMatch, ...Array.from({ length: 14 }, () => ({ p: [40, 30, 30] }))]);
  assert.equal(gambiaResult.applied, 1, "Harts should match Hart Academy FC only against Gambian Dutch Lions");
  assert.equal(gambiaMatch.pinnapiStatus.code, "present");

  const aliasCases = [
    ["Каррик Рейнджерс", "Гленторан", "Carrick Rangers", "Glentoran"],
    ["Бенфика 2", "Спортинг 2 Лиссабон", "Benfica II", "Sporting Lisbon II"],
    ["Лузитания Лороза", "Лейрия", "Lusitania Lourosa", "UD Leiria"],
    ["Видад Касабланка", "ФАР Рабат", "Wydad AC", "FAR Rabat"]
  ];
  for (let index = 0; index < aliasCases.length; index++) {
    const [home, away, providerHome, providerAway] = aliasCases[index];
    payload = { source: "PinnAPI", capturedAt, stale: false, events: [{
      ...event, eventId: "p-alias-" + index, home: providerHome, away: providerAway
    }] };
    const aliasMatch = { home, away, startAt: future, p: [] };
    const aliasResult = await window.TotoPinnAPI.enrich([aliasMatch, ...Array.from({ length: 14 }, () => ({ p: [40, 30, 30] }))]);
    assert.equal(aliasResult.applied, 1, "Controlled team alias should match " + home + " — " + away);
    assert.equal(aliasMatch.pSource, "PinnAPI");
  }

  payload = { source: "PinnAPI", capturedAt, stale: false, events: [
    { ...event, eventId: "p-duplicate-1" },
    { ...event, eventId: "p-duplicate-2" }
  ] };
  const ambiguousMatch = { home: "Home FC", away: "Away FC", startAt: future, p: [] };
  const ambiguousResult = await window.TotoPinnAPI.enrich([ambiguousMatch, ...Array.from({ length: 14 }, () => ({ p: [40, 30, 30] }))]);
  assert.equal(ambiguousResult.applied, 0, "Ambiguous duplicate fixtures must not be used");


  payload = { source: "PinnAPI", capturedAt, stale: false, events: [{ ...event, eventId: "p-no-market", probabilities: [], odds: [] }] };
  const noMarketMatch = { home: "Home FC", away: "Away FC", startAt: future, p: [] };
  const noMarketResult = await window.TotoPinnAPI.enrich([noMarketMatch, ...Array.from({ length: 14 }, () => ({ p: [40, 30, 30] }))]);
  assert.equal(noMarketResult.applied, 0);
  assert.equal(noMarketMatch.pinnapiStatus.code, "no-market");

  payload = { source: "PinnAPI", capturedAt, stale: false, events: [] };
  const absentMatch = { home: "Hearts Gambia", away: "Gambian Dutch Lions", startAt: future, b: [40, 30, 30], p: [] };
  const absentResult = await window.TotoPinnAPI.enrich([absentMatch, ...Array.from({ length: 14 }, () => ({ p: [40, 30, 30] }))]);
  assert.equal(absentResult.applied, 0);
  assert.equal(absentMatch.pinnapiStatus.code, "not-found");

  console.log("PinnAPI client tests passed.");
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
