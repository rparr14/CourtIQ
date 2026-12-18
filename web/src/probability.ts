import type { Score } from './scores';
export type LiveChance = {home:number;away:number;context:string;kind:'live'|'final'};
type Summary = {header?:{id?:string;competitions?:{competitors?:{id?:string;homeAway?:string}[]}[]};winprobability?:{homeWinPercentage?:unknown;playId?:string}[];plays?:{id?:string;homeScore?:unknown;awayScore?:unknown;period?:{number?:number};clock?:{displayValue?:string}}[]};
export function finalChance(score:Score):LiveChance|null {
  if(!score.completed||score.state!=='post'||score.home===null||score.away===null||score.home===score.away) return null;
  const home=score.home>score.away?100:0;
  return {home,away:100-home,context:'Final result',kind:'final'};
}
export function parseLiveChance(payload:unknown,eventId:string,score:Score):LiveChance|null {
  if(score.state!=='in'||!payload||typeof payload!=='object') return null;
  const summary=payload as Summary;
  if(summary.header?.id!==eventId) return null;
  const sides=summary.header.competitions?.[0]?.competitors;
  if(sides?.find(t=>t.homeAway==='home')?.id!==score.homeId||sides?.find(t=>t.homeAway==='away')?.id!==score.awayId) return null;
  if(!Array.isArray(summary.winprobability)||!Array.isArray(summary.plays)) return null;
  const last=summary.winprobability.at(-1);
  const value=last?.homeWinPercentage;
  if(typeof value!=='number'||!Number.isFinite(value)||value<0||value>1||!last?.playId) return null;
  const play=summary.plays.find(p=>p.id===last.playId);
  if(!play||typeof play.homeScore!=='number'||typeof play.awayScore!=='number'||!Number.isInteger(play.homeScore)||!Number.isInteger(play.awayScore)||play.homeScore<0||play.awayScore<0) return null;
  const period=play.period?.number;
  const clock=play.clock?.displayValue;
  if(!period||!Number.isInteger(period)||period<1||!clock) return null;
  const margin=play.homeScore-play.awayScore;
  const lead=margin===0?'Tied':`${margin>0?'Home':'Away'} +${Math.abs(margin)}`;
  const home=value*100;
  return {home,away:100-home,kind:'live',context:`Estimate at ${play.awayScore}–${play.homeScore} (away–home) · ${period<=4?'Q'+period:'OT'+(period-4)} ${clock} · ${lead}`};
}
