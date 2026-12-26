// Stage 6: independent generator and chronological comparison. No changes to 5+10.
(function(){
"use strict";
const signs=["1","X","2"];
const norm=a=>{if(!Array.isArray(a)||a.length!==3||a.some(v=>!Number.isFinite(Number(v))||Number(v)<0))return null;const v=a.map(Number),s=v.reduce((a,b)=>a+b,0);return s>0?v.map(x=>x/s):null;};
const market=m=>{const b=norm(m.b),p=norm(m.p);return b&&p?b.map((v,i)=>(v+p[i])/2):b||p;};
const outcome=v=>{const s=String(v??"").trim().toUpperCase().replace("Х","X");return signs.indexOf(s);};
const date=d=>{const t=Date.parse(d.date||"");return Number.isFinite(t)?t:0;};
function history(){
 return data.draws.filter(d=>date(d)>0&&Array.isArray(d.matches)&&d.matches.length===15&&d.matches.every(m=>market(m)&&outcome(m.result)>=0)).sort((a,b)=>date(a)-date(b));
}
function factors(draws){
 const observed=[0,0,0],expected=[0,0,0];let n=0;
 for(const d of draws)for(const m of d.matches){const p=market(m),y=outcome(m.result);if(!p||y<0)continue;observed[y]++;p.forEach((v,i)=>expected[i]+=v);n++;}
 // Shrink toward 1 to avoid extreme corrections on small samples.
 return {n,f:observed.map((v,i)=>(v+50)/(expected[i]+50))};
}
function rng(seed){let a=seed>>>0;return ()=>{a=(a+0x6D2B79F5)|0;let t=Math.imul(a^(a>>>15),1|a);t=(t+Math.imul(t^(t>>>7),61|t))^t;return ((t^(t>>>14))>>>0)/4294967296;};}
function build(rows,count,strategy,fac,random){
 const probs=rows.map(m=>market(m));
 if(probs.length!==15||probs.some(p=>!p))throw Error("Заполни вероятности всех 15 матчей.");
 const seen=new Set(),cols=[],usage=rows.map(()=>[0,0,0]);let attempts=0;
 while(cols.length<count&&attempts++<10000){
  const col=probs.map((p,i)=>{
   let w=p.slice();
   if(strategy==="random")w=[1,1,1];
   if(strategy==="favorite")w=w.map(v=>v**3);
   if(strategy==="calibrated"||strategy==="diverse")w=w.map((v,j)=>v*fac[j]);
   if(strategy==="diverse")w=w.map((v,j)=>v/(1+0.9*usage[i][j]/Math.max(1,cols.length)));
   const sum=w.reduce((a,b)=>a+b,0);let r=random()*sum;
   for(let j=0;j<3;j++){r-=w[j];if(r<0)return j;}return 2;
  });
  const key=col.join("");if(seen.has(key))continue;
  seen.add(key);cols.push(col);col.forEach((v,i)=>usage[i][v]++);
 }
 return cols;
}
const el=id=>document.getElementById(id);
window.stage6LastColumnsText="";
window.stage6Copy=async function(){
 const status=el("stage6CopyStatus"),text=window.stage6LastColumnsText;
 if(!text){status.textContent="Сначала сгенерируй колонки.";return;}
 try{
  if(navigator.clipboard&&navigator.clipboard.writeText){await navigator.clipboard.writeText(text);}
  else{
   const area=document.createElement("textarea");area.value=text;area.setAttribute("readonly","");area.style.position="fixed";area.style.opacity="0";document.body.appendChild(area);area.select();
   const copied=document.execCommand("copy");area.remove();if(!copied)throw Error("Браузер не разрешил копирование.");
  }
  status.textContent="Скопировано колонок: "+text.split("\\n").length+". Можно вставить в сообщение или заметки.";
 }catch(e){status.textContent="Не удалось скопировать автоматически. Выдели и скопируй колонки вручную из списка. ("+e.message+")";}
};
window.stage6Generate=function(){
 const box=el("coupons");
 try{
 const budget=Number(el("budget").value),price=Number(el("price").value),requested=Number(el("count").value),strategy=el("stage6Mode").value;
 if(!Number.isFinite(budget)||!Number.isFinite(price)||!Number.isInteger(requested)||price<=0||budget<price||requested<1||requested>100)throw Error("Проверь бюджет, цену и число колонок (1–100).");
 const count=Math.min(requested,Math.floor(budget/price));
 const current=String(el("drawNo").value||"").trim();
 const past=history().filter(d=>!current||String(d.number)!==current);
 const cal=factors(past);
 const cols=build(matches,count,strategy,cal.f,Math.random);
 const columnLines=cols.map((c,i)=>(i+1)+". "+c.map(j=>signs[j]).join(" – "));
 window.stage6LastColumnsText=columnLines.join("\\n");
 const copyButton=el("stage6CopyButton");if(copyButton)copyButton.disabled=cols.length===0;
 const copyStatus=el("stage6CopyStatus");if(copyStatus)copyStatus.textContent=cols.length?"Готово к копированию: "+cols.length+" колонок.":"";
 box.textContent="Стратегия: "+el("stage6Mode").selectedOptions[0].textContent+"\nУникальных колонок: "+cols.length+" из "+count+"\nСтоимость: "+(cols.length*price)+" ₽ / бюджет "+budget+" ₽\nДубликатов: "+(cols.length-new Set(cols.map(c=>c.join(""))).size)+"\nИсторическая калибровка: "+cal.n+" матчей (без текущего номера).\n\n"+columnLines.join("\n")+(cols.length<count?"\nНе удалось набрать запрошенное число уникальных колонок.":"");
 }catch(e){box.textContent=e.message;}
};
window.stage6Compare=async function(){
 const box=el("stage6CompareReport"),btn=el("stage6CompareButton");btn.disabled=true;
 try{
 const all=history(),split=Math.floor(all.length*0.8),test=all.slice(split);
 if(split<30||test.length<5)throw Error("Недостаточно полных датированных тиражей: нужно минимум 30 для обучения и 5 для теста.");
 const modes=["random","market","favorite","calibrated","diverse"],labels=["Равномерный случайный","Рыночные вероятности","Усиление фаворитов","Историческая калибровка","Калибровка + разнообразие"];
 const totals=modes.map(()=>({hits:0,max:0,sets10:0,cols:0,sets:0}));
 const repeats=20;
 for(let di=split;di<all.length;di++){
  const d=all[di],cal=factors(all.slice(0,di));
  for(let k=0;k<modes.length;k++)for(let run=0;run<repeats;run++){
   const cols=build(d.matches,20,modes[k],cal.f,rng((di+1)*1000003+(run+1)*9176));
   let max=0;for(const col of cols){const hits=col.reduce((n,v,i)=>n+(v===outcome(d.matches[i].result)?1:0),0);totals[k].hits+=hits;totals[k].cols++;max=Math.max(max,hits);}
   totals[k].max+=max;totals[k].sets10+=max>=10?1:0;totals[k].sets++;
  }
  if((di-split)%5===0){box.textContent="Проверено "+(di-split+1)+" из "+test.length;await new Promise(r=>setTimeout(r,0));}
 }
 box.textContent="СРАВНЕНИЕ ГЕНЕРАТОРОВ\nОбучение: первые "+split+" тиражей; тест: последние "+test.length+". Калибровка только по предыдущим тиражам.\n20 уникальных колонок × 50 ₽ = 1000 ₽ на набор. Повторов: "+repeats+" на тираж.\n\n"+totals.map((t,i)=>labels[i]+": среднее попаданий "+(t.hits/(t.cols||1)).toFixed(3)+"/15; средний максимум "+(t.max/(t.sets||1)).toFixed(3)+"/15; наборов с 10+ "+(100*t.sets10/(t.sets||1)).toFixed(2)+"%.").join("\n\n")+"\n\nВиртуальный тест, не оценка доходности. Исторические результаты не гарантируют будущих.";
 }catch(e){box.textContent=e.message;}finally{btn.disabled=false;}
};
})();
