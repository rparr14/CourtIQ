import fs from 'node:fs';
import {extractSummary,FEATURE_NAMES} from '../../src/seasonFeatures.mjs';
const root='C:/Users/lion3/Documents/CourtIQ';
const dir=root+'/data/features/2026-27-live';
const contexts=JSON.parse(fs.readFileSync(dir+'/contexts.json','utf8'));
const events=JSON.parse(fs.readFileSync(root+'/data/raw/espn-2026-27/events.json','utf8'));
const rows=[],audit=[];
const checkpoints=[...Array.from({length:16},(_,i)=>i*180),2760,2820,2850,2870].sort((a,b)=>a-b);
for(const event of events){
 const context=contexts[event.id];if(!context||context.day>='2026-11-09'||!event.status.type.completed)continue;
 const summary=JSON.parse(fs.readFileSync(root+'/data/raw/espn-2026-27/summary-'+event.id+'.json','utf8'));
 const result=extractSummary(summary,context,{checkpoints});
 const sides=event.competitions[0].competitors;const winner=Number(sides.find(t=>t.homeAway==='home').score)>Number(sides.find(t=>t.homeAway==='away').score)?1:0;
 const stats=result.states.at(-1)?.stats;
 // Eventual score validation only decides inclusion; it never fills earlier states.
 audit.push({id:event.id,day:context.day,...result.audit,states:result.states.length});
 if(!result.audit.finalMatch||result.audit.backwards||result.audit.invalidScore||result.audit.shootingMismatch||result.audit.plays<100)continue;
 for(const state of result.states)rows.push({...state,y:winner});
}
fs.writeFileSync(dir+'/states.json',JSON.stringify({featureNames:FEATURE_NAMES,rows,audit}));
console.log(JSON.stringify({games:new Set(rows.map(r=>r.gameId)).size,states:rows.length,excluded:audit.filter(a=>!a.finalMatch||a.backwards||a.invalidScore),coverage:{possession:rows.filter(r=>!r.features[10]).length/rows.length,lineup:rows.filter(r=>!r.features[11]).length/rows.length,injury:rows.filter(r=>!r.features[12]).length/rows.length},features:FEATURE_NAMES.map((name,i)=>({name,min:Math.min(...rows.map(r=>r.features[i])),max:Math.max(...rows.map(r=>r.features[i]))}))},null,2));

