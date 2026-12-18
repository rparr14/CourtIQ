import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import { parseScores, type Score } from './scores';
import { modelChance, formatChance } from './liveModel';
import { CalculationBreakdown } from './CalculationBreakdown';
import { seasonChance } from './seasonModel';
import { extractSummary } from './seasonFeatures.mjs';
import { predictSeason } from './seasonPredict.mjs';
import { SeasonEvaluation } from './SeasonDetails';
import contextData from './season-contexts.json';
const seasonContexts=contextData as Record<string,any>;

type Team = {id:string;name:string;city:string;abbreviation:string;color:string;probability:number|null;record?:string};
type Game = {id:string;date:string;venue:string;away:Team;home:Team;source:string};
type Slate = {date:string;fetchedAt:string;source:string;sourceUrl:string;games:Game[]};
const formatDate = (date:string) => new Intl.DateTimeFormat('en-US',{month:'long',day:'numeric',year:'numeric',timeZone:'America/Chicago'}).format(new Date(date+'T12:00:00Z'));

function TeamSide({team,home,score,probability,label,final}:{team:Team;home:boolean;score?:number|null;probability:number|null;label:string;final?:boolean}) {
  return <div className="team">
    <span className="team-mark" style={{backgroundColor:'#'+team.color}}>{team.abbreviation}</span>
    <span className="city">{team.city}</span>
    <h2>{team.name}</h2>
    <span className="location">{home?'HOME':'AWAY'}</span>
    <div className="live-points" aria-label={`${team.name} score ${score??'unavailable'}`}>{score??'—'}</div>
    <div className="percentage">{probability===null?'—':formatChance(probability,final)}{probability!==null&&<span>%</span>}</div>
    <span className="chance">{label}</span>
  </div>;
}

