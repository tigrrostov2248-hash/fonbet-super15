const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const source = fs.readFileSync("history-analysis.js", "utf8");
const sandbox = { window: {} };
vm.runInNewContext(source, sandbox, { filename: "history-analysis.js" });
const api = sandbox.window.TotoHistoryAnalysis;

test("current main archive is compatible with the module", () => {
  const archive = JSON.parse(fs.readFileSync("super15-data.json", "utf8"));
  const rows = api.readRows(archive);
  const known = rows.filter(row => row.result).length;
  const unknown = rows.length - known;
  const outcomeCounts = api.counts(rows);
  assert.ok(archive.draws.length >= 71, "archive should retain the original historical draws");
  assert.equal(rows.length, archive.draws.length * 15);
  assert.equal(known + unknown, rows.length);
  assert.equal(Object.values(outcomeCounts).reduce((sum, count) => sum + count, 0), known);
  assert.equal(new Set(rows.map(row => row.pos)).size, 15);
  assert.equal(api.validMarketRows(rows).length, rows.length);
});

test("dynamic archive labels are HTML-escaped", () => {
  assert.equal(
    api.escapeHtml("<img src=x onerror='alert(1)'>&"),
    "&lt;img src=x onerror=&#39;alert(1)&#39;&gt;&amp;"
  );
});

test("readRows keeps partial matches and strictly validates numeric odds", () => {
  const rows = api.readRows({
    source: "Super15",
    draws: [{
      number: 7,
      date: "2026-10-14",
      status: "partial",
      matches: [
        { order: 1, championship: "Лига", name: "A — B", home: "A", away: "B", result: "1", bookmaker: [40, 30, 30], pool: [42, 28, 30] },
        { order: 2, championship: "Лига", name: "C — D", home: "C", away: "D", result: null, bookmaker: [35, 32, 33], pool: [34, 33, 33] },
        { order: 3, championship: "Лига", name: "E — F", home: "E", away: "F", result: "X", bookmaker: ["30", 35, 35], pool: [30, 35, 35] }
      ]
    }]
  });
  assert.equal(rows.length, 3);
  assert.equal(rows[0].drawStatus, "partial");
  assert.equal(rows[1].result, null);
  assert.equal(rows[2].book, null);
  assert.equal(JSON.stringify(api.counts(rows)), JSON.stringify({ "1": 1, X: 1, "2": 0 }));
});

test("global filters are isolated from the optional outcome filter", () => {
  const rows = [
    { date: "2026-10-01", draw: 1, league: "A", pos: 1, result: "1" },
    { date: "2026-10-01", draw: 1, league: "A", pos: 1, result: "X" },
    { date: "2026-10-02", draw: 2, league: "B", pos: 2, result: null }
  ];
  const filters = { from: "2026-10-01", to: "2026-10-01", draw: "1", league: "A", pos: "1", out: "X" };
  assert.equal(api.filterRows(rows, filters, true).length, 1);
  assert.equal(api.filterRows(rows, filters, false).length, 2);
});

test("market comparison includes unfinished matches and ignores only the outcome filter", () => {
  const rows = [
    { result: "1", book: [40, 30, 30], pool: [42, 28, 30] },
    { result: null, book: [35, 32, 33], pool: [34, 33, 33] },
    { result: "X", book: ["30", 35, 35], pool: [30, 35, 35] },
    { result: "2", book: [30, 30, 40], pool: null }
  ];
  const valid = api.validMarketRows(rows);
  assert.equal(valid.length, 2);
  assert.equal(valid.some(row => row.result === null), true);
});

test("team home/away outcomes and streaks are calculated in chronological order", () => {
  const rows = [
    { home: "Альфа", away: "Бета", result: "1", date: "2026-10-01", draw: 1, pos: 1 },
    { home: "Альфа", away: "Гамма", result: "1", date: "2026-10-02", draw: 2, pos: 1 },
    { home: "Дельта", away: "Альфа", result: "X", date: "2026-10-03", draw: 3, pos: 1 }
  ];
  const team = api.teamStats(rows, "альфа", 1)[0];
  assert.equal(team.n, 3);
  assert.equal(team.homeN, 2);
  assert.equal(team.awayN, 1);
  assert.equal(team.c.П, 2);
  assert.equal(team.c.Н, 1);
  assert.equal(team.h.П, 2);
  assert.equal(team.a.Н, 1);
  assert.equal(team.best, 2);
  assert.equal(team.current, "Н × 1");
});

