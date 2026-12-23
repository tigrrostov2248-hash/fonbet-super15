/* Read-only source health. No cross-source substitution. */
(function(){
"use strict";
function audit(payload){
 if(!payload || !Array.isArray(payload.draws) || !payload.draws.length) throw Error("Нет тиражей");
 const draws=payload.draws, ids=new Set(), issues=[];
 let complete=0, book=0, pool=0, pinnacle=0, matches=0;
 const valid=v=>Array.isArray(v)&&v.length===3&&v.every(n=>typeof n==="number"&&Number.isFinite(n)&&n>=0&&n<=100);
 for(const d of draws){
  const id=String(d.id??"");
  if(!id || ids.has(id)) issues.push("Отсутствует или повторяется ID: "+id);
  ids.add(id);
  const rows=Array.isArray(d.matches)?d.matches:[];
  const orders=rows.map(m=>Number(m.order)).sort((a,b)=>a-b);
  if(rows.length===15 && orders.every((n,i)=>n===i+1)) complete++;
  else issues.push("Неполные позиции: №"+(d.number??id));
  for(const m of rows){
   matches++;
   if(valid(m.bookmaker)) book++;
   if(valid(m.pool)) pool++;
   if(valid(m.pinnacle)) pinnacle++;
  }
 }
 return {draws:draws.length,complete,matches,book,pool,pinnacle,issues};
}
async function load(){
 const root=document.getElementById("source-health"); if(!root)return;
 root.textContent="Проверяю архивы…";
 const sources=[["TotoBrief","totobrief-data.json"],["Super15","super15-data.json"]];
 const results=await Promise.all(sources.map(async ([name,url])=>{
  try{
   const r=await fetch("./"+url+"?health="+Date.now(),{cache:"no-store"});
   if(!r.ok)throw Error("HTTP "+r.status);
   const p=await r.json(), a=audit(p);
   const lines=[name+": "+a.draws+" тиражей, "+a.matches+" матчей",
    "15 корректных позиций: "+a.complete+"/"+a.draws,
    "Bookmaker: "+a.book+"/"+a.matches+" · Pool: "+a.pool+"/"+a.matches,
    "Pinnacle: "+a.pinnacle+"/"+a.matches+" (только отдельное поле)",
    "Обновление архива: "+(p.updatedAt||"неизвестно")];
   if(p.liveSyncWarning)lines.push("Предупреждение live: "+p.liveSyncWarning);
   if(p.failedCount)lines.push("Ошибок синхронизации: "+p.failedCount);
   if(a.issues.length)lines.push("Ошибки структуры: "+a.issues.length+"; "+a.issues.slice(0,3).join("; "));
   if(a.pinnacle===0)lines.push("Pinnacle отсутствует; не заменяется Bookmaker или Pool.");
   return lines.join("\n");
  }catch(e){return name+": ошибка чтения архива — "+e.message;}
 }));
 root.textContent=results.join("\n\n");
}
window.TotoSourceHealth={audit,load};
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",load);else load();
})();
