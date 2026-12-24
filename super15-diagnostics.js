/* Read-only diagnostics for the Super15 research artifact. */
(function(){
"use strict";
const $=(s,r=document)=>r.querySelector(s);
const esc=v=>String(v==null?"":v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=(v,d=1)=>Number.isFinite(Number(v))?Number(v).toFixed(d):"—";
const pct=v=>Number.isFinite(Number(v))?fmt(Number(v),1)+"%":"—";
const count=v=>new Intl.NumberFormat("ru-RU").format(Number(v)||0);
const countOrDash=v=>v===null||v===undefined||v===""?"—":count(v);
const SIGNS=["1","X","2"];
function isCorrectedWalkForward(data){
 const policy=String(data?.leakagePolicy||"").toLowerCase();
 return policy.includes("only earlier fully resolved 15-match draws update historical features")&&Number.isFinite(Number(data?.scope?.completedDraws));
}
function metricsAvailable(data){
 if(!isCorrectedWalkForward(data)||!data?.backtest?.metrics)return false;
 return Object.values(data.backtest.metrics).some(metric=>Number(metric?.n)>0);
}
function table(headers,rows){
 const body=rows||'<tr><td colspan="'+headers.length+'" class="s15d-empty">Нет данных</td></tr>';
 const labeled=body.replace(/<tr>([\s\S]*?)<\/tr>/g,(row,inner)=>{let i=0;const cells=inner.replace(/<td([^>]*)>/g,(_,attrs)=>'<td data-label="'+esc(headers[i++]||"")+'"'+attrs+'>');return "<tr>"+cells+"</tr>";});
 return '<div class="s15d-tablewrap"><table><thead><tr>'+headers.map(h=>"<th>"+esc(h)+"</th>").join("")+"</tr></thead><tbody>"+labeled+"</tbody></table></div>";
}
function stat(label,value,note=""){return '<article class="s15d-stat"><span>'+esc(label)+'</span><strong>'+esc(value)+'</strong><small>'+esc(note)+'</small></article>';}
function bandRows(obj){
 return Object.entries(obj||{}).map(([name,v])=>'<tr><td>'+esc(name.replaceAll("_"," "))+'</td><td>'+count(v.matches??v.n)+'</td><td>'+pct(v.observedDrawPct)+'</td><td>'+pct(v.meanBookmakerXPct)+'</td><td>'+(Number.isFinite(v.differencePp)?(v.differencePp>0?"+":"")+fmt(v.differencePp)+" п.п.":"—")+'</td><td>'+esc((v.differenceWilson95Pp||[]).length===2?fmt(v.differenceWilson95Pp[0])+"…"+fmt(v.differenceWilson95Pp[1])+" п.п.":"—")+'</td></tr>').join("");
}
function renderCalibration(data){
 const c=data.bookmakerCalibrationAnalysis||{}, bins=c.classProbabilityBins||{};
 const rows=SIGNS.flatMap(sign=>Object.entries(bins[sign]||{}).map(([band,v])=>'<tr><td>'+sign+'</td><td>'+esc(band.replaceAll("_"," "))+'</td><td>'+count(v.n)+'</td><td>'+pct(v.meanPredictedPct)+'</td><td>'+pct(v.observedPct)+'</td></tr>')).join("");
 return '<section class="s15d-panel"><h3>Калибровка букмекера</h3><p>'+esc(c.warning||"Описательная проверка вероятностей.")+'</p><div class="s15d-stats">'+stat("Матчей в калибровке",count(c.sampleSize))+'</div>'+table(["Исход","Диапазон вероятности","Матчей","Средняя оценка БК","Фактическая частота"],rows)+'</section>';
}
function renderPositions(data){
 const p=data.positionDescriptiveAnalysis||{}, positions=p.positions||{};
 const rows=Object.entries(positions).sort((a,b)=>Number(a[0])-Number(b[0])).map(([pos,v])=>'<tr><td>'+pos+'</td><td>'+count(v.all?.n)+'</td><td>'+pct(v.all?.top1AccuracyPct)+'</td><td>'+fmt(v.all?.brier,3)+'</td><td>'+pct(v.earlier?.top1AccuracyPct)+'</td><td>'+pct(v.later?.top1AccuracyPct)+'</td><td>'+fmt((v.later?.top1AccuracyPct??0)-(v.earlier?.top1AccuracyPct??0))+' п.п.</td></tr>').join("");
 return '<section class="s15d-panel"><h3>Позиции 1–15</h3><p>'+esc(p.warning||"Описательная статистика; малые выборки требуют осторожности.")+' Разделение периодов: '+esc(p.splitDate||"—")+'.</p>'+table(["Позиция","n","Точность топ-выбора","Brier","Ранний период","Поздний период","Разница"],rows)+'</section>';
}
function renderLeagues(data){
 const list=data.drawCalibrationResearch?.leaguesMin25Matches||[];
 const rows=list.map(v=>'<tr><td>'+esc(v.league)+'</td><td>'+count(v.matches)+'</td><td>'+pct(v.observedDrawPct)+'</td><td>'+pct(v.meanBookmakerXPct)+'</td><td>'+(v.differencePp>0?"+":"")+fmt(v.differencePp)+' п.п.</td><td>'+fmt(v.differenceWilson95Pp?.[0])+'…'+fmt(v.differenceWilson95Pp?.[1])+' п.п.</td></tr>').join("");
 return '<section class="s15d-panel"><h3>Ничьи по лигам</h3><p>Показаны лиги минимум с 25 матчами. Интервал для разницы помогает оценить неопределённость; это не рейтинг для автоматического выбора.</p>'+table(["Лига","Матчей","Факт X","Средняя X БК","Разница","95% интервал разницы"],rows)+'</section>';
}
function renderDrawResearch(data){
 const r=data.drawCalibrationResearch||{}, hold=r.walkForwardHoldout||{}, train=hold.selectedOnTraining||{}, test=hold.untouchedTest||{};
 const training=(hold.trainingCandidates||[]).map(v=>'<tr><td>'+esc(v.band)+'</td><td>'+count(v.matches)+'</td><td>'+pct(v.observedDrawPct)+'</td><td>'+pct(v.meanBookmakerXPct)+'</td><td>'+(v.differencePp>0?"+":"")+fmt(v.differencePp)+' п.п.</td></tr>').join("");
 const testHtml='<div class="s15d-callout"><strong>Временная проверка без подбора на тесте</strong><p>Обучающий диапазон: '+esc(train.band||"—")+' · n='+count(train.matches)+' · разница '+fmt(train.differencePp)+' п.п.</p><p>Неприкосновенный тест '+esc(test.from||"")+" — "+esc(test.to||"")+': n='+count(test.matches)+', фактическая X '+pct(test.observedDrawPct)+', средняя X БК '+pct(test.meanBookmakerXPct)+', разница '+(test.differencePp>0?"+":"")+fmt(test.differencePp)+' п.п.</p><p>95% интервал разницы: '+fmt(test.differenceWilson95Pp?.[0])+'…'+fmt(test.differenceWilson95Pp?.[1])+' п.п. Если интервал включает ноль, устойчивое преимущество не подтверждено.</p></div>';
 return '<section class="s15d-panel"><h3>Диапазоны вероятности ничьей</h3><p>'+esc(r.warning||"Описательное исследование вероятностей ничьей.")+'</p>'+table(["Диапазон X БК","Матчей","Факт X","Средняя X БК","Разница","95% интервал разницы"],bandRows(r.bookmakerXProbabilityBands))+testHtml+'<details><summary>Как выбирался диапазон на обучающей части</summary>'+table(["Диапазон","Матчей","Факт X","Средняя X БК","Разница"],training)+'</details></section>';
}
function renderProbabilityAudit(audit){
 if(!audit||!audit.sources)return "";
 const sourceRows=Object.entries(audit.sources).map(([name,v])=>{
  const b=v.bookmaker||{},p=v.pool||{},pin=v.pinnacle||{};
  return '<tr><td>'+esc(name)+'</td><td>'+count(v.matches)+'</td><td>'+count(b.valid)+' / '+count(b.missing)+' / '+count(b.invalid)+'</td><td>'+count(p.valid)+' / '+count(p.missing)+' / '+count(p.invalid)+'</td><td>'+count(pin.valid)+' / '+count(pin.missing)+' / '+count(pin.invalid)+'</td></tr>';
 }).join("");
 const frequencyRows=Object.entries(audit.outcomeFrequencies||{}).map(([name,v])=>'<tr><td>'+esc(name)+'</td><td>'+count(v.matches)+'</td>'+SIGNS.map(s=>'<td>'+count(v.counts?.[s])+' · '+pct(v.frequencyPct?.[s])+'</td>').join("")+'</tr>').join("");
 const comp=audit.sourceComparison?.bookmaker_vs_pool||{}, metrics=comp.metrics||{};
 const comparisonRows=["bookmaker","pool"].map(k=>{const m=metrics[k]||{};return '<tr><td>'+esc(k)+'</td><td>'+count(m.n)+'</td><td>'+fmt(m.brier,4)+'</td><td>'+fmt(m.logLoss,4)+'</td><td>'+pct(m.top1AccuracyPct)+'</td></tr>';}).join("");
 const byArchiveRows=Object.entries(comp.byArchive||{}).map(([archive,v])=>["bookmaker","pool"].map(k=>{const m=v.metrics?.[k]||{};return '<tr><td>'+esc(archive)+'</td><td>'+esc(k)+'</td><td>'+count(m.n)+'</td><td>'+fmt(m.brier,4)+'</td><td>'+fmt(m.logLoss,4)+'</td><td>'+pct(m.top1AccuracyPct)+'</td></tr>';}).join("")).join("");
 const provenance=Object.entries(audit.preMatchProvenance||{}).map(([k,v])=>'<tr><td>'+esc(k)+'</td><td>'+count(v)+'</td></tr>').join("");
 return '<section class="s15d-panel"><h3>Математика вероятностей 1 / X / 2</h3><p>Проверка источников и качества котировок. Валидные тройки нормализуются пропорционально до 100%; исходные значения архива не переписываются.</p>'+table(["Архив","Матчей","БК валид./нет/ошибка","Pool валид./нет/ошибка","Pinnacle валид./нет/ошибка"],sourceRows)+'<h4>Частота фактических исходов</h4>'+table(["Архив","Матчей с исходом","1","X","2"],frequencyRows)+'<h4>Сравнение Bookmaker и Pool на совпадающих строках</h4>'+table(["Архив","Источник","n","Brier ↓","LogLoss ↓","Top-1 ↑"],byArchiveRows||comparisonRows)+'<p>'+esc(comp.warning||"Pool без подтверждённой временной метки остаётся описательным.")+'</p><h4>Происхождение котировок</h4>'+table(["Архив / рынок / статус","Матчей"],provenance)+'<div class="s15d-warning"><strong>Ограничение предматчевых данных.</strong><p>Только явная временная метка котировки, строго более ранняя времени начала матча, подтверждает предматчевой статус. Текущие архивы таких меток не содержат. Pinnacle отсутствует и не заменяется другими источниками.</p></div></section>';
}
function renderBacktest(data){
 if(!metricsAvailable(data)){
  const descriptive=data.backtest?.archiveDescriptiveMetrics||{};
  const rows=Object.entries(descriptive).map(([name,v])=>'<tr><td>'+esc(name)+'</td><td>'+count(v.n)+'</td><td>'+fmt(v.brier,4)+'</td><td>'+fmt(v.logloss,4)+'</td><td>'+pct(v.top1AccuracyPct)+'</td></tr>').join("");
  return '<section class="s15d-panel"><h3>Сравнение моделей — временно закрыто</h3><div class="s15d-warning"><strong>Предматчевый backtest пока недоступен.</strong><p>В архивах нет явных временных меток фиксации букмекерских котировок до начала матчей. Поэтому эти котировки не допускаются в предматчевое обучение, калибровку или backtest. Это не ошибка расчёта, а защита от использования послематчевых данных.</p></div><h4>Архивная оценка (только описательно)</h4>'+table(["Вариант","Матчей","Brier ↓","LogLoss ↓","Top-1 ↑"],rows)+'<p>'+esc(data.backtest?.note||"")+'</p></section>';
 }
 const m=data.backtest.metrics||{}, rows=Object.entries(m).map(([name,v])=>'<tr><td>'+esc(name)+'</td><td>'+count(v.n)+'</td><td>'+fmt(v.brier,4)+'</td><td>'+fmt(v.logloss,4)+'</td><td>'+pct(v.top1AccuracyPct)+'</td></tr>').join("");
 return '<section class="s15d-panel"><h3>Walk-forward: сравнение моделей</h3><p>Предматчевых котировок с подтверждённой временной меткой: '+count(data.backtest.preMatchVerifiedMatches)+'. Метрики остаются исследовательскими и не меняют генератор.</p>'+table(["Вариант","Матчей","Brier ↓","LogLoss ↓","Точность top-1 ↑"],rows)+'<p>'+esc(data.backtest.note||"")+'</p></section>';
}
function renderFeature(data,drawNo,posNo){
 const features=Array.isArray(data.features)?data.features:[];
 const draws=[...new Set(features.map(x=>String(x.drawNumber)))].sort((a,b)=>Number(a)-Number(b));
 const selectedDraw=drawNo&&draws.includes(String(drawNo))?String(drawNo):draws[draws.length-1]||"";
 const rows=features.filter(x=>String(x.drawNumber)===selectedDraw).sort((a,b)=>Number(a.matchOrder)-Number(b.matchOrder));
 const positions=rows.map(x=>Number(x.matchOrder));
 const selectedPos=positions.includes(Number(posNo))?Number(posNo):positions[0];
 const opts=draws.map(x=>'<option value="'+esc(x)+'"'+(x===selectedDraw?" selected":"")+'>№ '+esc(x)+'</option>').join("");
 const posOpts=positions.map(x=>'<option value="'+x+'"'+(x===selectedPos?" selected":"")+'>Матч '+x+'</option>').join("");
 const f=rows.find(x=>Number(x.matchOrder)===selectedPos);
 if(!f)return '<section class="s15d-panel"><h3>Разбор признаков матча</h3><p>В артефакте пока нет строк признаков.</p></section>';
 const probs=a=>Array.isArray(a)?a.map((v,i)=>SIGNS[i]+" "+pct(Number(v)*100)).join(" · "):"—";
 const countsText=c=>SIGNS.map(s=>s+" "+count(c?.[s])).join(" · ");
 const t=f.teamHistory||{}, ph=f.positionHistory||{}, lh=f.leagueHistory||{};
 return '<section class="s15d-panel"><h3>Разбор признаков матча</h3><p>Просмотр сохранённых исследовательских признаков. Это не готовый прогноз и не корректировка вероятностей.</p><div class="s15d-feature-controls"><label>Тираж<select data-fdraw>'+opts+'</select></label><label>Матч<select data-fpos>'+posOpts+'</select></label></div><h4>№ '+esc(f.drawNumber)+' · '+esc(f.match||"Матч "+f.matchOrder)+'</h4><div class="s15d-feature-grid">'+stat("Дата",f.drawDate||"—")+stat("Лига",f.league||"—")+stat("Фактический исход",f.actual||"—")+stat("Букмекер · "+(f.quoteProvenance?.bookmaker==="verified_pre_match"?"предматчевые":"время фиксации не подтверждено"),probs(f.bookmaker))+stat("Pool (только описательно)",probs(f.pool))+stat("История до матча",count(f.historyAvailableBeforeDraw?.completedDraws)+" завершённых тиражей","Предыдущих матчей: "+count(f.historyAvailableBeforeDraw?.priorMatches))+stat("Позиция: выборка",count(ph.n),countsText(ph.counts))+stat("Лига: выборка",count(lh.n),countsText(lh.counts))+stat("Команда дома: матчи",count(t.home?.matches),countsText(t.home?.counts))+stat("Команда в гостях: матчи",count(t.away?.matches),countsText(t.away?.counts))+'</div><p><strong>Флаги:</strong> '+esc((f.flags||[]).join(", ")||"нет")+'</p><p><strong>Последние результаты команд:</strong> дома '+esc((t.home?.recent5||[]).join(" · ")||"нет истории")+'; в гостях '+esc((t.away?.recent5||[]).join(" · ")||"нет истории")+'</p></section>';
}
function render(data,drawNo,posNo,audit){
 const scope=data.scope||{}, corrected=isCorrectedWalkForward(data);
 const generated=data.generatedAt?new Date(data.generatedAt).toLocaleString("ru-RU"):"не указано";
 const warning=corrected?'<div class="s15d-ok"><strong>Walk-forward методика обновлена.</strong> В обучающую историю входят только полностью завершённые тиражи.</div>':'<div class="s15d-warning"><strong>Важное ограничение методики.</strong> Артефакт ещё не подтверждает исключение частичных тиражей из walk-forward обучения. Описательные разделы можно изучать, но backtest и признаки нельзя использовать для настройки прогнозов.</div>';
 const meta='<div class="s15d-stats">'+stat("Тиражей в архиве",count(scope.draws))+stat("Завершённых тиражей",countOrDash(scope.completedDraws))+stat("Частичных тиражей",countOrDash(scope.partialDraws))+stat("Строк признаков",count(scope.featureRows))+stat("Матчей с результатом",count(scope.evaluatedMatches))+stat("Сборка",generated)+'</div>';
 const all=data.drawCalibrationResearch?.allMatches||{};
 const drawSummary='<section class="s15d-panel"><h3>Общая картина ничьих</h3><div class="s15d-stats">'+stat("Матчей",count(all.matches))+stat("Фактическая доля X",pct(all.observedDrawPct))+stat("Средняя X букмекера",pct(all.meanBookmakerXPct))+stat("Разница",((all.differencePp>0?"+":"")+fmt(all.differencePp)+" п.п."))+'</div></section>';
 const pool=data.poolDescriptiveAnalysis?.allMatches||{};
 const poolNote='<section class="s15d-panel"><h3>Pool — отдельный источник</h3><p>Временные метки фиксации Pool до начала матча не подтверждены. Поэтому эти данные доступны только для описательного сравнения и исключены из прогнозных выводов.</p><div class="s15d-stats">'+stat("Сравнимых матчей",count(pool.n))+stat("Top-1 БК",pct(pool.bookmakerTop1Pct))+stat("Top-1 Pool",pct(pool.poolTop1Pct))+stat("Brier БК / Pool",fmt(pool.bookmakerBrier,3)+" / "+fmt(pool.poolBrier,3))+'</div></section>';
 return '<div class="s15d-shell"><header class="s15d-head"><div><small>ТОТОЛАБ · ИССЛЕДОВАНИЕ</small><h2>Диагностика Super15</h2><p>Исследовательские показатели архива. Раздел ничего не меняет в купоне и генераторе.</p></div><button type="button" data-refresh>Обновить</button></header><div class="s15d-status">Файл аналитики: '+esc(data.sourceArchive||"super15-analytics.json")+' · '+esc(data.method||"")+'</div>'+warning+meta+drawSummary+renderCalibration(data)+renderDrawResearch(data)+renderPositions(data)+renderLeagues(data)+poolNote+renderProbabilityAudit(audit)+renderBacktest(data)+renderFeature(data,drawNo,posNo)+'<footer>Статистика описывает архивную выборку. Ни один сигнал не становится правилом прогноза без отдельной временной проверки на новых данных.</footer></div>';
}
function mount(id){
 const root=document.getElementById(id);if(!root)throw Error("Не найден контейнер "+id);
 let payload=null,drawNo="",posNo="";
 async function load(){
  const status=$(".s15d-status",root);if(status)status.textContent="Загружаю super15-analytics.json…";
  try{
   const response=await fetch("./super15-analytics.json?diag="+Date.now(),{cache:"no-store"});
   if(!response.ok)throw Error("HTTP "+response.status);
   payload=await response.json();
   if(payload.source!=="Super15"||!payload.scope||!Array.isArray(payload.features))throw Error("Структура аналитики не прошла проверку.");
   let probabilityAudit=null;
   try{
    const auditResponse=await fetch("./probability-audit.json?diag="+Date.now(),{cache:"no-store"});
    if(auditResponse.ok)probabilityAudit=await auditResponse.json();
   }catch(_){}
   root.innerHTML=render(payload,drawNo,posNo,probabilityAudit);
   const d=$("[data-fdraw]",root),p=$("[data-fpos]",root);
   if(d)drawNo=d.value;if(p)posNo=p.value;
  }catch(e){root.innerHTML='<div class="s15d-shell"><h2>Диагностика Super15</h2><div class="s15d-warning">Не удалось загрузить аналитический архив: '+esc(e.message||e)+'</div><button data-refresh>Повторить загрузку</button></div>';}
 }
 root.addEventListener("click",e=>{if(e.target.closest("[data-refresh]"))load()});
 root.addEventListener("change",e=>{if(e.target.matches("[data-fdraw]")){drawNo=e.target.value;posNo="";root.innerHTML=render(payload,drawNo,posNo)}if(e.target.matches("[data-fpos]")){posNo=e.target.value;root.innerHTML=render(payload,drawNo,posNo)}});
 load();
 return {refresh:load,getData:()=>payload};
}
window.TotoSuper15Diagnostics={mount,isCorrectedWalkForward,metricsAvailable,render,renderProbabilityAudit,escapeHtml:esc};
})();