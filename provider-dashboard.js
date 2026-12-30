(function(root){
"use strict";
const SIGNS=["1","X","2"];
const SOURCES=[
 {name:"TotoBrief",kind:"Основной источник",detail:"Текущий тираж, Bookmaker, Pool и коэффициенты Pinnacle из norm_*.",state:"Основной"},
 {name:"PinnAPI",kind:"Внешний источник котировок",detail:"Независимый сторонний сервис с прематчевыми рынками 1X2; это не официальный API Pinnacle.",state:"Дополнительный"},
 {name:"SportAPI.ai",kind:"Статистика и матчи",detail:"Последний известный аудит тиража №81: 6/15 матчей сопоставлено. Подробный отчёт хранится в GitHub Actions и пока не подключён к публичной панели.",state:"Аудит отдельно"},
 {name:"GOAL API",kind:"Статистика и события",detail:"Предыдущая проверка: матчи и H2H доступны, полезная статистика не получена; Odds и Predictions недоступны на текущем тарифе.",state:"Не в прогнозе"},
 {name:"PitchAPI",kind:"Расширенная статистика",detail:"Пилот обнаружил отдельные xG-данные, но покрытие текущего тиража не подтверждено.",state:"Не в прогнозе"},
 {name:"Footy Ferret",kind:"Дополнительная статистика",detail:"Интеграция/аудит не подтвердили пригодное покрытие текущего тиража.",state:"Проверяется"},
 {name:"API-Football",kind:"Дополнительная статистика",detail:"Интеграция подготовлена, рабочее покрытие и ключ не подтверждены.",state:"Не активен"}
];
function normalizeName(value){
 const transliteration={"а":"a","б":"b","в":"v","г":"g","д":"d","е":"e","ё":"e","ж":"zh","з":"z","и":"i","й":"y","к":"k","л":"l","м":"m","н":"n","о":"o","п":"p","р":"r","с":"s","т":"t","у":"u","ф":"f","х":"kh","ц":"ts","ч":"ch","ш":"sh","щ":"shch","ъ":"","ы":"y","ь":"","э":"e","ю":"yu","я":"ya"};
 return String(value||"").normalize("NFKD").replace(/[\u0300-\u036f]/g,"").toLowerCase()
  .replace(/[а-яё]/g,c=>transliteration[c]??c).replace(/&/g," and ")
  .replace(/\b(fc|cf|sc|afc|club)\b/g," ").replace(/[^a-z0-9]+/g," ").trim().replace(/\s+/g," ");
}
function similarity(left,right){
 const a=normalizeName(left),b=normalizeName(right);
 if(!a||!b)return 0;if(a===b)return 1;
 const aa=a.split(" "),bb=b.split(" "),as=new Set(aa),bs=new Set(bb);
 if([...as].every(x=>bs.has(x))||[...bs].every(x=>as.has(x)))return .96;
 let prev=Array.from({length:b.length+1},(_,i)=>i);
 for(let i=1;i<=a.length;i++){const cur=[i];for(let j=1;j<=b.length;j++)cur[j]=Math.min(cur[j-1]+1,prev[j]+1,prev[j-1]+(a[i-1]===b[j-1]?0:1));prev=cur;}
 const edit=1-prev[b.length]/Math.max(a.length,b.length,1);
 const intersection=[...as].filter(x=>bs.has(x)).length;
 const jaccard=intersection/Math.max(1,new Set([...aa,...bb]).size);
 return Math.max(edit,jaccard);
}
function splitTeams(match){
 const home=String(match?.home||"").trim(),away=String(match?.away||"").trim();
 if(home&&away)return [home,away];
 const name=String(match?.name||"");
 for(const separator of [" — "," – "," vs. "," vs "," - "]){
  const i=name.indexOf(separator);if(i>0)return [name.slice(0,i).trim(),name.slice(i+separator.length).trim()];
 }
 return ["",""];
}
function sameKickoff(a,b){
 const left=Date.parse(a||""),right=Date.parse(b||"");
 return Number.isFinite(left)&&Number.isFinite(right)&&Math.abs(left-right)<=4*60*60*1000;
}
function validVector(values){
 if(!Array.isArray(values)||values.length!==3)return false;
 const v=values.map(Number),sum=v.reduce((x,y)=>x+y,0);
 return v.every(x=>Number.isFinite(x)&&x>=0&&x<=100)&&sum>=90&&sum<=110;
}
function oddsToProbabilities(odds){
 if(!Array.isArray(odds)||odds.length!==3)return null;
 const v=odds.map(Number);if(v.some(x=>!Number.isFinite(x)||x<=1))return null;
 const implied=v.map(x=>1/x),sum=implied.reduce((a,b)=>a+b,0);
 return sum>0?implied.map(x=>100*x/sum):null;
}
function matchPinnapi(match,events,used){
 const [home,away]=splitTeams(match);
 if(!home||!away||!match?.startAt)return {status:"insufficient",event:null};
 const candidates=(Array.isArray(events)?events:[]).filter(event=>{
  const id=String(event.eventId??"");
  if(!id||used.has(id)||!sameKickoff(event.starts,match.startAt)||!validVector(event.probabilities)||
   !Array.isArray(event.odds)||event.odds.length!==3||event.odds.some(value=>!Number.isFinite(Number(value))||Number(value)<=1))return false;
  return true;
 }).map(event=>{
  const sameGambiaOpponent=similarity(away,"Gambian Dutch Lions")>=.9&&similarity(event.away,"Gambian Dutch Lions")>=.9;
  const aliases=new Set(["harts","hearts","hearts gambia","hart academy","hart academy fc"]);
  const gambiaAlias=sameGambiaOpponent&&aliases.has(normalizeName(home))&&aliases.has(normalizeName(event.home));
  const homeScore=gambiaAlias ? 0.9 : similarity(home,event.home);
  const awayScore=similarity(away,event.away);
  return {event,homeScore,awayScore,score:(homeScore+awayScore)/2};
 }).filter(item=>item.homeScore>=.68&&item.awayScore>=.68)
  .sort((a,b)=>b.score-a.score);
 if(!candidates.length)return {status:"not-found",event:null,candidates:0};
 if(candidates[1]&&candidates[0].score-candidates[1].score<.08)
  return {status:"ambiguous",event:null,candidates:candidates.length};
 const selected=candidates[0].event;
 used.add(String(selected.eventId));
 return {status:"matched",event:selected,candidates:candidates.length};
}
function activeDraw(payload){
 const draws=Array.isArray(payload?.draws)?payload.draws:[];
 return draws.find(d=>["active","open","current"].includes(String(d.status||"").toLowerCase()))||draws[0]||null;
}
function buildReport(toto,pinn){
 const draw=activeDraw(toto),matches=Array.isArray(draw?.matches)?draw.matches.slice().sort((a,b)=>(Number(a.order)||0)-(Number(b.order)||0)):[];
 const captured=Date.parse(pinn?.capturedAt||"");
 const age=Number.isFinite(captured)?Date.now()-captured:Infinity;
 const fresh=!!pinn&&!pinn.stale&&age>=-60000&&age<=8*60*60*1000;
 const used=new Set();
 const rows=matches.map((m,i)=>{
  const pin=fresh?matchPinnapi(m,pinn.events,used):{status:"snapshot-stale",event:null};
  return {order:Number(m.order)||i+1,name:String(m.name||"Матч "+(i+1)),competition:String(m.championship||""),
   bookmaker:validVector(m.bookmaker)?m.bookmaker:null,pool:validVector(m.pool)?m.pool:null,
   pinnacle:oddsToProbabilities(m.odds),pinnapi:pin.event?.probabilities||null,pinnapiStatus:pin.status,
   pinnapiEvent:pin.event||null};
 });
 const matched=rows.filter(x=>x.pinnapi).length;
 return {draw,rows,totoUpdatedAt:toto?.updatedAt||null,pinnCapturedAt:pinn?.capturedAt||null,
  pinnEventCount:Array.isArray(pinn?.events)?pinn.events.length:0,pinnFresh:fresh,pinnAgeMs:Number.isFinite(age)?age:null,
  summary:{matches:rows.length,bookmaker:rows.filter(x=>x.bookmaker).length,pool:rows.filter(x=>x.pool).length,
   pinnacle:rows.filter(x=>x.pinnacle).length,pinnapi:matched,missingPinnapi:rows.length-matched}};
}
function esc(value){return String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function dateLabel(value){if(!value)return "не указано";const d=new Date(value);return Number.isNaN(d.getTime())?String(value):d.toLocaleString("ru-RU",{dateStyle:"short",timeStyle:"short"});}
function vectorLabel(v){return v? v.map(x=>Number(x).toFixed(1)+"%").join(" / "):"—";}
function statusLabel(status){
 return ({matched:"Совпадение подтверждено", "not-found":"Не найден",ambiguous:"Несколько кандидатов",insufficient:"Недостаточно данных","snapshot-stale":"Снимок устарел/недоступен"})[status]||status;
}
function render(report,super15){
 const cards=[
  {name:"TotoBrief",status:report.draw?"Доступен":"Нет архива",detail:report.draw?"Тираж №"+(report.draw.number??"—")+" · "+report.summary.matches+"/15 матчей":"Архив не загружен",meta:"Обновлён: "+dateLabel(report.totoUpdatedAt)},
  {name:"PinnAPI",status:report.pinnFresh?"Снимок актуален":"Нет актуального снимка",detail:report.summary.pinnapi+"/15 матчей сопоставлено · "+report.pinnEventCount+" событий в снимке",meta:"Снимок: "+dateLabel(report.pinnCapturedAt)},
  {name:"Super15",status:super15?"Исторический архив доступен":"Архив недоступен",detail:super15?(super15.draws?.length||0)+" тиражей · "+(super15.completedArchiveCount||0)+" завершённых":"Нет исторического снимка",meta:"Обновлён: "+dateLabel(super15?.updatedAt)},
  {name:"SportAPI.ai",status:"Аудит отдельно",detail:"Отчёт не опубликован в данных страницы; не подменяем отсутствие отчёта нулевым покрытием.",meta:"В прогноз пока не включён"},
  {name:"GOAL API",status:"Не участвует в прогнозе",detail:"Предыдущий аудит: fixtures 15/15, H2H 15/15, events 13/15; полезная статистика 0/15, Odds/Predictions — HTTP 403.",meta:"Использовать только после нового подтверждённого аудита"},
  {name:"PitchAPI",status:"Покрытие не подтверждено",detail:"В пилоте находились отдельные xG-данные, но актуальные 15 матчей не подтверждены.",meta:"Не влияет на расчёт"},
  {name:"Footy Ferret / API-Football",status:"Не активированы",detail:"Проверки не доказали пригодное покрытие текущего тиража.",meta:"Не влияют на расчёт"}
 ];
 const cardHtml=cards.map(c=>'<article class="provider-card"><div class="provider-card-head"><strong>'+esc(c.name)+'</strong><span class="provider-state">'+esc(c.status)+'</span></div><p>'+esc(c.detail)+'</p><small>'+esc(c.meta)+'</small></article>').join("");
 const rows=report.rows.map(r=>'<tr><td>'+r.order+'</td><td><strong>'+esc(r.name)+'</strong><small class="provider-muted">'+esc(r.competition)+'</small></td><td>'+vectorLabel(r.bookmaker)+'</td><td>'+vectorLabel(r.pool)+'</td><td>'+vectorLabel(r.pinnacle)+'</td><td>'+vectorLabel(r.pinnapi)+'<small class="provider-match-state">'+esc(statusLabel(r.pinnapiStatus))+'</small></td></tr>').join("");
 return '<div class="provider-dashboard"><div class="provider-dashboard-top"><div><h3>Состояние поставщиков</h3><p class="provider-muted">Отображаются только реально загруженные данные. Отсутствие источника не заменяется данными другого поставщика.</p></div><button type="button" class="primary" data-provider-refresh>Обновить данные</button></div><div class="provider-cards">'+cardHtml+'</div><div class="provider-section"><h3>Сравнение данных по матчам</h3><p class="provider-muted">Вероятности 1 / X / 2 в процентах. PinnAPI показывается только при однозначном совпадении команд и времени начала (допуск до 4 часов). Эти данные пока диагностические и не меняют основной прогноз.</p><div class="provider-table-wrap"><table class="provider-table"><thead><tr><th>№</th><th>Матч / турнир</th><th>Bookmaker</th><th>Pool</th><th>Pinnacle<br><small>TotoBrief</small></th><th>PinnAPI<br><small>внешний сервис</small></th></tr></thead><tbody>'+rows+'</tbody></table></div></div><div class="provider-footnote"><strong>Важно:</strong> текущая модель прогноза по-прежнему использует Bookmaker и Pinnacle из TotoBrief по действующим правилам. Данные других поставщиков не подключаются к прогнозу автоматически. Следующий этап — аудит точности и полезности каждого источника на истории.</div></div>';
}
async function getJson(path){
 const response=await fetch("./"+path+"?provider-dashboard="+Date.now(),{cache:"no-store",headers:{Accept:"application/json"}});
 if(!response.ok)throw new Error(path+": HTTP "+response.status);
 return response.json();
}
async function load(root){
 root.innerHTML='<p class="provider-muted">Загружаю снимки поставщиков…</p>';
 const [totoResult,pinnResult,superResult]=await Promise.allSettled([getJson("totobrief-data.json"),getJson("pinnapi-data.json"),getJson("super15-data.json")]);
 const errors=[];
 const toto=totoResult.status==="fulfilled"?totoResult.value:null;
 const pinn=pinnResult.status==="fulfilled"?pinnResult.value:null;
 const super15=superResult.status==="fulfilled"?superResult.value:null;
 for(const r of [totoResult,pinnResult,superResult])if(r.status==="rejected")errors.push(String(r.reason?.message||r.reason));
 if(!toto){root.innerHTML='<p class="provider-error">Не удалось загрузить основной архив TotoBrief. '+esc(errors.join("; "))+'</p>';return;}
 const report=buildReport(toto,pinn);
 root.innerHTML=render(report,super15);
 if(errors.length){const note=document.createElement("p");note.className="provider-error";note.textContent="Не все снимки загрузились: "+errors.join("; ");root.querySelector(".provider-dashboard")?.appendChild(note);}
 root.querySelector("[data-provider-refresh]")?.addEventListener("click",()=>load(root));
}
function mount(id){
 const rootEl=document.getElementById(id);if(!rootEl)return;
 load(rootEl).catch(error=>{rootEl.textContent="Ошибка панели поставщиков: "+String(error?.message||error);});
}
const api={normalizeName,similarity,splitTeams,sameKickoff,validVector,oddsToProbabilities,matchPinnapi,activeDraw,buildReport,mount,load};
if(typeof module!=="undefined"&&module.exports)module.exports=api;
if(root)root.TotoProviderDashboard=api;
})(typeof window!=="undefined"?window:globalThis);