test("group statistics count only known outcomes", () => {
  const rows = [
    { pos: 1, result: "1" },
    { pos: 1, result: null },
    { pos: 2, result: "X" }
  ];
  const groups = api.groups(rows, row => row.pos);
  assert.equal(groups.find(group => group.name === 1).n, 1);
  assert.equal(groups.find(group => group.name === 2).n, 1);
});


test("history screen exposes separate accessible archive, audit, testing and backup panels", () => {
  const html = fs.readFileSync("index.html", "utf8");
  for (const id of ["history-archive", "history-audit", "history-testing", "history-backup"]) {
    assert.match(html, new RegExp('id="' + id + '"'));
    assert.match(html, new RegExp('aria-controls="' + id + '"'));
  }
  assert.match(html, /function historyTab\(id,btn\)/);
});

test("JSON import asks before replacing browser data", () => {
  const html = fs.readFileSync("index.html", "utf8");
  const importStart = html.indexOf("function importData()");
  const importEnd = html.indexOf("function loadDrawFromHistory", importStart);
  const importCode = html.slice(importStart, importEnd);
  assert.match(importCode, /confirm\(/);
  assert.ok(importCode.indexOf("confirm(") < importCode.indexOf("matches=JSON.parse"));
});


test("primary form labels are explicitly associated with their inputs", () => {
  const html = fs.readFileSync("index.html", "utf8");
  for (const id of ["drawNo", "budget", "price", "count", "testMatch", "importFile"]) {
    assert.match(html, new RegExp('<label[^>]*for="' + id + '"'));
  }
});

test("large TotoBrief snapshot is not duplicated into localStorage", () => {
  const html = fs.readFileSync("index.html", "utf8");
  const persistStart = html.indexOf("function persist()");
  const persistEnd = html.indexOf("function tab(", persistStart);
  const persistCode = html.slice(persistStart, persistEnd);
  assert.match(persistCode, /storedDraws=data\.draws\.filter/);
  assert.match(persistCode, /includes\("totobrief"\)/);
  assert.match(persistCode, /localStorage\.setItem\("totolab",JSON\.stringify\(\{draws:storedDraws,matches\}\)\)/);
});

test("TotoBrief archive is loaded from the scheduled static snapshot and merged without dropping Pinnacle", () => {
  const html = fs.readFileSync("index.html", "utf8");
  assert.match(html, /fetch\("\.\/totobrief-data\.json\?ts="/);
  assert.match(html, /source:"TotoBrief fonbet-main"/);
  assert.match(html, /p:\[\]/);
  assert.match(html, /Array\.isArray\(previous\.matches\?\.\[i\]\?\.p\)/);
  assert.match(html, /Повторная загрузка не создаёт дубликаты/);
});

test("backup includes Super15 and restore validates all draws before replacing local data", () => {
  const html = fs.readFileSync("index.html", "utf8");
  const exportStart = html.indexOf("function exportData()");
  const importStart = html.indexOf("function importData()", exportStart);
  const importEnd = html.indexOf("function loadDrawFromHistory", importStart);
  const exportCode = html.slice(exportStart, importStart);
  const importCode = html.slice(importStart, importEnd);
  assert.match(exportCode, /super15Archive/);
  assert.match(exportCode, /version:2/);
  assert.match(importCode, /importedDraws\.some\(d=>!d\|\|!Array\.isArray\(d\.matches\)\|\|d\.matches\.length!==15\)/);
  assert.ok(importCode.indexOf("importedDraws.some") < importCode.indexOf("matches=JSON.parse"));
  assert.match(importCode, /persistSuper15\(\)/);
});

test("draw history table lists newest draw numbers first", () => {
  assert.match(source, /groups\(rs,r=>r\.draw\)\.sort\(\(a,b\)=>b\.name-a\.name\)/);
});

test("draw windows compare the latest 20 draws with the preceding 20 chronologically", () => {
  const rows = [];
  for (let draw = 1; draw <= 45; draw++) {
    rows.push({ draw, date: "2026-10-" + String(draw).padStart(2, "0"), pos: 1, result: draw % 3 === 0 ? "X" : draw % 2 ? "1" : "2" });
  }
  rows.push({ draw: 46, date: "2026-11-01", pos: 1, result: null });
  rows.push({ draw: 47, date: "2026-11-02", pos: 1, result: null });
  const windows = api.drawWindows(rows, 20);
  assert.equal(windows.latestDraws, 20);
  assert.equal(windows.previousDraws, 20);
  assert.equal(windows.latest.length, 20);
  assert.equal(windows.previous.length, 20);
  assert.equal(windows.latest[0].draw, 26);
  assert.equal(windows.latest[19].draw, 45);
  assert.equal(windows.previous[0].draw, 6);
  assert.equal(windows.previous[19].draw, 25);
});


test("draw windows support 20/50/100/200 and compare only complete previous windows", () => {
  const rows = [];
  for (let draw = 1; draw <= 74; draw++) {
    const date = "2026-10-" + String(draw).padStart(2, "0");
    rows.push({ draw, date, pos: 1, result: draw % 3 === 0 ? "X" : draw % 2 ? "1" : "2" });
    rows.push({ draw, date, pos: 2, result: null });
  }
  rows.push({ draw: 75, date: "2026-12-23", pos: 1, result: null });
  for (const size of [20, 50, 100, 200]) {
    const w = api.drawWindows(rows, size);
    assert.equal(w.availableDraws, 74);
    assert.equal(w.requestedDraws, size);
    assert.equal(w.latestDraws, Math.min(size, 74));
    assert.equal(w.latest.every(row => row.result), true);
    assert.equal(w.latest.some(row => row.draw === 75), false);
    if (74 >= size * 2) {
      assert.equal(w.previousDraws, size);
      assert.equal(w.previous.length > 0, true);
    } else {
      assert.equal(w.previousDraws, 0);
      assert.equal(w.previous.length, 0);
      assert.equal(w.previousLabel, "недостаточно данных");
    }
  }
});

test("partial matches are excluded individually while their draw remains in the selected window", () => {
  const rows = [
    { draw: 1, date: "2026-10-01", result: "1" },
    { draw: 1, date: "2026-10-01", result: null },
    { draw: 2, date: "2026-10-02", result: "X" },
    { draw: 3, date: "2026-10-03", result: null }
  ];
  const w = api.drawWindows(rows, 2);
  assert.equal(w.availableDraws, 2);
  assert.equal(w.latestDraws, 2);
  assert.equal(w.latest.length, 2);
  assert.equal(w.latest.some(row => row.result === null), false);
  assert.equal(w.previousDraws, 0);
});


test("draw windows exclude live and upcoming draws even when they already contain partial results", () => {
  const rows = [
    { draw: 1, date: "2026-10-01", drawStatus: "completed", result: "1" },
    { draw: 2, date: "2026-10-02", drawStatus: "partial", result: "X" },
    { draw: 3, date: "2026-10-03", drawStatus: "live", result: "2" },
    { draw: 4, date: "2026-10-04", drawStatus: "upcoming", result: "1" },
    { draw: 5, date: "2026-10-05", result: "2" }
  ];
  const w = api.drawWindows(rows, 20);
  assert.equal(w.availableDraws, 3);
  assert.equal(JSON.stringify(w.latest.map(row => row.draw)), JSON.stringify([1, 2, 5]));
  assert.equal(w.latest.some(row => row.drawStatus === "live" || row.drawStatus === "upcoming"), false);
});


test("current Super15 archive windows exclude upcoming draw 75 and retain only known outcomes", () => {
  const archive = JSON.parse(fs.readFileSync("super15-data.json", "utf8"));
  const rows = api.readRows(archive);
  const recent = api.drawWindows(rows, 20);
  const long = api.drawWindows(rows, 100);
  assert.equal(recent.availableDraws, 74);
  assert.equal(recent.latestDraws, 20);
  assert.equal(recent.previousDraws, 20);
  assert.equal(recent.latest[recent.latest.length - 1].draw, 74);
  assert.equal(recent.latest.every(row => row.result), true);
  assert.equal(recent.latest.some(row => row.draw === 75), false);
  assert.equal(long.latestDraws, 74);
  assert.equal(long.previousDraws, 0);
  assert.equal(long.previousLabel, "недостаточно данных");
});
