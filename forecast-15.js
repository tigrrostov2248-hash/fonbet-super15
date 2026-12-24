(function(){
"use strict";
function validVector(a){
 if(!Array.isArray(a)||a.length!==3)return false;
 const values=a.map(Number),sum=values.reduce((x,y)=>x+y,0);
 return values.every(v=>Number.isFinite(v)&&v>=0&&v<=100)&&sum>=90&&sum<=110;
}
function normalize(a){const values=a.map(Number),sum=values.reduce((x,y)=>x+y,0);return values.map(v=>v/sum);}
function build(rows){
 if(!Array.isArray(rows)||rows.length!==15)return {ok:false,error:"Для прогноза нужны ровно 15 матчей."};
 const entries=[],missing=[];
 rows.forEach((match,index)=>{
  const sources=[];
  for(const [key,label] of [["b","Bookmaker"],["p","Pinnacle"],["pool","Pool"]]){
   if(validVector(match?.[key]))sources.push({label,values:normalize(match[key])});
  }
  if(!sources.length){missing.push(index+1);return;}
  const probs=[0,1,2].map(j=>sources.reduce((sum,source)=>sum+source.values[j],0)/sources.length);
  const order=probs.map((prob,j)=>({prob,j})).sort((a,b)=>b.prob-a.prob);
  entries.push({
   index:index+1,name:String(match?.name||("Матч "+(index+1))),
   probs,sign:["1","X","2"][order[0].j],second:["1","X","2"][order[1].j],
   confidence:order[0].prob,margin:order[0].prob-order[1].prob,
   sources:sources.map(source=>source.label),pinnacle:sources.some(source=>source.label==="Pinnacle")
  });
 });
 if(missing.length)return {ok:false,error:"Не хватает корректных вероятностей для матчей: "+missing.join(", ")+". Прогноз не сформирован частично.",missing};
 return {ok:true,entries,method:"Равное среднее нормализованных доступных источников (Pool, Bookmaker, Pinnacle)",createdAt:new Date().toISOString()};
}
if(typeof module!=="undefined"&&module.exports)module.exports={validVector,build};
if(typeof window!=="undefined")window.TotoForecast15={validVector,build};
})();