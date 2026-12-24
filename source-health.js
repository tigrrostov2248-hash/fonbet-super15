/* Read-only source health. No cross-source substitution. */
(function(){
"use strict";
function normalizeName(value){
 return String(value||"").toLowerCase().replace(/[ё]/g,"е")
  .replace(/^(?:фк|футбольный клуб|fc|cf|sc|club)\\s+/i,"")
  .replace(/[^a-zа-я0-9]/g,"");
}
function similarity(left,right){
 const a=normalizeName(left),b=normalizeName(right);
 if(a===b)return 1;
 if(!a||!b)return 0;
 if(Math.min(a.length,b.length)>=4&&(a.includes(b)||b.includes(a)))return 1;
 const prev=Array.from({length:b.length+1},(_,i)=>i);
 for(let i=1;i<=a.length;i++){
  let diagonal=prev[0];prev[0]=i;
  for(let j=1;j<=b.length;j++){
   const above=prev[j];
   prev[j]=Math.min(prev[j]+1,prev[j-1]+1,diagonal+(a[i-1]===b[j-1]?0:1));
   diagonal=above;
  }
 }
 return 1-prev[b.length]/Math.max(a.length,b.length);
}
function validQuotes(value){
 return Array.isArray(value)&&value.length===3&&
  value.every(n=>typeof n==="number"&&Number.isFinite(n)&&n>=0&&n<=100)&&
  value.reduce((sum,n)=>sum+n,0)>=90&&value.reduce((sum,n)=>sum+n,0)<=110;
}
function audit(payload){
 if(!payload||!Array.isArray(payload.draws)||!payload.draws.length)throw Error("Нет тиражей");
 const draws=payload.draws,ids=new Set(),issues=[];
 let complete=0,book=0,pool=0,pinnacle=0,matches=0;
 const counts={missingBookmaker:0,invalidBookmaker:0,missingPool:0,invalidPool:0,missingPinnacle:0,invalidPinnacle:0};
 for(const d of draws){
  const id=String(d.id??"");
  if(!id||ids.has(id))issues.push("Отсутствует или повторяется ID: "+id);
  ids.add(id);
  const rows=Array.isArray(d.matches)?d.matches:[];
  const orders=rows.map(m=>Number(m.order)).sort((a,b)=>a-b);
  if(rows.length===15&&orders.every((n,i)=>n===i+1)&&rows.every(m=>m&&String(m.name||"").trim()))complete++;
  else issues.push("Неполные позиции или названия: №"+(d.number??id));
  for(const m of rows){
   matches++;
   for(const [key,label] of [["bookmaker","Bookmaker"],["pool","Pool"],["pinnacle","Pinnacle"]]){
    const value=m?.[key];
    if(!Array.isArray(value)||value.length===0)counts["missing"+label]++;
    else if(!validQuotes(value))counts["invalid"+label]++;
    else if(key==="bookmaker")book++;
    else if(key==="pool")pool++;
    else pinnacle++;
   }
  }
 }
 return {draws:draws.length,complete,matches,book,pool,pinnacle,...counts,issues};
}
function crossAudit(toto,super15){
 const byNumber=new Map();
 for(const item of toto.draws||[]){
  const key=String(item.number);
  if(!byNumber.has(key))byNumber.set(key,[]);
  byNumber.get(key).push(item);
 }
 const rows=[];
 for(const d of super15.draws||[]){
  const candidates=byNumber.get(String(d.number))||[];
  if(!candidates.length)continue;
  const targetDate=Date.parse(d.date||"");
  const ranked=candidates.map(item=>({item,delta:Math.abs(Date.parse(item.date||"")-targetDate)}))
   .sort((x,y)=>x.delta-y.delta);
  const closest=ranked[0],other=closest.item;
  // Human-readable draw numbers are reused across TotoBrief seasons.
  // Never compare events when the dates clearly refer to different draws.
  if(!Number.isFinite(targetDate)||!Number.isFinite(closest.delta)||closest.delta>36*60*60*1000){
   rows.push({number:d.number,superId:d.id,totoId:other.id,superDate:d.date||"",totoDate:other.date||"",
    status:"date_mismatch",dateDifferenceHours:Number.isFinite(closest.delta)?Math.round(closest.delta/3600000):null,
    superMatches:(d.matches||[]).length,totoMatches:(other.matches||[]).length,matched:null,review:[]});
   continue;
  }
  const a=d.matches||[],b=other.matches||[];
  let matched=0,review=[];
  for(let i=0;i<15;i++){
   const left=a[i],right=b[i];
   const parts=x=>String(x||"").split(/\\s+[—–-]\\s+/);
   const lp=parts(left?.name),rp=parts(right?.name);
   const score=lp.length===2&&rp.length===2
    ?(similarity(lp[0],rp[0])+similarity(lp[1],rp[1]))/2
    :similarity(left?.name,right?.name);
   if(score>=0.82)matched++;
   else review.push({position:i+1,super15:left?.name||"",totobrief:right?.name||"",similarity:Math.round(score*100)});
  }
  rows.push({number:d.number,superId:d.id,totoId:other.id,superDate:d.date||"",totoDate:other.date||"",
   status:"matched",superMatches:a.length,totoMatches:b.length,matched,review});
 }
 return rows;
}
async function load(){
 const root=document.getElementById("source-health");if(!root)return;
 root.textContent="Проверяю архивы…";
 const payloads={};
 const sources=[["TotoBrief","totobrief-data.json"],["Super15","super15-data.json"]];
 const results=await Promise.all(sources.map(async([name,url])=>{
  try{
   const r=await fetch("./"+url+"?health="+Date.now(),{cache:"no-store"});
   if(!r.ok)throw Error("HTTP "+r.status);
   const p=await r.json(),a=audit(p);payloads[name]=p;
   const lines=[name+": "+a.draws+" тиражей, "+a.matches+" матчей",
    "15 корректных позиций и названий: "+a.complete+"/"+a.draws,
    "Bookmaker: "+a.book+" корректных · отсутствует: "+a.missingBookmaker+" · некорректно: "+a.invalidBookmaker,
    "Pool: "+a.pool+" корректных · отсутствует: "+a.missingPool+" · некорректно: "+a.invalidPool,
    "Pinnacle: "+a.pinnacle+" корректных · отсутствует: "+a.missingPinnacle+" · некорректно: "+a.invalidPinnacle,
    "Обновление архива: "+(p.updatedAt||"неизвестно")];
   const age=p.updatedAt?Date.now()-Date.parse(p.updatedAt):Infinity;
   if(!Number.isFinite(age)||age>12*60*60*1000)lines.push("ВНИМАНИЕ: архив старше 12 часов или дата обновления некорректна.");
   if(p.liveSyncWarning)lines.push("Предупреждение live: "+p.liveSyncWarning);
   if(p.failedCount)lines.push("Ошибок синхронизации: "+p.failedCount);
   if(a.invalidBookmaker||a.invalidPool||a.invalidPinnacle)lines.push("ВНИМАНИЕ: найдены некорректные наборы вероятностей.");
   if(a.issues.length)lines.push("Ошибки структуры: "+a.issues.length+"; "+a.issues.slice(0,3).join("; "));
   if(a.pinnacle===0)lines.push("Pinnacle отсутствует; не заменяется Bookmaker или Pool.");
   return lines.join("\\n");
  }catch(e){return name+": ошибка чтения архива — "+e.message;}
 }));
 const cross=payloads.TotoBrief&&payloads.Super15?crossAudit(payloads.TotoBrief,payloads.Super15):[];
 const crossLines=["Сверка TotoBrief ↔ Super15 по номеру, дате и позиции:",
  ...cross.map(x=>x.status==="date_mismatch"
   ?"№"+x.number+": нет соответствующего тиража по дате (ближайшая запись TotoBrief отличается на "+(x.dateDifferenceHours??"неизвестно")+" ч.)"
   :"№"+x.number+": "+x.matched+"/15 совпадений названий (Super15 ID "+x.superId+" / TotoBrief ID "+x.totoId+")"+
    (x.review.length?"; проверить позиции: "+x.review.map(y=>y.position).join(", "):""))];
 root.textContent=results.join("\\n\\n")+"\\n\\n"+crossLines.join("\\n");
}
window.TotoSourceHealth={audit,crossAudit,load};
if(typeof document!=="undefined"){
 if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",load);else load();
}
})();