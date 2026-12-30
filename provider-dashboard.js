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
 const cardHtml=cards.map(c=>'<button type="button" class="provider-card" data-provider-source="'+esc(c.name)+'"><span class="provider-card-head"><strong>'+esc(c.name)+'</strong><span class="provider-state">'+esc(c.status)+'</span></span><span class="provider-card-copy">'+esc(c.detail)+'</span><small>'+esc(c.meta)+'</small><span class="provider-open-hint">Нажми, чтобы посмотреть данные →</span></button>').join("");
 const rows=report.rows.map(r=>'<tr><td>'+r.order+'</td><td><strong>'+esc(r.name)+'</strong><small class="provider-muted">'+esc(r.competition)+'</small></td><td>'+vectorLabel(r.bookmaker)+'</td><td>'+vectorLabel(r.pool)+'</td><td>'+vectorLabel(r.pinnacle)+'</td><td>'+vectorLabel(r.pinnapi)+'<small class="provider-match-state">'+esc(statusLabel(r.pinnapiStatus))+'</small></td></tr>').join("");
 return '<div class="provider-dashboard"><div class="provider-dashboard-top"><div><h3>Состояние поставщиков</h3><p class="provider-muted">Отображаются только реально загруженные данные. Отсутствие источника не заменяется данными другого поставщика.</p></div><button type="button" class="primary" data-provider-refresh>Обновить данные</button></div><div class="provider-cards">'+cardHtml+'</div><div id="provider-detail" class="provider-detail hidden" aria-live="polite"></div><div class="provider-section"><h3>Сравнение данных по матчам</h3><p class="provider-muted">Вероятности 1 / X / 2 в процентах. PinnAPI показывается только при однозначном совпадении команд и времени начала (допуск до 4 часов). Эти данные пока диагностические и не меняют основной прогноз.</p><div class="provider-table-wrap"><table class="provider-table"><thead><tr><th>№</th><th>Матч / турнир</th><th>Bookmaker</th><th>Pool</th><th>Pinnacle<br><small>TotoBrief</small></th><th>PinnAPI<br><small>внешний сервис</small></th></tr></thead><tbody>'+rows+'</tbody></table></div></div><div class="provider-footnote"><strong>Важно:</strong> текущая модель прогноза по-прежнему использует Bookmaker и Pinnacle из TotoBrief по действующим правилам. Данные других поставщиков не подключаются к прогнозу автоматически. Следующий этап — аудит точности и полезности каждого источника на истории.</div></div>';
}
function pretty(value){return JSON.stringify(value,null,2);}
function providerMatchEvents(match,events){
 const [home,away]=splitTeams(match);
 if(!home||!away)return [];
 return (Array.isArray(events)?events:[]).map(event=>{
  const hs=similarity(home,event.home),as=similarity(away,event.away);
  const left=Date.parse(match.startAt||""),right=Date.parse(event.starts||"");
  const hours=Number.isFinite(left)&&Number.isFinite(right)?Math.abs(left-right)/3600000:Infinity;
  return {event,homeScore:hs,awayScore:as,hours,score:(hs+as)/2};
 }).filter(x=>x.homeScore>=.55&&x.awayScore>=.55&&x.hours<=24)
  .sort((a,b)=>b.score-a.score);
}
function buildProviderDetail(source,data){
 const toto=data?.toto,pinn=data?.pinn,super15=data?.super15;
 const draw=activeDraw(toto),matches=Array.isArray(draw?.matches)?draw.matches:[];
 if(source==="TotoBrief")return {source,available:!!draw,summary:draw?"Полная запись активного тиража TotoBrief, включая все поля каждого матча.":"Активный тираж не найден.",updatedAt:toto?.updatedAt||null,draw:draw||null};
 if(source==="GOAL API"){
  const report=data?.goalapi;
  return report?{source,available:true,summary:"Полный снимок GOAL API: ответы fixtures, statistics, lineups, events, odds, predictions и H2H, включая HTTP-ошибки.",...report}:{source,available:false,detail:"Полный снимок GOAL API ещё не сохранён."};
 }
 if(source==="SportAPI.ai"){
  const report=data?.sportapi;
  return report?{source,available:true,summary:"Полный снимок SportAPI.ai: исходные ответы каталога лиг и fixtures по датам.",...report}:{source,available:false,detail:"Полный снимок SportAPI.ai ещё не сохранён."};
 }
 if(source==="PinnAPI"){
  const list=[];
  for(const match of matches){
   const found=providerMatchEvents(match,pinn?.events);
   list.push({match:match.name||match.order,matchStart:match.startAt||null,candidateCount:found.length,candidates:found.map(x=>({matchScore:Number(x.score.toFixed(3)),homeScore:Number(x.homeScore.toFixed(3)),awayScore:Number(x.awayScore.toFixed(3)),kickoffDifferenceHours:Number(x.hours.toFixed(2)),event:x.event}))});
  }
  return {source,available:!!pinn,summary:pinn?"Все события снимка PinnAPI, похожие на матчи текущего тиража по обеим командам и времени (окно до 24 часов).":"Снимок PinnAPI не загружен.",snapshot:pinn?{provider:pinn.provider,capturedAt:pinn.capturedAt,stale:pinn.stale,successfulSports:pinn.successfulSports,requestedSports:pinn.requestedSports,eventCount:pinn.eventCount,sportStatus:pinn.sportStatus}:null,drawMatches:list};
 }
 if(source==="Super15"){
  const number=String(draw?.number??"");
  const same=Array.isArray(super15?.draws)?super15.draws.find(d=>String(d.number)===number||String(d.id)===number):null;
  return {source,available:!!super15,summary:same?"Найден тираж Super15 с тем же номером.":"В архиве Super15 нет отдельной записи с номером текущего тиража TotoBrief; показываем метаданные архива, не подменяя тиражи.",archive:super15?{updatedAt:super15.updatedAt,archiveCount:super15.archiveCount,parsedCount:super15.parsedCount,completedArchiveCount:super15.completedArchiveCount,partialArchiveCount:super15.partialArchiveCount,liveDrawCount:super15.liveDrawCount,failures:super15.failures}:null,matchingDraw:same||null};
 }
 const notes={
  "SportAPI.ai":{status:"Нет опубликованного снимка",detail:"Подробный снимок SportAPI.ai появится здесь после успешного запуска сборщика; показываются исходные ответы API, сохранённые в снимке.",known:"6/15 сопоставлено в последнем известном аудите; исходные ответы в публичном снимке отсутствуют."},
  "GOAL API":{status:"Нет опубликованного снимка",detail:"В последнем аудите было найдено 15/15 fixtures, 15/15 H2H и 13/15 events, но полезной статистики 0/15. Odds и Predictions вернули HTTP 403 на действующем тарифе. Полные ответы API не сохранены в публичном файле сайта.",known:"fixtures 15/15; H2H 15/15; events 13/15; полезная статистика 0/15; Odds/Predictions HTTP 403."},
  "PitchAPI":{status:"Нет опубликованного снимка",detail:"Пилот ранее находил отдельные xG-данные. Снимка по матчам текущего тиража и полного набора ответов в публичных файлах сайта нет.",known:"Отдельные xG-данные в пилоте; покрытие текущего тиража не подтверждено."},
  "Footy Ferret / API-Football":{status:"Нет опубликованного снимка",detail:"Полный набор ответов по матчам текущего тиража не сохранён в публичных данных сайта. Пригодное покрытие не подтверждено.",known:"Нет подтверждённого полного снимка матчей текущего тиража."}
 };
 return {source,available:false,...(notes[source]||{status:"Нет опубликованного снимка",detail:"Данные этого поставщика не сохранены в публичном снимке сайта."})};
}
const FIELD_LABELS={
 provider:"Поставщик",source:"Источник",capturedAt:"Время получения",checkedAt:"Время проверки",updatedAt:"Обновлено",
 draw:"Тираж",drawNumber:"Номер тиража",number:"Номер",id:"ID",dates:"Даты матчей",date:"Дата",
 apiKeyAccepted:"API-ключ принят",catalogue:"Каталог лиг",leagueCount:"Количество лиг",leagues:"Лиги",
 country:"Страна",name:"Название",home:"Хозяева",away:"Гости",homeTeamName:"Хозяева",awayTeamName:"Гости",
 matchDate:"Дата матча",matchTime:"Время матча",kickoffUtc:"Начало (UTC)",matchStatus:"Статус матча",
 status:"Статус",httpStatus:"HTTP-статус",ok:"Успешно",success:"Успешно",error:"Ошибка",
 fixtures:"Матчи",statistics:"Статистика",lineups:"Составы",events:"События",odds:"Коэффициенты",
 predictions:"Прогнозы",h2h:"Личные встречи",dateResponses:"Ответы по датам",endpointResponses:"Ответы API",
 requestBudget:"Лимит запросов",eventCount:"Количество событий",successfulSports:"Успешных видов спорта",
 requestedSports:"Запрошено видов спорта",sportStatus:"Статусы видов спорта",stale:"Устарел",
 matches:"Матчи тиража",drawMatches:"Сопоставление матчей",candidateCount:"Кандидатов",
 candidates:"Кандидаты",matchScore:"Общая оценка совпадения",homeScore:"Совпадение хозяев",
 awayScore:"Совпадение гостей",kickoffDifferenceHours:"Разница времени начала (ч)",
 probabilities:"Вероятности 1 / X / 2",score:"Счёт",result:"Результат",leagueName:"Лига",
 matchMinute:"Минута",matchPeriod:"Период",matchLive:"Матч идёт",body:"Тело ответа",
 data:"Данные",message:"Сообщение",total:"Всего",count:"Количество",url:"Ссылка"
};
function readableLabel(key){return FIELD_LABELS[key]||String(key).replace(/([a-z])([A-Z])/g,"$1 $2").replace(/[_-]+/g," ").replace(/^./,c=>c.toUpperCase());}
function readableScalar(value,key){
 if(value===null||value===undefined||value==="")return '<span class="provider-no-data">Нет данных</span>';
 if(typeof value==="boolean")return value?"Да":"Нет";
 if(typeof value==="number")return esc(Number.isInteger(value)?value:Number(value.toFixed(3)));
 if(typeof value==="string"){
  if(/^https?:\/\//i.test(value))return '<a class="provider-data-link" href="'+esc(value)+'" target="_blank" rel="noopener noreferrer">Открыть ссылку</a>';
  if(/At$|Date$|Utc$|updatedAt|capturedAt|checkedAt/i.test(key)&&!Number.isNaN(Date.parse(value)))return esc(dateLabel(value));
  return esc(value);
 }
 return esc(value);
}
function readableValue(value,key,depth){
 if(value===null||typeof value!=="object")return readableScalar(value,key||"");
 if(Array.isArray(value)){
  if(!value.length)return '<span class="provider-no-data">Список пуст</span>';
  const limit=depth===0?30:12;
  const items=value.slice(0,limit).map((item,index)=>'<details class="provider-data-item"><summary>'+esc((typeof item==="object"&&item&&!Array.isArray(item)?(item.name||item.homeTeamName||item.home||item.title||"Запись"):"Запись")+' · '+(index+1))+'</summary>'+readableValue(item,String(index+1),depth+1)+'</details>').join("");
  return '<div class="provider-data-list">'+items+(value.length>limit?'<p class="provider-muted">Показаны первые '+limit+' из '+value.length+'. Остальные записи доступны в исходном ответе.</p>':"")+'</div>';
 }
 const entries=Object.entries(value);
 if(!entries.length)return '<span class="provider-no-data">Нет полей</span>';
 return '<div class="provider-data-fields">'+entries.map(([k,v])=>'<div class="provider-data-field"><div class="provider-data-label">'+esc(readableLabel(k))+'</div><div class="provider-data-value">'+(v&&typeof v==="object"?'<details class="provider-data-nested"><summary>'+ (Array.isArray(v)?'Записей: '+v.length:'Показать подробности')+'</summary>'+readableValue(v,k,depth+1)+'</details>':readableValue(v,k,depth+1))+'</div></div>').join("")+'</div>';
}
function renderProviderDetail(source,data){
 const detail=buildProviderDetail(source,data);
 const rawId="provider-raw-"+Date.now();
 return '<div class="provider-detail-head"><div><h3>'+esc(source)+' · подробные данные</h3><p class="provider-muted">'+esc(detail.summary||detail.detail||"")+'</p></div><button type="button" data-provider-close>Закрыть</button></div>'+
 '<div class="provider-readable-summary"><span class="provider-data-pill">'+(detail.available===false?'Нет полного снимка':'Данные доступны')+'</span><span class="provider-muted">Сведения сгруппированы по полям; вложенные записи раскрываются нажатием.</span></div>'+
 '<div class="provider-readable-content">'+readableValue(detail,"",0)+'</div>'+
 '<button type="button" class="provider-raw-toggle" data-provider-raw-toggle>Показать исходный JSON</button><pre class="provider-json hidden" id="'+rawId+'">'+esc(pretty(detail))+'</pre>';
}
async function getJson(path){
 const response=await fetch("./"+path+"?provider-dashboard="+Date.now(),{cache:"no-store",headers:{Accept:"application/json"}});
 if(!response.ok)throw new Error(path+": HTTP "+response.status);
 return response.json();
}
let loadedProviderData={toto:null,pinn:null,super15:null};
async function load(root){
 root.innerHTML='<p class="provider-muted">Загружаю снимки поставщиков…</p>';
 const [totoResult,pinnResult,superResult,sportResult,goalResult]=await Promise.allSettled([getJson("totobrief-data.json"),getJson("pinnapi-data.json"),getJson("super15-data.json"),getJson("sportapi-data.json"),getJson("goalapi-data.json")]);
 const errors=[];
 const toto=totoResult.status==="fulfilled"?totoResult.value:null;
 const pinn=pinnResult.status==="fulfilled"?pinnResult.value:null;
 const super15=superResult.status==="fulfilled"?superResult.value:null;
 const sportapi=sportResult.status==="fulfilled"?sportResult.value:null;
 const goalapi=goalResult.status==="fulfilled"?goalResult.value:null;
 for(const r of [totoResult,pinnResult,superResult,sportResult,goalResult])if(r.status==="rejected")errors.push(String(r.reason?.message||r.reason));
 if(!toto){root.innerHTML='<p class="provider-error">Не удалось загрузить основной архив TotoBrief. '+esc(errors.join("; "))+'</p>';return;}
 loadedProviderData={toto,pinn,super15,sportapi,goalapi};
 const report=buildReport(toto,pinn);
 root.innerHTML=render(report,super15);
 if(errors.length){const note=document.createElement("p");note.className="provider-error";note.textContent="Не все снимки загрузились: "+errors.join("; ");root.querySelector(".provider-dashboard")?.appendChild(note);}
 root.querySelector("[data-provider-refresh]")?.addEventListener("click",()=>load(root));
 root.querySelectorAll("[data-provider-source]").forEach(button=>button.addEventListener("click",()=>{
  const detail=root.querySelector("#provider-detail");
  if(!detail)return;
  detail.innerHTML=renderProviderDetail(button.dataset.providerSource,loadedProviderData);
  detail.classList.remove("hidden");
  detail.querySelector("[data-provider-close]")?.addEventListener("click",()=>detail.classList.add("hidden"));
  detail.querySelector("[data-provider-raw-toggle]")?.addEventListener("click",event=>{const raw=detail.querySelector(".provider-json");if(!raw)return;const opening=raw.classList.contains("hidden");raw.classList.toggle("hidden",!opening);event.currentTarget.textContent=opening?"Скрыть исходный JSON":"Показать исходный JSON";});
  detail.scrollIntoView({behavior:"smooth",block:"start"});
 }));
}
function mount(id){
 const rootEl=document.getElementById(id);if(!rootEl)return;
 load(rootEl).catch(error=>{rootEl.textContent="Ошибка панели поставщиков: "+String(error?.message||error);});
}
const api={normalizeName,similarity,splitTeams,sameKickoff,validVector,oddsToProbabilities,matchPinnapi,activeDraw,buildReport,providerMatchEvents,buildProviderDetail,renderProviderDetail,mount,load};
if(typeof module!=="undefined"&&module.exports)module.exports=api;
if(root)root.TotoProviderDashboard=api;
})(typeof window!=="undefined"?window:globalThis);
