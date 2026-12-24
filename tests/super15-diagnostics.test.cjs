const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const source=fs.readFileSync("super15-diagnostics.js","utf8");
const sandbox={window:{},Intl,Date,Number,String,Array,Object,Map,Set};
vm.runInNewContext(source,sandbox,{filename:"super15-diagnostics.js"});
const api=sandbox.window.TotoSuper15Diagnostics;

test("walk-forward metrics stay hidden until corrected leakage policy is present",()=>{
 const stale={leakagePolicy:"Only earlier completed draws are used.",scope:{draws:75},backtest:{metrics:{bookmaker:{n:100}}}};
 assert.equal(api.isCorrectedWalkForward(stale),false);
 assert.equal(api.metricsAvailable(stale),false);
 const fixed={leakagePolicy:"Only earlier fully resolved 15-match draws update historical features. Partial/live/upcoming draws are excluded from training.",scope:{completedDraws:61},backtest:{metrics:{bookmaker:{n:100}}}};
 assert.equal(api.isCorrectedWalkForward(fixed),true);
 assert.equal(api.metricsAvailable(fixed),true);
});

test("predictive metrics remain unavailable when quote provenance is not verified",()=>{
 const data={leakagePolicy:"Only earlier fully resolved 15-match draws update historical features.",scope:{completedDraws:62},backtest:{metrics:{bookmaker:{n:0}}}};
 assert.equal(api.isCorrectedWalkForward(data),true);
 assert.equal(api.metricsAvailable(data),false);
 data.backtest.metrics.bookmaker.n=100;
 assert.equal(api.metricsAvailable(data),true);
});

test("HTML content is escaped before it is inserted into the diagnostics view",()=>{
 assert.equal(api.escapeHtml("<script>alert('x')</script>"),"&lt;script&gt;alert(&#39;x&#39;)&lt;/script&gt;");
});

test("diagnostics render descriptive sections and a warning for the current uncorrected artifact",()=>{
 const data={source:"Super15",sourceArchive:"super15-data.json",method:"walk_forward_draw_level",generatedAt:"2026-12-23T00:00:00Z",scope:{draws:75,featureRows:1125,evaluatedMatches:1094},leakagePolicy:"Only earlier completed draws are used.",bookmakerCalibrationAnalysis:{sampleSize:10,classProbabilityBins:{}},drawCalibrationResearch:{allMatches:{matches:10,observedDrawPct:30,meanBookmakerXPct:28,differencePp:2},bookmakerXProbabilityBands:{}},positionDescriptiveAnalysis:{positions:{}},features:[],backtest:{metrics:{bookmaker:{n:10}}}};
 const html=api.render(data);
 assert.match(html,/Диагностика Super15/);
 assert.match(html,/Важное ограничение методики/);
 assert.match(html,/Сравнение моделей — временно закрыто/);
 assert.doesNotMatch(html,/Walk-forward: сравнение моделей/);
});

test("feature explorer escapes archived team and league names",()=>{
 const data={source:"Super15",scope:{},leakagePolicy:"",features:[{drawNumber:1,matchOrder:1,match:"<img src=x>",league:"<script>",teamHistory:{home:{recent5:[]},away:{recent5:[]}}}]};
 const html=api.render(data,1,1);
 assert.match(html,/&lt;img src=x&gt;/);
 assert.match(html,/&lt;script&gt;/);
 assert.doesNotMatch(html,/<script>/);
});

test("probability audit UI displays source coverage and warns about unverified timestamps",()=>{
 const audit={
  sources:{super15:{matches:15,bookmaker:{valid:15,missing:0,invalid:0},pool:{valid:14,missing:1,invalid:0},pinnacle:{valid:0,missing:15,invalid:0}}},
  outcomeFrequencies:{super15:{matches:15,counts:{"1":6,"X":4,"2":5},frequencyPct:{"1":40,"X":26.7,"2":33.3}}},
  sourceComparison:{bookmaker_vs_pool:{comparableRows:14,scoredComparableRows:14,warning:"Pool timestamps unverified",metrics:{bookmaker:{n:14,brier:.6,logLoss:1.1,top1AccuracyPct:40},pool:{n:14,brier:.7,logLoss:1.2,top1AccuracyPct:35}}}},
  preMatchProvenance:{"super15.bookmaker.unverified":15}
 };
 const html=api.renderProbabilityAudit(audit);
 assert.match(html,/Математика вероятностей 1 \/ X \/ 2/);
 assert.match(html,/Pinnacle/);
 assert.match(html,/Pool timestamps unverified/);
 assert.match(html,/явная временная метка/);
});
