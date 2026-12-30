#!/usr/bin/env node
"use strict";
const fs=require("node:fs");
const path=require("node:path");
const research=require("../forecast-team-history.js");
const file=path.join(__dirname,"..","super15-data.json");
const archive=JSON.parse(fs.readFileSync(file,"utf8"));
if(archive.source!=="Super15"||!Array.isArray(archive.draws))throw new Error("Invalid Super15 archive.");
const report=research.run(archive.draws,{minTeamMatches:3,weights:[0.1,0.2,0.3]});
console.log(JSON.stringify(report,null,2));
if(!report.completedDraws||!report.evaluatedMatches)throw new Error("No eligible completed historical matches.");
if(report.teamCoverage===0)throw new Error("No exact team-history matches available; do not activate this feature.");
