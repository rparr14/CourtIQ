import fs from 'node:fs';
import{extractSummary}from'../../src/seasonFeatures.mjs';
const dir='C:/Users/lion3/Documents/CourtIQ/data/features/2026-27-live';
const contexts=JSON.parse(fs.readFileSync(dir+'/contexts.json','utf8'));
const slate=JSON.parse(fs.readFileSync('public/data/tonight.json','utf8').replace(/^\uFEFF/,''));
const selected={};
for(const game of slate.games){
 const c=contexts[game.id];if(!c)throw Error('Missing season context '+game.id);
 const fake={header:{id:game.id,competitions:[{competitors:[{id:c.teams.home.id,homeAway:'home',score:'0'},{id:c.teams.away.id,homeAway:'away',score:'0'}]}]},plays:[]};
 c.pregame=extractSummary(fake,c).states[0];
 if(!c.pregame)throw Error('Missing pregame features');
 selected[game.id]=c;
}
fs.writeFileSync('src/season-contexts.json',JSON.stringify(selected));
fs.writeFileSync('public/data/season-contexts.json',JSON.stringify(selected));
console.log('Exported',Object.keys(selected).length,'game contexts with strictly earlier-date player histories');
