/* Read-only source health. No cross-source substitution. */
(function(){
"use strict";
function normalizeName(value){return String(value||"").toLowerCase().replace(/[ё]/g,"е").replace(/^(?:фк|футбольный клуб|fc|cf|sc|club)\\s+/i,"").replace(/[^a-zа-я0-9]/g,"");}\nfunction similarity(a,b){a=normalizeName(a);b=normalizeName(b);if(a===b)return 1;if(!a||!b)return 0;const prev=Array.from({length:b.length+1},(_,i)=>i);for(let i=1;i<=a.length;i++){let left=i;for(let j=1;j<=b.length;j++){const v=Math.min(left+1,prev[j]+1,prev[j-1]+(a[i-1]===b[j-1]?0:1));prev[j-1]=left;left=v;}prev[b.length]=left;}return 1-prev[b.length]/Math.max(a.length,b.length);}\nfunction audit(payload){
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
function crossAudit(toto,super15){\n const byNumber=new Map((toto.draws||[]).map(d=>[String(d.number),d]));const rows=[];\n for(const d of super15.draws||[]){const other=byNumber.get(String(d.number));if(!other)continue;const a=d.matches||[],b=other.matches||[];let matched=0,review=[];for(let i=0;i<15;i++){const left=a[i],right=b[i];const score=similarity(left?.name,right?.name);if(score>=0.88)matched++;else review.push({position:i+1,super15:left?.name||"",totobrief:right?.name||"",similarity:Math.round(score*100)});}\n rows.push({number:d.number,superId:d.id,totoId:other.id,superMatches:a.length,totoMatches:b.length,matched,review});}\n return rows;\n}\nasync function load(){
 const root=document.getElementById("source-health"); if(!root)return;
 root.textContent="Проверяю архивы…";
 const sources=[["TotoBrief","totobrief-data.json"],["Super15","super15-data.json"]];
 const payloads={};\n const results=await Promise.all(sources.map(async ([name,url])=>{
  try{
   const r=await fetch("./"+url+"?health="+Date.now(),{cache:"no-store"});
   if(!r.ok)throw Error("HTTP "+r.status);
   const p=await r.json(), a=audit(p);payloads[name]=p;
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
window.TotoSourceHealth={audit,crossAudit,load};
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",load);else load();
})();
