(function(){
"use strict";
function validVector(a){
 if(!Array.isArray(a)||a.length!==3)return false;
 const values=a.map(Number),sum=values.reduce((x,y)=>x+y,0);
 return values.every(v=>Number.isFinite(v)&&v>=0&&v<=100)&&sum>=90&&sum<=110;
}
function normalize(a){const values=a.map(Number),sum=values.reduce((x,y)=>x+y,0);return values.map(v=>v/sum);}
function oddsToProbabilities(odds){
 if(!Array.isArray(odds)||odds.length!==3)return [];
 const prices=odds.map(Number);
 if(prices.some(value=>!Number.isFinite(value)||value<=1||value>=1000))return [];
 const implied=prices.map(value=>1/value),sum=implied.reduce((a,b)=>a+b,0);
 if(!Number.isFinite(sum)||sum<=0)return [];
 return implied.map(value=>Number((100*value/sum).toFixed(6)));
}
function parseTime(value){if(!value)return null;const t=Date.parse(value);return Number.isFinite(t)?t:null;}
function sourceIsPreMatch(match,key){
 const captured=parseTime(match?.[key+"CapturedAt"]||match?.quoteCapturedAt);
 const kickoff=parseTime(match?.startAt||match?.kickoffAt);
 return captured!==null&&kickoff!==null&&captured<kickoff;
}
function build(rows){
 if(!Array.isArray(rows)||rows.length!==15)return {ok:false,error:"Для прогноза нужны ровно 15 матчей."};
 const entries=[],missing=[],unverified=[];
 rows.forEach((match,index)=>{
  const sources=[];
  for(const [key,label] of [["b","Bookmaker"],["p","Pinnacle"]]){
   if(validVector(match?.[key]))sources.push({label,values:normalize(match[key]),preMatchVerified:sourceIsPreMatch(match,key)});
  }
  if(!sources.length){missing.push(index+1);return;}
  const probs=[0,1,2].map(j=>sources.reduce((sum,source)=>sum+source.values[j],0)/sources.length);
  const order=probs.map((prob,j)=>({prob,j})).sort((a,b)=>b.prob-a.prob);
  const preMatchVerified=sources.length>0&&sources.every(source=>source.preMatchVerified);
  if(!preMatchVerified)unverified.push(index+1);
  entries.push({
   index:index+1,name:String(match?.name||("Матч "+(index+1))),
   probs,sign:["1","X","2"][order[0].j],second:["1","X","2"][order[1].j],
   confidence:order[0].prob,margin:order[0].prob-order[1].prob,
   sources:sources.map(source=>source.label),
   pinnacle:sources.some(source=>source.label==="Pinnacle"),
   pinnacleStatus:String(match?.pStatus || (validVector(match?.p) ? "Есть Pinnacle" : "Статус не проверен")),
   preMatchVerified
  });
 });
 if(missing.length)return {ok:false,error:"Не хватает корректных вероятностей Bookmaker/Pinnacle для матчей: "+missing.join(", ")+". Прогноз не сформирован частично.",missing};
 const verifiedCount=entries.filter(x=>x.preMatchVerified).length;
 return {
  ok:true,entries,verifiedPreMatchCount:verifiedCount,
  backtestEligible:verifiedCount===15,
  unverifiedMatches:unverified,
  method:"Равное среднее нормализованных Bookmaker/Pinnacle; Pool исключён из прогнозных вероятностей.",
  warning:verifiedCount===15?null:"Временные отметки котировок до начала матчей не подтверждены для всех 15 матчей. Прогноз предварительный и не допускается к честному предматчевому бэктесту.",
  createdAt:new Date().toISOString()
 };
}
if(typeof module!=="undefined"&&module.exports)module.exports={validVector,build,sourceIsPreMatch,oddsToProbabilities};
if(typeof window!=="undefined")window.TotoForecast15={validVector,build,sourceIsPreMatch,oddsToProbabilities};
})();