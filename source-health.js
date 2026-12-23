/* Read-only source health. No cross-source substitution. */
(function(){
"use strict";
function normalizeName(value){return String(value||"").toLowerCase().replace(/[ё]/g,"е").replace(/^(?:фк|футбольный клуб|fc|cf|sc|club)\\s+/i,"").replace(/[^a-zа-я0-9]/g,"");}\nfunction similarity(a,b){a=normalizeName(a);b=normalizeName(b);if(a===b)return 1;if(!a||!b)return 0;if(Math.min(a.length,b.length)>=4&&(a.includes(b)||b.includes(a)))return 1;let prev=Array.from({length:b.length+1},(_,i)=>i);for(let i=1;i<=a.length;i++){let diagonal=prev[0];prev[0]=i;for(let j=1;j<=b.length;j++){const above=prev[j];prev[j]=Math.min(prev[j]+1,prev[j-1]+1,diagonal+(a[i-1]===b[j-1]?0:1));diagonal=above;}}return 1-prev[b.length]/Math.max(a.length,b.length);}
