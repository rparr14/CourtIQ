import fs from 'node:fs';import{extractSummary}from'../../src/seasonFeatures.mjs';
const root='C:/Users/lion3/Documents/CourtIQ';const c=JSON.parse(fs.readFileSync(root+'/data/features/2026-27-live/contexts.json','utf8'));
let bad=0,total=0,examples=[];
for(const context of Object.values(c)){
 const s=JSON.parse(fs.readFileSync(root+'/data/raw/espn-2026-27/summary-'+context.id+'.json','utf8'));if(!s.header.competitions[0].status.type.completed)continue;
 const {audit}=extractSummary(s,context);if(audit.backwards||audit.invalidScore||!audit.finalMatch)continue;
 for(const team of s.boxscore.players??[]){
  const actual={fgm:0,fga:0,ftm:0,fta:0};
  for(const a of team.statistics[0].athletes??[]){if(a.didNotPlay)continue;const m=Object.fromEntries(team.statistics[0].labels.map((k,i)=>[k,a.stats?.[i]]));for(const [k,cols]of[['FG',['fgm','fga']],['FT',['ftm','fta']]]){const p=String(m[k]??'0-0').split('-').map(Number);actual[cols[0]]+=p[0]||0;actual[cols[1]]+=p[1]||0;}}
  // ESPN's individual totals omit missed heaves; PBP includes team attempts.
  actual.fga+=(s.plays??[]).filter(p=>p.team?.id===team.team.id&&/Heave/i.test(p.type?.text??'')&&!p.scoringPlay).length;
  const got=audit.totals[team.team.id];total++;
  if(Object.keys(actual).some(k=>got[k]!==actual[k])){bad++;if(examples.length<5)examples.push({id:context.id,team:team.team.id,actual,got});}
 }
}
console.log(JSON.stringify({total,bad,examples},null,2));

