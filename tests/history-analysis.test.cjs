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
      matches: [
        { order: 1, championship: "Лига", name: "A — B", home: "A", away: "B", result: "1", bookmaker: [40, 30, 30], pool: [42, 28, 30] },
        { order: 2, championship: "Лига", name: "C — D", home: "C", away: "D", result: null, bookmaker: [35, 32, 33], pool: [34, 33, 33] },
        { order: 3, championship: "Лига", name: "E — F", home: "E", away: "F", result: "X", bookmaker: ["30", 35, 35], pool: [30, 35, 35] }
      ]
    }]
  });
  assert.equal(rows.length, 3);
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


test("history screen exposes archive and audit while model testing lives in its own section", () => {
  const html = fs.readFileSync("index.html", "utf8");
  for (const id of ["history-archive", "history-audit"]) {
    assert.match(html, new RegExp('id="' + id + '"'));
    assert.match(html, new RegExp('aria-controls="' + id + '"'));
  }
  assert.match(html, /id="stage7-backtest"/);
  assert.match(html, /Сравнение генераторов/);
  assert.doesNotMatch(html, /history-backup|history-testing/);
  assert.match(html, /function historyTab\(id,btn\)/);
});

test("manual JSON import and export are removed while local persistence remains", () => {
  const html = fs.readFileSync("index.html", "utf8");
  assert.doesNotMatch(html, /function importData\(|function exportData\(|importFile|Экспорт JSON|Импорт JSON/);
  assert.match(html, /function persist\(\)/);
  assert.match(html, /localStorage\.setItem\("totolab"/);
  assert.match(html, /function loadTotoBriefArchive\(/);
  assert.match(html, /function loadSuper15Archive\(/);
});


test("primary form labels are explicitly associated with their inputs", () => {
  const html = fs.readFileSync("index.html", "utf8");
  for (const id of ["drawNo", "budget", "price", "count", "testMatch"]) {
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

test("eleven-section navigation excludes provider dashboard and includes forecast archive and statistics", () => {
  const html = fs.readFileSync("index.html", "utf8");
  const navStart = html.indexOf('<nav aria-label="Основная навигация ТотоЛаб">');
  const navEnd = html.indexOf("</nav>", navStart);
  const nav = html.slice(navStart, navEnd);
  assert.equal((nav.match(/<button/g) || []).length, 11);
  for (const id of ["draw", "coupon", "analysis", "history", "forecasts", "forecast-statistics", "history-analysis", "stage7-backtest", "settings", "super15-diagnostics", "strategy-510"]) {
    assert.ok(nav.includes('aria-controls="' + id + '"'), "missing navigation target " + id);
    assert.ok(html.includes('id="' + id + '"'), "missing section " + id);
  }
  assert.doesNotMatch(html, /provider-data|provider-dashboard|provider-dashboard-root/);
  assert.doesNotMatch(html, /section-switch/);
  const historyStart = html.indexOf('<section id="history"');
  const historyEnd = html.indexOf('<section id="history-analysis"', historyStart);
  const history = html.slice(historyStart, historyEnd);
  assert.match(history, /history-archive/);
  assert.match(history, /history-audit/);
  assert.doesNotMatch(history, /history-testing/);
  const testingStart = html.indexOf('<section id="stage7-backtest"');
  const testingEnd = html.indexOf("</section>", testingStart);
  assert.match(html.slice(testingStart, testingEnd), /Сравнение генераторов/);
  const drawStart = html.indexOf('<section id="draw"');
  const drawEnd = html.indexOf('<section id="coupon"', drawStart);
  assert.match(html.slice(drawStart, drawEnd), /Обычный прогноз на 15 матчей/);
  assert.match(html, /function saveDraw\(/);
  assert.match(html, /function loadTotoBriefArchive\(/);
});
 
test("draw history table groups by stable draw identity", () => {
  assert.ok(source.includes("groups(rs,r=>r.drawKey)"));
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

test("Super15 browser import preserves ongoing live scores without marking results final", () => {
  const html = fs.readFileSync("index.html", "utf8");
  const loaderStart = html.indexOf("async function loadSuper15Archive()");
  const loaderEnd = html.indexOf("async function testSuper15Access()", loaderStart);
  const loader = html.slice(loaderStart, loaderEnd);
  assert.ok(loader.includes("score:m.score||m.liveScore||null"));
  assert.ok(loader.includes("liveScore:m.liveScore||null"));
  assert.ok(loader.includes("result:m.result||null"));
});


test("history windows exclude partial and live draws while accepting fully resolved draws",()=>{
 const archive={draws:[
  {number:1,date:"2026-01-01",status:"completed",matches:Array.from({length:15},(_,i)=>({order:i+1,result:i%3===0?"X":i%2?"1":"2"}))},
  {number:2,date:"2026-01-02",status:"partial",matches:Array.from({length:15},(_,i)=>({order:i+1,result:i<10?"1":null}))},
  {number:3,date:"2026-01-03",status:"upcoming",matches:Array.from({length:15},(_,i)=>({order:i+1,result:null}))}
 ]};
 const rows=api.readRows(archive), windows=api.drawWindows(rows,20);
 assert.equal(windows.availableDraws,1);
 assert.equal(Array.from(windows.latest,x=>x.draw).join(","),Array(15).fill(1).join(","));
});


test("manual draw saving requires a number and updates the existing draw instead of adding duplicate snapshots", () => {
  const html = fs.readFileSync("index.html", "utf8");
  const start = html.indexOf("function saveDraw()");
  const end = html.indexOf("\nfunction pick(", start);
  const code = html.slice(start, end);
  assert.ok(code.includes('if(!number)'));
  assert.ok(code.includes('findIndex'));
  assert.ok(code.includes('data.draws[existing]='));
  assert.ok(!code.includes('data.draws.push({'));
});

test("history groups repeated snapshots but preserves the underlying records", () => {
  const html = fs.readFileSync("index.html", "utf8");
  assert.ok(html.includes("const groups=new Map()"));
  assert.ok(html.includes("версий: "));
  assert.ok(html.includes("записей: "));
  assert.ok(html.includes("data.draws.forEach"));
});

test("TotoBrief archive supports stable draw IDs, 100-draw windows and team names parsed from match labels", () => {
  const archive = {
    source: "TotoBrief",
    draws: [
      { id: "tb-1", number: "12", date: "2026-01-01", status: "finished", matches: Array.from({length:15}, (_,i)=>({order:i+1,name:"Альфа — Бета",result:"1",bookmaker:[40,30,30],pool:[42,28,30]})) },
      { id: "tb-2", number: "12", date: "2026-01-02", status: "finished", matches: Array.from({length:15}, (_,i)=>({order:i+1,name:"Гамма — Дельта",result:"X",bookmaker:[30,40,30],pool:[31,39,30]})) },
      { id: "tb-3", number: "13", date: "2026-01-03", status: "active", matches: Array.from({length:15}, (_,i)=>({order:i+1,name:"Эпсилон — Дзета",result:null,bookmaker:[35,30,35],pool:[35,30,35]})) }
    ]
  };
  const rows = api.readRows(archive);
  assert.equal(new Set(rows.map(row=>row.drawKey)).size, 3);
  assert.equal(rows[0].home, "Альфа");
  assert.equal(rows[0].away, "Бета");
  assert.equal(api.drawWindows(rows, 100).availableDraws, 2);
  assert.equal(api.teamStats(rows, "альфа", 1)[0].homeN, 15);
});


test("history analysis uses both automatic archives with TotoBrief as the default source and busts browser cache", () => {
  const html = fs.readFileSync("index.html", "utf8");
    assert.ok(html.includes("history-analysis.js?v=20261229-1"));
  assert.match(source, /totobrief-data\.json/);
  assert.match(source, /super15-data\.json/);
  assert.match(source, /value="TotoBrief"/);
  assert.match(source, /windowSize=100/);
});

test("real TotoBrief snapshot provides a stable 100-completed-draw history window", () => {
  const archive = JSON.parse(fs.readFileSync("totobrief-data.json", "utf8"));
  const rows = api.readRows(archive);
  assert.ok(archive.draws.length >= 600);
  assert.equal(rows.length, archive.draws.length * 15);
  assert.equal(new Set(rows.map(row => row.drawKey)).size, archive.draws.length);
  assert.ok(rows.filter(row => row.result).length >= 9000);
  assert.ok(api.drawWindows(rows, 100).availableDraws >= 100);
});


test("completed draws open a dedicated result view inside History", () => {
  const html = fs.readFileSync("index.html", "utf8");
  assert.ok(html.includes('id="history-draw-detail"'));
  assert.ok(html.includes("btn.onclick=()=>openDrawResults(i)"));
  assert.ok(html.includes("function openDrawResults(index)"));
  assert.ok(html.includes("function backToHistoryArchive()"));
  assert.ok(html.includes("Результаты тиража №"));
  assert.ok(html.includes("Загрузить данные тиража в форму"));
});

test("generated forecasts are archived as immutable snapshots and can be compared with results", () => {
  const html = fs.readFileSync("index.html", "utf8");
  assert.ok(html.includes('aria-controls="forecasts"'));
  assert.ok(html.includes('id="forecastArchiveList"'));
  assert.ok(html.includes("TotoForecastArchive?.append(forecast"));
  assert.ok(html.includes("function openForecastArchiveRecord(id)"));
  assert.ok(html.includes("TotoForecastArchive.evaluate(record,draw)"));
  assert.ok(html.includes("migrateLegacy()"));
  const module = fs.readFileSync("forecast-archive.js", "utf8");
  assert.ok(module.includes('const KEY = "totolab_forecast_archive_v1"'));
  assert.ok(module.includes("entries: clone(forecast.entries)"));
});
