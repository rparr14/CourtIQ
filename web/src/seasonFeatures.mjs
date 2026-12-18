// Shared offline/live feature extraction. Feed order is authoritative; do not
// sort provider sequence numbers or use end-of-game box-score statistics.
export const FEATURE_NAMES=['pregame_strength','score_time','possession','quarter_fouls','player_foul_trouble','current_lineup_strength','out_rotation_impact','uncertain_rotation_minutes','current_shooting','free_throw_shooting','possession_unknown','lineup_unknown','injury_unknown'];
export function clockSeconds(value){
  const s=String(value??'');const m=s.match(/^(\d{1,2}):(\d{1,2}(?:\.\d+)?)$/);
  if(m)return Number(m[2])<60?Number(m[1])*60+Number(m[2]):null;
  return /^\d{1,2}(?:\.\d+)?$/.test(s)&&Number(s)<60?Number(s):null;
}
const norm=n=>String(n??'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/\b(jr|sr|ii|iii|iv)\b/g,'').replace(/[^a-z0-9]/g,'');
export function extractSummary(summary,context,{current=false,checkpoints=null}={}){
  const competition=summary?.header?.competitions?.[0];
  if(summary?.header?.id!==context.id||!competition)return {states:[],audit:{error:'Game identity mismatch'}};
  const home=context.teams.home.id,away=context.teams.away.id;
  if(competition.competitors?.find(t=>t.homeAway==='home')?.id!==home||competition.competitors?.find(t=>t.homeAway==='away')?.id!==away)return {states:[],audit:{error:'Team identity mismatch'}};
  const opponent=id=>id===home?away:home;
  const stats=Object.fromEntries([home,away].map(id=>[id,{fgm:0,fga:0,three:0,ftm:0,fta:0,orb:0,tov:0,fouls:0,quarterFouls:0}]));
  const floor={[home]:new Set(),[away]:new Set()},valid={[home]:true,[away]:true},pf={},players={...context.players},names={},feedFloor={};
  for(const block of summary.boxscore?.players??[]){
    const tid=String(block.team?.id);if(!stats[tid])continue;
    feedFloor[tid]=[];
    for(const a of block.statistics?.[0]?.athletes??[]){
      const id=String(a.athlete.id);players[id]={...players[id],id,name:a.athlete.displayName,teamId:tid,eff36:players[id]?.eff36??20};names[norm(a.athlete.displayName)]=id;
      if(a.starter)floor[tid].add(id);if(a.active)feedFloor[tid].push(id);
    }
    if(floor[tid].size!==5)valid[tid]=false;
  }
  const availability={};
  for(const side of ['home','away']){
    const team=context.teams[side],tid=team.id;let entries=team.injuries??[];let source='Archived NBA report';let known=team.submitted&&!team.identityIncomplete;
    const live=current?(summary.injuries??[]).find(x=>String(x.team?.id)===tid):null;
    if(live&&Array.isArray(live.injuries)){
      entries=live.injuries.map(x=>({id:String(x.athlete?.id??names[norm(x.athlete?.displayName)]??''),name:x.athlete?.displayName,status:x.status,reason:x.details?.type}));source='ESPN current injury list';known=true;
    }
    let out=0,uncertain=0;const listed=[];let missing=false;
    const minutes=Object.fromEntries((team.roster??[]).map(p=>[p.id,p.minutes]));
    for(const entry of entries){
      const info=players[entry.id];const minutesPrior=minutes[entry.id]??0;
      if(!entry.id)missing=true;
      const status=String(entry.status??'');
      if(status==='Out')out+=minutesPrior/240*(info?.eff36??20);
      if(['Questionable','Doubtful','Probable','Day-To-Day'].includes(status))uncertain+=minutesPrior;
      listed.push({...entry,rotationMinutes:minutesPrior});
    }
    availability[tid]={out,uncertain,known:known&&!missing,source,reportAt:team.reportAt,entries:listed};
  }
  let period=1,lastElapsed=0,h=0,a=0,possession=null,playId=null,backwards=false,invalidScore=false;
  let cutIndex=0;const cuts=checkpoints??[],states=[];
  const snapshot=(elapsed,allowFeedFloor=false)=>{
    if(elapsed<0||elapsed>=2880)return null; // regulation model only
    const secondsRemaining=2880-elapsed,r=Math.max(1,secondsRemaining)/2880,w=Math.sqrt(r),root=Math.sqrt(r);
    const lineup={},strength={},risk={};let lineupKnown=true;
    for(const tid of [home,away]){
      const useFeed=allowFeedFloor&&feedFloor[tid]?.length===5;
      const ids=useFeed?feedFloor[tid]:[...floor[tid]];
      const reliable=useFeed||(valid[tid]&&ids.length===5);
      if(!reliable)lineupKnown=false;
      lineup[tid]={known:reliable,source:useFeed?'Feed-reported on court':'Reconstructed substitutions',players:ids.map(id=>({...players[id],personalFouls:pf[id]??0}))};
      strength[tid]=reliable?ids.reduce((s,id)=>s+(players[id]?.eff36??20),0)/5:20;
      risk[tid]=Object.entries(pf).filter(([id])=>players[id]?.teamId===tid).reduce((s,[id,f])=>s+Math.max(f-3,0)*(players[id]?.eff36??20)/20,0);
    }
    const H=stats[home],A=stats[away],ih=availability[home],ia=availability[away];
    const efg=S=>(S.fgm+.5*S.three+20*.54)/(S.fga+20);
    const ft=S=>(S.ftm+10*.78)/(S.fta+10);
    const p=Math.max(.01,Math.min(.99,context.priorHome/100));
    const features=[Math.log(p/(1-p))*w,(h-a)/root,(possession===home?1:possession===away?-1:0)/Math.sqrt(secondsRemaining/60+1),(A.quarterFouls-H.quarterFouls)*w,(risk[away]-risk[home])*w,(lineupKnown?strength[home]-strength[away]:0)*w,(ih.known&&ia.known?ia.out-ih.out:0)*w,(ih.known&&ia.known?ia.uncertain-ih.uncertain:0)*w,(efg(H)-efg(A))*w,(ft(H)-ft(A))*w,possession===null?1:0,lineupKnown?0:1,ih.known&&ia.known?0:1];
    const q=elapsed===0?1:Math.ceil(elapsed/720),quarterRemaining=q*720-elapsed;
    return {gameId:context.id,day:context.day,homeId:home,awayId:away,home:h,away:a,elapsed,secondsRemaining,period:q,clock:Math.floor(quarterRemaining/60)+':'+String(Math.floor(quarterRemaining%60)).padStart(2,'0'),playId,features,lineup,availability,possession,stats:structuredClone(stats),shooting:{home:efg(H),away:efg(A)},estimatedPossessions:{home:H.fga-H.orb+H.tov+.44*H.fta,away:A.fga-A.orb+A.tov+.44*A.fta}};
  };
  const plays=summary.plays??[];
  for(const play of plays){
    const q=play.period?.number,seconds=clockSeconds(play.clock?.displayValue);
    if(!q||seconds===null||seconds>(q<=4?720:300))continue;
    const elapsed=q<=4?(q-1)*720+720-seconds:2880+(q-5)*300+300-seconds;
    if(elapsed<lastElapsed){backwards=true;break;}
    while(cutIndex<cuts.length&&cuts[cutIndex]<elapsed){
      const cutoff=cuts[cutIndex++];if(cutoff-lastElapsed<=90){const s=snapshot(cutoff);if(s)states.push(s);}
    }
    if(q!==period){stats[home].quarterFouls=0;stats[away].quarterFouls=0;period=q;possession=null;}
    const tid=String(play.team?.id??''),S=stats[tid],text=play.type?.text??'',detail=play.text??'',ids=(play.participants??[]).map(p=>String(p.athlete?.id??''));
    if(typeof play.homeScore==='number'&&typeof play.awayScore==='number'){
      if(play.homeScore<h||play.awayScore<a)invalidScore=true;
      h=play.homeScore;a=play.awayScore;
    }
    if(S&&/Substitution/i.test(text)){
      const [incoming,outgoing]=ids;
      if(!incoming||!outgoing||!floor[tid].has(outgoing)||floor[tid].has(incoming))valid[tid]=false;
      if(outgoing)floor[tid].delete(outgoing);if(incoming)floor[tid].add(incoming);
    }else{
      // A recorded participant outside the reconstructed five signals missing
      // substitution coverage. Do not guess which teammate left the floor.
      for(const id of ids){const t=players[id]?.teamId;if(stats[t]&&!floor[t].has(id))valid[t]=false;}
      if(S){
        const isFT=/Free Throw/i.test(text),isFG=play.shootingPlay&&!isFT;
        if(isFT){S.fta++;const made=play.scoringPlay||/\bmakes\b/i.test(detail);if(made)S.ftm++;const m=text.match(/(\d+) of (\d+)/);possession=m&&m[1]===m[2]?(made?opponent(tid):null):tid;}
        else if(isFG){S.fga++;if(play.scoringPlay){S.fgm++;if(play.scoreValue===3)S.three++;possession=opponent(tid);}else possession=null;}
        if(/Offensive Rebound/i.test(text)){if(ids[0])S.orb++;possession=tid;}
        if(/Defensive Rebound/i.test(text))possession=tid;
        if(/Turnover|Violation.*Shot Clock/i.test(text)){S.tov++;possession=opponent(tid);}
        if(/foul|charge/i.test(text)&&!/technical|violation|turnover/i.test(text)){S.fouls++;S.quarterFouls++;if(ids[0])pf[ids[0]]=(pf[ids[0]]??0)+1;possession=/offensive|charge/i.test(text)?opponent(tid):possession;}
        if(/Jumpball/i.test(text))possession=tid;
      }
    }
    if(/End Period|End Game/i.test(text))possession=null;
    lastElapsed=elapsed;playId=play.id;
  }
  while(cutIndex<cuts.length&&cuts[cutIndex]<=lastElapsed){const cutoff=cuts[cutIndex++];if(cutoff-lastElapsed<=90){const s=snapshot(cutoff);if(s)states.push(s);}}
  if(!checkpoints){
    const header=competition.status;const hs=header?.period,cs=clockSeconds(header?.displayClock);const he=hs&&cs!==null?(hs-1)*720+720-cs:null;
    const headerSides=competition.competitors??[];
    const same=he===lastElapsed&&Number(headerSides.find(t=>t.homeAway==='home')?.score)===h&&Number(headerSides.find(t=>t.homeAway==='away')?.score)===a;
    const s=snapshot(lastElapsed,current&&same);if(s)states.push(s);
  }
  const finalSides=competition.competitors??[];
  const finalMatch=Number(finalSides.find(t=>t.homeAway==='home')?.score)===h&&Number(finalSides.find(t=>t.homeAway==='away')?.score)===a;
  let shootingMismatch=false;
  if(competition.status?.type?.completed){
    for(const team of summary.boxscore?.players??[]){
      const actual={fgm:0,fga:0,ftm:0,fta:0};
      for(const athlete of team.statistics?.[0]?.athletes??[]){
        if(athlete.didNotPlay)continue;
        const labels=team.statistics[0].labels??[];const values=Object.fromEntries(labels.map((k,i)=>[k,athlete.stats?.[i]]));
        for(const [key,columns]of[['FG',['fgm','fga']],['FT',['ftm','fta']]]){const v=String(values[key]??'0-0').split('-').map(Number);actual[columns[0]]+=v[0]||0;actual[columns[1]]+=v[1]||0;}
      }
      actual.fga+=plays.filter(p=>p.team?.id===team.team.id&&/Heave/i.test(p.type?.text??'')&&!p.scoringPlay).length;
      const total=stats[String(team.team.id)];if(total&&Object.keys(actual).some(k=>actual[k]!==total[k]))shootingMismatch=true;
    }
  }
  const audit={backwards,invalidScore,finalMatch,shootingMismatch,plays:plays.length,lastElapsed,totals:structuredClone(stats)};
  return {states:backwards||invalidScore?[]:states,audit};
}
