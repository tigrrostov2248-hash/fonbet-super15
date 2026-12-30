(function(root){
"use strict";
const SIGNS=["1","X","2"];
function normalizeName(value){return String(value||"").toLowerCase().normalize("NFKC").replace(/[–—-]/g," ").replace(/[^\\p{L}\\p{N}]+/gu," ").trim().replace(/\\s+/g," ");}
function normalizeResult(value){const result=String(value==null?"":value).trim().toUpperCase();return SIGNS.includes(result)?result:null;}
function evaluate(record,draw){
 const matches=Array.isArray(draw&&draw.matches)?draw.matches:[];
 const entries=Array.isArray(record&&record.entries)?record.entries:[];
 let checked=0,hits=0,secondHits=0,secondChecked=0;
 const items=entries.map((entry,index)=>{
  const actualMatch=matches[index];
  const matched=!!(actualMatch&&normalizeName(entry.name)&&normalizeName(entry.name)===normalizeName(actualMatch.name));
  const actual=matched?normalizeResult(actualMatch.result):null;
  const primary=normalizeResult(entry.sign),second=normalizeResult(entry.second);
  const valid=!!(actual&&matched);
  if(valid){checked++;if(primary===actual)hits++;if(second){secondChecked++;if(second===actual)secondHits++;}}
  return {index:index+1,name:String(entry.name||""),actual,primary,second,checked:valid,hit:valid?primary===actual:null,secondHit:valid&&second?second===actual:null};
 });
 return {items,checked,hits,secondChecked,secondHits,accuracy:checked?hits/checked:null,secondAccuracy:secondChecked?secondHits/secondChecked:null,complete:checked===15};
}
function compute(records,resolveDraw){
 const source=Array.isArray(records)?records:[];
 const rows=[];
 let checkedMatches=0,primaryHits=0,secondChecked=0,secondHits=0,completeForecasts=0,partialForecasts=0,pendingForecasts=0;
 for(const record of source){
  const draw=typeof resolveDraw==="function"?resolveDraw(record):null;
  if(!draw){pendingForecasts++;continue;}
  const result=evaluate(record,draw);
  if(!result.checked){pendingForecasts++;continue;}
  checkedMatches+=result.checked;primaryHits+=result.hits;secondChecked+=result.secondChecked;secondHits+=result.secondHits;
  if(result.complete)completeForecasts++;else partialForecasts++;
  rows.push({drawNumber:String(record.drawNumber||draw.number||"—"),createdAt:record.createdAt||null,checked:result.checked,hits:result.hits,accuracy:result.accuracy,secondChecked:result.secondChecked,secondHits:result.secondHits,secondAccuracy:result.secondAccuracy,complete:result.complete});
 }
 return {totalForecasts:source.length,checkedForecasts:completeForecasts+partialForecasts,completeForecasts,partialForecasts,pendingForecasts,checkedMatches,primaryHits,primaryAccuracy:checkedMatches?primaryHits/checkedMatches:null,secondChecked,secondHits,secondAccuracy:secondChecked?secondHits/secondChecked:null,rows:rows.reverse()};
}
const api={normalizeName,normalizeResult,evaluate,compute};
if(typeof module!=="undefined"&&module.exports)module.exports=api;
if(root)root.TotoForecastStatistics=api;
})(typeof window!=="undefined"?window:globalThis);
