"use strict";
const test=require("node:test");
const assert=require("node:assert/strict");
const api=require("../provider-dashboard.js");
test("normalizes Cyrillic and Latin team names",()=>{
 assert.equal(api.normalizeName("Астон Вилла"),"aston villa");
 assert.equal(api.normalizeName("Liverpool FC"),"liverpool");
});
test("converts decimal odds to no-vig 1X2 probabilities",()=>{
 const p=api.oddsToProbabilities([2,4,4]);
 assert.ok(Math.abs(p[0]-50)<0.001);
 assert.ok(Math.abs(p[1]-25)<0.001);
 assert.ok(Math.abs(p[2]-25)<0.001);
});
test("requires valid three-way vectors",()=>{
 assert.equal(api.validVector([40,30,30]),true);
 assert.equal(api.validVector([40,30]),false);
 assert.equal(api.validVector([40,30,10]),false);
});
test("matches a unique fixture by both teams and kickoff",()=>{
 const match={name:"Астон Вилла — Ливерпуль",startAt:"2026-12-30T20:15:00Z"};
 const events=[{eventId:"1",home:"Aston Villa",away:"Liverpool",starts:"2026-12-30T20:15:00Z",probabilities:[38,25,37],odds:[2.5,4,2.5]}];
 assert.deepEqual(api.splitTeams(match),["Астон Вилла","Ливерпуль"]);
 assert.equal(api.similarity("Астон Вилла","Aston Villa"),1);
 assert.equal(api.sameKickoff(match.startAt,events[0].starts),true);
 assert.equal(api.validVector(events[0].probabilities),true);
 const result=api.matchPinnapi(match,events,new Set());
 assert.equal(result.status,"matched");
 assert.equal(result.event.eventId,"1");
});
test("does not match when kickoff is outside the four-hour window",()=>{
 const match={name:"Астон Вилла — Ливерпуль",startAt:"2026-12-30T20:15:00Z"};
 const events=[{eventId:"1",home:"Aston Villa",away:"Liverpool",starts:"2026-12-31T02:00:00Z",probabilities:[38,25,37],odds:[2.5,4,2.5]}];
 assert.equal(api.matchPinnapi(match,events,new Set()).status,"not-found");
});
test("does not guess between duplicate matching fixtures",()=>{
 const match={name:"Астон Вилла — Ливерпуль",startAt:"2026-12-30T20:15:00Z"};
 const event={home:"Aston Villa",away:"Liverpool",starts:"2026-12-30T20:15:00Z",probabilities:[38,25,37],odds:[2.5,4,2.5]};
 const result=api.matchPinnapi(match,[{...event,eventId:"1"},{...event,eventId:"2"}],new Set());
 assert.equal(result.status,"ambiguous");
});
test("builds a report without substituting missing sources",()=>{
 const toto={updatedAt:"2026-12-30T10:00:00Z",draws:[{number:81,status:"active",matches:[{order:1,name:"Астон Вилла — Ливерпуль",bookmaker:[38,25,37],pool:[35,30,35],odds:[2.5,4,2.5],startAt:"2026-12-30T20:15:00Z"}]}]};
 const pinn={capturedAt:new Date().toISOString(),stale:false,events:[]};
 const report=api.buildReport(toto,pinn);
 assert.equal(report.summary.matches,1);
 assert.equal(report.summary.bookmaker,1);
 assert.equal(report.summary.pool,1);
 assert.equal(report.summary.pinnacle,1);
 assert.equal(report.summary.pinnapi,0);
 assert.equal(report.rows[0].pinnapi,null);
});

test("shows the complete active TotoBrief draw in provider detail",()=>{
 const draw={number:81,status:"active",matches:[{order:1,name:"Home — Away",bookmaker:[40,30,30],odds:[2,3,4],eventId:123,customField:{x:1}}]};
 const detail=api.buildProviderDetail("TotoBrief",{toto:{updatedAt:"2026-12-30T10:00:00Z",draws:[draw]}});
 assert.equal(detail.draw.number,81);
 assert.equal(detail.draw.matches[0].customField.x,1);
});
test("includes PinnAPI raw event fields related to draw matches",()=>{
 const match={name:"Aston Villa — Liverpool",startAt:"2026-12-30T20:00:00Z"};
 const event={eventId:"abc",home:"Aston Villa",away:"Liverpool",starts:"2026-12-30T20:30:00Z",odds:[2,3,4],probabilities:[40,30,30],extraMarket:"visible"};
 const detail=api.buildProviderDetail("PinnAPI",{toto:{draws:[{status:"active",matches:[match]}]},pinn:{provider:"pinnapi",capturedAt:"2026-12-30T19:00:00Z",events:[event],eventCount:1,sportStatus:[]}});
 assert.equal(detail.drawMatches[0].candidates[0].event.extraMarket,"visible");
 assert.equal(detail.drawMatches[0].candidateCount,1);
});
test("does not claim unavailable providers have a public raw snapshot",()=>{
 const detail=api.buildProviderDetail("GOAL API",{toto:{draws:[]}});
 assert.equal(detail.available,false);
 assert.match(detail.detail,/публичном файле сайта/);
});
