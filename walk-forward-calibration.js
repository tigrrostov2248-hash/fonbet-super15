// Research only: chronological calibration of bookmaker probabilities.
// Input must be ordered by draw date; each draw is scored before its results enter history.
(function(root,factory){const api=factory();if(typeof module==="object"&&module.exports)module.exports=api;else root.TotoCalibration=api;})(typeof window!=="undefined"?window:globalThis,function(){
  const outcomes=["1","X","2"];
  function probabilities(values){
    if(!Array.isArray(values)||values.length!==3||values.some(v=>typeof v!=="number"||!Number.isFinite(v)||v<0||v>100))return null;
    const sum=values.reduce((a,b)=>a+b,0);
    if(sum<90||sum>110)return null;
    const normalized=values.map(v=>v/sum);
    return Math.abs(normalized.reduce((a,b)=>a+b,0)-1)<=1e-12?normalized:null;
  }
  function score(p,result){
    const i=outcomes.indexOf(result);
    if(!p||i<0)return null;
    const max=Math.max(...p);
    return {brier:p.reduce((s,v,j)=>s+(v-(j===i?1:0))**2,0),
      logLoss:-Math.log(Math.max(p[i],1e-15)),correct:p[i]===max?1:0};
  }
  function summarize(rows){
    if(!rows.length)return {n:0};
    const n=rows.length;
    return {n,brier:rows.reduce((s,r)=>s+r.brier,0)/n,logLoss:rows.reduce((s,r)=>s+r.logLoss,0)/n,top1:rows.reduce((s,r)=>s+r.correct,0)/n};
  }
  function dateKey(value){
    if(typeof value!=="string")return null;
    const match=value.match(/^(\d{4}-\d{2}-\d{2})(?:$|T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$)/);
    if(!match||!Number.isFinite(Date.parse(value)))return null;
    return match[1];
  }
  function run(draws){
    const valid=draws.map(draw=>({draw,date:dateKey(draw&&draw.date)})).filter(item=>item.date&&Array.isArray(item.draw.matches));
    // Same-calendar-date draws are evaluated as one batch: no intraday ordering assumed.
    const dates=[...new Set(valid.map(item=>item.date))].sort();
    const rows=[],byOutcome=outcomes.map(()=>[]);let skipped=draws.length-valid.length;
    for(const date of dates){
      for(const item of valid.filter(item=>item.date===date)){
        const d=item.draw;
        for(const m of d.matches){
          const p=probabilities(m&&m.bookmaker),i=outcomes.indexOf(m&&m.result);
          if(!p||i<0){skipped++;continue;}
          rows.push({date,...score(p,m.result)});
          p.forEach((v,j)=>byOutcome[j].push({p:v,actual:i===j?1:0}));
        }
      }
    }
    const calibration=byOutcome.map((items,j)=>{
      const bins=Array.from({length:10},()=>[]);
      items.forEach(x=>bins[Math.min(9,Math.floor(x.p*10))].push(x));
      return {outcome:outcomes[j],bins:bins.map((b,k)=>({lower:k/10,upper:(k+1)/10,n:b.length,mean:b.length?b.reduce((s,x)=>s+x.p,0)/b.length:null,frequency:b.length?b.reduce((s,x)=>s+x.actual,0)/b.length:null}))};
    });
    return {summary:summarize(rows),skipped,calibration,rows};
  }
  return {probabilities,score,summarize,dateKey,run};
});
