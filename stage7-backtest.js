// Stage 7: strict chronological historical backtest. Research only; never places bets.
(function(root,factory){
  const api=factory();
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  if(root)root.TotoStage7Backtest=api;
})(typeof window!=="undefined"?window:globalThis,function(){
"use strict";
const SIGNS=["1","X","2"];
const MODES=["random","market","favorite","calibrated","diverse"];
const LABELS={random:"Равномерный случайный",market:"Рыночные вероятности",favorite:"Усиление фаворитов",calibrated:"Историческая калибровка",diverse:"Калибровка + разнообразие"};
function dateKey(value){
 if(typeof value!=="string")return null;
 const match=value.match(/^(\d{4}-\d{2}-\d{2})(?:$|T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$)/);
 return match&&Number.isFinite(Date.parse(value))?match[1]:null;
}
function normalize(values){
 if(!Array.isArray(values)||values.length!==3)return null;
 const v=values.map(Number),sum=v.reduce((a,b)=>a+b,0);
 if(v.some(x=>!Number.isFinite(x)||x<0||x>100)||sum<90||sum>110)return null;
 return v.map(x=>x/sum);
}
function outcome(value){return SIGNS.indexOf(String(value??"").trim().toUpperCase().replace("Х","X"));}
function market(match){
 const bookmaker=normalize(match?.b??match?.bookmaker);
 const pinnacle=normalize(match?.p??match?.pinnacle);
 return bookmaker&&pinnacle?bookmaker.map((v,i)=>(v+pinnacle[i])/2):bookmaker||pinnacle;
}
function normalizeDraws(input,source){
 const rows=Array.isArray(input)?input:[];
 const filtered=source?rows.filter(d=>!d?.source||String(d.source).toLowerCase().includes(String(source).toLowerCase())):rows;
 const normalized=filtered.map(draw=>{
  const date=dateKey(draw?.date);
  const matches=Array.isArray(draw?.matches)?draw.matches:[];
  return {id:draw?.id??null,number:draw?.number??null,date,rawDate:draw?.date??null,matches:matches.map(m=>({b:m?.b??m?.bookmaker,p:m?.p??m?.pinnacle,result:m?.result}))};
 }).filter(d=>d.date&&d.matches.length===15&&d.matches.every(m=>market(m)&&outcome(m.result)>=0));
 normalized.sort((a,b)=>a.date.localeCompare(b.date)||String(a.rawDate).localeCompare(String(b.rawDate))||Number(a.number||0)-Number(b.number||0)||String(a.id||"").localeCompare(String(b.id||"")));
 return normalized;
}
function priorHistory(draws,target){
 const targetDate=dateKey(target?.rawDate??target?.date);
 if(!targetDate)return [];
 return draws.filter(d=>d.date<targetDate);
}
function calibration(prior){
 const observed=[0,0,0],expected=[0,0,0];let n=0;
 for(const draw of prior)for(const match of draw.matches){
  const p=market(match),y=outcome(match.result);
  if(!p||y<0)continue;
  observed[y]++;p.forEach((v,i)=>expected[i]+=v);n++;
 }
 return {n,factors:observed.map((v,i)=>(v+50)/(expected[i]+50))};
}
function rng(seed){
 let a=seed>>>0;
 return ()=>{a=(a+0x6D2B79F5)|0;let t=Math.imul(a^(a>>>15),1|a);t=(t+Math.imul(t^(t>>>7),61|t))^t;return ((t^(t>>>14))>>>0)/4294967296;};
}
function buildColumns(matches,count,mode,factors,random){
 const probabilities=matches.map(m=>market(m));
 if(probabilities.length!==15||probabilities.some(p=>!p))throw new Error("Для теста нужны валидные вероятности всех 15 матчей.");
 const seen=new Set(),columns=[],usage=matches.map(()=>[0,0,0]);let attempts=0;
 while(columns.length<count&&attempts++<10000){
  const column=probabilities.map((p,i)=>{
   let weights=p.slice();
   if(mode==="random")weights=[1,1,1];
   if(mode==="favorite")weights=weights.map(v=>v**3);
   if(mode==="calibrated"||mode==="diverse")weights=weights.map((v,j)=>v*factors[j]);
   if(mode==="diverse")weights=weights.map((v,j)=>v/(1+0.9*usage[i][j]/Math.max(1,columns.length)));
   const sum=weights.reduce((a,b)=>a+b,0);let r=random()*sum;
   for(let j=0;j<3;j++){r-=weights[j];if(r<0)return j;}
   return 2;
  });
  const key=column.join("");
  if(seen.has(key))continue;
  seen.add(key);columns.push(column);column.forEach((v,i)=>usage[i][v]++);
 }
 return columns;
}
function evaluateWindow(draws,windowSize,options={}){
 const repeats=Math.max(1,Math.floor(Number(options.repeats)||20));
 const columnsPerSet=Math.max(1,Math.floor(Number(options.columnsPerSet)||20));
 const price=Number(options.columnPrice)||50;
 const minHistory=Math.max(1,Math.floor(Number(options.minHistory)||30));
 const split=Math.floor(draws.length*0.8);
 let targets,label;
 if(windowSize==="80/20"){targets=draws.slice(split);label="80/20";}
 else if(windowSize==="all"){targets=draws.filter(draw=>priorHistory(draws,draw).length>=minHistory);label="Вся доступная история";}
 else{
  const size=Number(windowSize);
  if(!Number.isInteger(size)||size<=0)throw new Error("Некорректный размер тестового окна.");
  if(draws.length<size)return {ok:false,reason:"insufficient_draws",availableDraws:draws.length,requestedDraws:size,label:"Последние "+size};
  targets=draws.slice(-size);label="Последние "+size;
 }
 const totals=MODES.map(()=>({hits:0,columns:0,maxHits:0,tenPlus:0,sets:0,minPrior:Infinity,maxPrior:0}));
 let skippedTargets=0;
 for(const target of targets){
  const prior=priorHistory(draws,target);
  if(prior.length<minHistory){skippedTargets++;continue;}
  const calibrated=calibration(prior);
  const targetIndex=draws.indexOf(target);
  for(let modeIndex=0;modeIndex<MODES.length;modeIndex++){
   const mode=MODES[modeIndex],total=totals[modeIndex];
   for(let repeat=0;repeat<repeats;repeat++){
    const columns=buildColumns(target.matches,columnsPerSet,mode,calibrated.factors,rng((targetIndex+1)*1000003+(repeat+1)*9176));
    let max=0;
    for(const column of columns){
     const hits=column.reduce((sum,value,index)=>sum+(value===outcome(target.matches[index].result)?1:0),0);
     total.hits+=hits;total.columns++;if(hits>max)max=hits;
    }
    total.maxHits+=max;total.tenPlus+=max>=10?1:0;total.sets++;
    total.minPrior=Math.min(total.minPrior,prior.length);total.maxPrior=Math.max(total.maxPrior,prior.length);
   }
  }
 }
 const scored=targets.length-skippedTargets;
 return {
  ok:true,label,availableDraws:draws.length,train80Draws:split,targetDraws:targets.length,scoredDraws:scored,skippedTargets,
  firstTargetDate:targets[0]?.date??null,lastTargetDate:targets.at(-1)?.date??null,
  repeats,columnsPerSet,columnPrice:price,costPerSet:columnsPerSet*price,
  strategies:totals.map((t,i)=>({key:MODES[i],label:LABELS[MODES[i]],avgHitsPerColumn:t.columns?t.hits/t.columns:null,avgMaxHitsPerSet:t.sets?t.maxHits/t.sets:null,tenPlusPct:t.sets?100*t.tenPlus/t.sets:null,virtualSets:t.sets,virtualCost:t.sets*columnsPerSet*price,minPriorDraws:t.minPrior===Infinity?0:t.minPrior,maxPriorDraws:t.maxPrior}))
 };
}
function run(totoBriefRows,super15Rows,options={}){
 const brief=normalizeDraws(totoBriefRows,options.totoBriefSource||"TotoBrief");
 const super15=normalizeDraws(super15Rows,options.super15Source||"Super15");
 return {
  rules:{sameCalendarDayExcluded:true,minimumHistory:options.minHistory||30,columnsPerSet:options.columnsPerSet||20,columnPrice:options.columnPrice||50,repeats:options.repeats||20,quoteSource:"Bookmaker and Pinnacle only; Pool is not substituted or blended.",payoutsCalculated:false},
  totoBrief:{completeDraws:brief.length,fullHistory:evaluateWindow(brief,"all",options),walkForward80:evaluateWindow(brief,"80/20",options),last100:evaluateWindow(brief,100,options),last200:evaluateWindow(brief,200,options)},
  super15:{completeDraws:super15.length,fullHistory:evaluateWindow(super15,"all",options),walkForward80:evaluateWindow(super15,"80/20",options),last100:evaluateWindow(super15,100,options),last200:evaluateWindow(super15,200,options)}
 };
}

function escapeHtml(value){return String(value??"").replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));}
function renderWindow(source,label,result){
 if(!result.ok)return '<section class="panel"><h4>'+escapeHtml(source)+' — '+escapeHtml(label)+'</h4><p>Недостаточно данных: доступно '+result.availableDraws+' полных тиражей, требуется '+result.requestedDraws+'.</p></section>';
 if(!result.scoredDraws)return '<section class="panel"><h4>'+escapeHtml(source)+' — '+escapeHtml(label)+'</h4><p>Пока нет тестовых тиражей с достаточной предшествующей историей.</p></section>';
 const number=value=>Number.isFinite(value)?value.toFixed(3):"—";
 const rows=result.strategies.map(s=>'<tr><td>'+escapeHtml(s.label)+'</td><td>'+number(s.avgHitsPerColumn)+'/15</td><td>'+number(s.avgMaxHitsPerSet)+'/20</td><td>'+number(s.tenPlusPct)+'%</td></tr>').join("");
 return '<section class="panel"><h4>'+escapeHtml(source)+' — '+escapeHtml(label)+'</h4><p>Проверено тиражей: <b>'+result.scoredDraws+'</b> из '+result.targetDraws+' · даты '+escapeHtml(result.firstTargetDate||"—")+' — '+escapeHtml(result.lastTargetDate||"—")+'.</p><p>История перед тестом: '+result.strategies[0].minPriorDraws+'–'+result.strategies[0].maxPriorDraws+' более ранних тиражей. Один набор: '+result.columnsPerSet+' × '+result.columnPrice+' ₽ = <b>'+result.costPerSet+' ₽</b>. Повторов на тираж: '+result.repeats+'.</p><div style="overflow-x:auto"><table><thead><tr><th>Стратегия</th><th>Попаданий на колонку</th><th>Средний максимум набора</th><th>Наборы с 10+ попаданиями</th></tr></thead><tbody>'+rows+'</tbody></table></div><small class="muted">Виртуальных наборов: '+result.strategies[0].virtualSets+' на стратегию. Расчётная виртуальная стоимость: '+result.strategies[0].virtualCost.toLocaleString("ru-RU")+' ₽ на стратегию; это не реальные расходы.</small></section>';
}
function renderReport(report){
 return '<div class="result muted">Правила: полные тиражи 15/15; обучение только по более ранним календарным датам; тиражи той же даты исключены. Цена колонки 50 ₽; 20 колонок в наборе. Котировки: Bookmaker + Pinnacle, если доступны; Pool отдельно не подмешивается.</div>'+
 '<h3>TotoBrief · '+report.totoBrief.completeDraws+' полных тиражей</h3>'+
 renderWindow("TotoBrief","Вся доступная история (walk-forward)",report.totoBrief.fullHistory)+
 renderWindow("TotoBrief","Тест 80/20",report.totoBrief.walkForward80)+
 renderWindow("TotoBrief","Последние 100",report.totoBrief.last100)+
 renderWindow("TotoBrief","Последние 200",report.totoBrief.last200)+
 '<h3>Super15 · '+report.super15.completeDraws+' полных тиражей</h3>'+
 renderWindow("Super15","Вся доступная история (walk-forward)",report.super15.fullHistory)+
 renderWindow("Super15","Тест 80/20",report.super15.walkForward80)+
 renderWindow("Super15","Последние 100",report.super15.last100)+
 renderWindow("Super15","Последние 200",report.super15.last200)+
 '<p class="muted">Ограничения: время фиксации архивных котировок до начала матчей не подтверждено, поэтому это ретроспективный исследовательский тест, а не доказанный предматчевый backtest. Выплаты, чистая прибыль и ROI не рассчитываются без таблицы призов. Тест не меняет прогноз и стратегию 5+10.</p>';
}
function mount(id,getTotoBrief,getSuper15,refreshSuper15){
 const root=document.getElementById(id);
 if(!root)throw new Error("Не найден контейнер "+id);
 root.innerHTML='<div class="panel"><h3>Историческое тестирование</h3><p class="muted">Сравнение пяти стратегий на независимых архивах TotoBrief и Super15. Тестовый набор — 20 уникальных колонок по 50 ₽.</p><div class="row"><button type="button" data-stage7="refresh">Обновить архив Super15</button><button type="button" class="primary" data-stage7="run">Запустить тестирование</button></div><p id="stage7-backtest-status" class="muted">TotoBrief загружается автоматически. Сначала обнови Super15, затем запусти тестирование.</p><div id="stage7-backtest-report"></div></div>';
 const status=root.querySelector("#stage7-backtest-status"),reportBox=root.querySelector("#stage7-backtest-report");
 root.addEventListener("click",async event=>{
  const action=event.target.closest("[data-stage7]")?.dataset.stage7;
  if(!action)return;
  const buttons=root.querySelectorAll("[data-stage7]");
  buttons.forEach(button=>button.disabled=true);
  try{
   if(action==="refresh"){
    status.textContent="Обновляю архив Super15…";
    if(typeof refreshSuper15==="function")await refreshSuper15();
    const available=typeof getSuper15==="function"?getSuper15():[];status.textContent="Запрос обновления завершён. В локальном архиве Super15 записей: "+(Array.isArray(available)?available.length:0)+". Проверь статус загрузки в разделе «Тираж».";
   }else{
    status.textContent="Расчёт пяти стратегий по архивам…";
    await new Promise(resolve=>setTimeout(resolve,30));
    const result=run(typeof getTotoBrief==="function"?getTotoBrief():[],typeof getSuper15==="function"?getSuper15():[]);
    reportBox.innerHTML=renderReport(result);
    status.textContent="Тестирование завершено. Проверь ограничения под таблицами.";
   }
  }catch(error){status.textContent="Ошибка тестирования: "+String(error?.message||error);}
  finally{buttons.forEach(button=>button.disabled=false);}
 });
 return {run:()=>run(typeof getTotoBrief==="function"?getTotoBrief():[],typeof getSuper15==="function"?getSuper15():[])};
}
return {dateKey,normalize,market,outcome,normalizeDraws,priorHistory,calibration,rng,buildColumns,evaluateWindow,run,mount};
});