function App() {
  const [slate,setSlate]=useState<Slate|null>(null);
  const [error,setError]=useState(false);
  const [zone,setZone]=useState('America/Chicago');
  const [scores,setScores]=useState<Record<string,Score>>({});
  const [mode,setMode]=useState('calibrated');
  const [liveFactors,setLiveFactors]=useState<Record<string,{snapshot:any;receivedAt:number}>>({});
  const [observedPregame,setObservedPregame]=useState<Record<string,any>>({});
  const [scoreUpdated,setScoreUpdated]=useState<Date|null>(null);
  const [scoreFailed,setScoreFailed]=useState(false);
  const [now,setNow]=useState(Date.now());
  useEffect(()=>{fetch('/data/tonight.json').then(r=>{if(!r.ok)throw Error();return r.json()}).then(setSlate).catch(()=>setError(true));},[]);
  useEffect(()=>{
    if(!slate) return;
    let stopped=false;
    let active:AbortController|null=null;
    const refresh=async()=>{
      if(document.hidden||active) return;
      const controller=new AbortController();active=controller;
      const timeout=window.setTimeout(()=>controller.abort(),12000);
      try {
        const response=await fetch(`https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=${slate.date.replaceAll('-','')}`,{signal:controller.signal,cache:'no-store'});
        if(!response.ok) throw Error('Score feed unavailable');
        const next=parseScores(await response.json());
        if(!Object.keys(next).length) throw Error('No scores available');
        if(!stopped){setScores(next);setScoreUpdated(new Date());setScoreFailed(false);}
        const details=await Promise.allSettled(slate.games.map(async game=>{
          const context=seasonContexts[game.id];const score=next[game.id];
          if(!context||!score||!['in','pre'].includes(score.state))return null;
          const result=await fetch(`https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event=${game.id}`,{signal:controller.signal,cache:'no-store'});
          if(!result.ok)throw Error('Detailed factors unavailable');
          const summary=await result.json();
          const extracted=extractSummary(summary,context,{current:true});
          const snapshot=extracted.states.at(-1);
          return snapshot?{id:game.id,snapshot,receivedAt:Date.now(),beforeTipoff:summary.header?.competitions?.[0]?.status?.type?.state==='pre'}:null;
        }));
        const factors:Record<string,{snapshot:any;receivedAt:number}>={};
        for(const detail of details)if(detail.status==='fulfilled'&&detail.value)factors[detail.value.id]={snapshot:detail.value.snapshot,receivedAt:detail.value.receivedAt};
        if(!stopped){setLiveFactors(factors);setObservedPregame(previous=>{const nextPregame={...previous};for(const detail of details)if(detail.status==='fulfilled'&&detail.value?.beforeTipoff&&detail.value.snapshot.elapsed===0)nextPregame[detail.value.id]=detail.value.snapshot;return nextPregame;});}
      } catch {if(!stopped)setScoreFailed(true);}
      finally {window.clearTimeout(timeout);active=null;}
    };
    void refresh();
    const timer=window.setInterval(()=>{setNow(Date.now());void refresh();},30000);
    const visible=()=>{setNow(Date.now());void refresh();};
    document.addEventListener('visibilitychange',visible);
    return ()=>{stopped=true;window.clearInterval(timer);active?.abort();document.removeEventListener('visibilitychange',visible);};
  },[slate]);
  const stale=scoreFailed||(scoreUpdated!==null&&now-scoreUpdated.getTime()>90000);
  const today=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Chicago',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
  const isToday=slate?.date===today;
  return <>
    <header className="topbar"><div className="topbar-inner"><a className="brand" href="/" aria-label="CourtIQ home"><span className="brand-icon">◉</span>Court<span>IQ</span></a><span className="edition">NBA · SCOREBOARD</span></div></header>
    <main>
      <div className="intro"><div><div className="eyebrow"><span/>THE MATCHUP BOARD</div><h1>{isToday?'Tonight’s games.':'The game board.'}</h1><p>Every matchup. Each team’s chance to win.</p></div><div className="date-box"><span>MONDAY</span><strong>{slate?formatDate(slate.date):'November 9, 2026'}</strong></div></div>
      <div className="board-toolbar"><div className="board-label">NBA <span>/</span> {slate?.games.length??'—'} GAMES</div><label>Tip-off times <select value={zone} onChange={e=>setZone(e.target.value)} aria-label="Time zone"><option value="America/Chicago">Central</option><option value="America/New_York">Eastern</option><option value="America/Denver">Mountain</option><option value="America/Los_Angeles">Pacific</option></select></label></div>
      <SeasonEvaluation mode={mode} setMode={setMode}/>
      {slate&&!isToday&&<p className="snapshot-note">Matchups for {formatDate(slate.date)}. Scores and in-game estimates refresh for this date.</p>}
      {slate&&<p className={`score-update ${stale?'score-warning':''}`} role="status">{stale?(scoreUpdated?'Score updates interrupted · showing last received scores':'Scores currently unavailable · retrying every 30 seconds'):scoreUpdated?'ESPN scores · refresh every 30 seconds':'Connecting to ESPN scores…'}{scoreUpdated&&<> · Last received {scoreUpdated.toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',second:'2-digit'})}</>}</p>}
      {error?<div className="message" role="alert">The game board couldn’t load. Please refresh the page.</div>:!slate?<div className="message" role="status">Loading matchups…</div>:<div className="game-grid">{slate.games.map((game,index)=>{const candidate=scores[game.id];const score=candidate?.homeId===game.home.id&&candidate?.awayId===game.away.id?candidate:undefined;const context=seasonContexts[game.id];const received=liveFactors[game.id];const snapshot=received&&now-received.receivedAt<90000?received.snapshot:null;const chance=!stale&&score?(context?seasonChance(score,context,mode,snapshot):modelChance(score,null)):null;const pregame=!stale&&score?.state==='pre';const preInput=observedPregame[game.id]??context?.pregame;const pre=context&&preInput?predictSeason(preInput.features,mode):null;const label=chance?.kind==='final'?'FINAL RESULT':chance?(score?.period??0)>4?'OVERTIME · UNVALIDATED':mode==='full'?'ALL FACTORS · EXPERIMENTAL':'SEASON MODEL · PROVISIONAL':pregame?'SEASON PREGAME · PROVISIONAL':'LIVE ESTIMATE UNAVAILABLE';const awayChance=chance?.away??(pregame?pre?.away??null:null);const homeChance=chance?.home??(pregame?pre?.home??null:null);return <article className="game-card" key={game.id}>
        <div className="card-top"><span>GAME {String(index+1).padStart(2,'0')}</span><time dateTime={game.date}>{new Intl.DateTimeFormat('en-US',{hour:'numeric',minute:'2-digit',timeZone:zone,timeZoneName:'short'}).format(new Date(game.date))}</time></div>
        <div className={`game-status ${score?.state==='in'&&!stale?'is-live':''}`}>{score?(stale?'Last received · ':'')+score.label:scoreFailed?'Score unavailable':'Awaiting game status'}{score?.state==='in'&&!stale&&<span>LIVE</span>}</div>
        <div className="matchup"><TeamSide team={game.away} home={false} score={score?.away} probability={awayChance} label={label} final={chance?.kind==='final'}/><span className="versus">VS</span><TeamSide team={game.home} home score={score?.home} probability={homeChance} label={label} final={chance?.kind==='final'}/></div>
        {awayChance!==null&&homeChance!==null&&<div className="probability-track" aria-label={`${game.away.name} ${formatChance(awayChance,chance?.kind==='final')} percent; ${game.home.name} ${formatChance(homeChance,chance?.kind==='final')} percent`}><span style={{width:awayChance+'%',backgroundColor:'#'+game.away.color}}/><span style={{width:homeChance+'%',backgroundColor:'#'+game.home.color}}/></div>}
        {chance&&<p className="chance-context">{chance.context}</p>}
        <section className="pregame-panel" aria-label="Pregame analytics retained throughout the game"><div className="pregame-title">ORIGINAL ESPN PREGAME <span>Frozen comparison</span></div><div className="pregame-comparison">{[game.away,game.home].map(team=><div key={team.id}><strong>{team.abbreviation} <span>{team.probability===null?'—':team.probability.toFixed(1)+'%'}</span></strong><small>Season record: {team.record??'unavailable'}</small></div>)}</div>{context&&<p>Season Elo strength input: {game.away.abbreviation} {(100-context.priorHome).toFixed(1)}% · {game.home.abbreviation} {context.priorHome.toFixed(1)}%. {observedPregame[game.id]?'Model outlook from inputs observed before tip-off':'Model pregame reconstruction'}: {game.away.abbreviation} {pre?.away.toFixed(1)}% · {game.home.abbreviation} {pre?.home.toFixed(1)}%, using earlier-date histories and available injury reports. {observedPregame[game.id]?'The observed pregame inputs are retained after tip-off for this session.':'This was reconstructed after tip-off, not a forecast published before the game.'}</p>}</section>
        <CalculationBreakdown home={game.home} away={game.away} score={score} chance={chance??(pregame&&pre&&context?{home:pre.home,away:pre.away,kind:'live',context:'Pregame reconstruction',seasonBreakdown:{mode,prediction:pre,snapshot:preInput,priorHome:context.priorHome,context,pregame:true}}:null)} stale={stale}/>
        <div className="card-bottom"><span>{game.venue}</span><a className="box-score-button" href={`https://www.espn.com/nba/boxscore/_/gameId/${game.id}`} target="_blank" rel="noreferrer" aria-label={`Open box score for ${game.away.name} versus ${game.home.name} on ESPN in a new tab`}>Box score ↗</a></div>
      </article>})}</div>}
      {slate&&<footer><div className="source-note"><strong>Current-season research, with visible limits</strong><p>Current-season Elo uses only earlier-date results. Player production uses earlier-date box scores. Archived injury reports are selected at or before scheduled tip-off; current injury lists are refreshed with live summaries. Lineups are reconstructed from starters and substitutions, or taken from a synchronized five-player on-court feed. Possession is inferred from events and can be unknown.</p><p>The simpler season recalibration is the default. The all-factor model is research-only because it performed worse in the later-game check. Calibration on a small sample does not establish future accuracy. Individual feature coefficients are associations, not causal effects. Regulation only; overtime uses an explicitly unvalidated fallback. Scores and detailed factors refresh every 30 seconds while the page is visible.</p></div><div className="updated"><a href={slate.sourceUrl} target="_blank" rel="noreferrer">ESPN scores & original pregame ↗</a><br/><a href="/data/season-model.json" target="_blank" rel="noreferrer">Season coefficients & evaluation ↗</a><br/><a href="https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nba_stats_injury_report" target="_blank" rel="noreferrer">Archived injury source ↗</a></div></footer>}
    </main>
  </>;
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);

