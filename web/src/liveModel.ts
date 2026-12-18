import type { Score } from './scores';
import { finalChance, type LiveChance } from './probability.ts';
import config from './model-config.json' with { type:'json' };

export type ModelChance = LiveChance & { seasonBreakdown?:any;priorEffect?:number; strengthWeight?:number; breakdown?:{homePrior:number;homeMargin:number;remainingSeconds:number;timeFraction:number;pregameTerm:number;scoreTerm:number;combinedTerm:number;neutralHome:number;coefficient:number;overtimeExpected:boolean} };
const sigmoid=(x:number)=>1/(1+Math.exp(-x));
export function modelChance(score:Score,homePrior:number|null):ModelChance|null {
  const final=finalChance(score);
  if(final) return final;
  if(score.state!=='in'||score.home===null||score.away===null||homePrior===null||!Number.isFinite(homePrior)||homePrior<=0||homePrior>=100) return null;
  const period=score.period;
  const clock=score.clock==='0.0'||score.clock==='0'?'0:00':score.clock;
  const parts=clock?.match(/^(\d{1,2}):(\d{1,2}(?:\.\d+)?)$/);
  const secondsOnly=clock?.match(/^\d{1,2}(?:\.\d+)?$/);
  if(!period||!Number.isInteger(period)||period<1||(!parts&&!secondsOnly)) return null;
  const seconds=parts?Number(parts[1])*60+Number(parts[2]):Number(clock);
  if((parts?Number(parts[2])>=60:seconds>=60)||seconds>(period<=4?720:300)) return null;
  const margin=score.home-score.away;
  let remaining=period<=4?(4-period)*720+seconds:seconds;
  // Tied at the end of a period ending the game: allow another overtime.
  const overtimeExpected=remaining===0&&margin===0;
  if(overtimeExpected) remaining=300;
  const fraction=Math.max(1,remaining)/2880;
  const weight=Math.sqrt(fraction);
  const prior=Math.log(homePrior/(100-homePrior))*weight;
  const gameState=config.margin_coefficient*margin/Math.sqrt(fraction);
  const home=Math.min(99.999,Math.max(.001,100*sigmoid(prior+gameState)));
  const neutral=100*sigmoid(gameState);
  const lead=margin===0?'Tied':`${margin>0?'Home':'Away'} +${Math.abs(margin)}`;
  return {home,away:100-home,kind:'live',priorEffect:home-neutral,strengthWeight:weight,
    breakdown:{homePrior,homeMargin:margin,remainingSeconds:remaining,timeFraction:fraction,pregameTerm:prior,scoreTerm:gameState,combinedTerm:prior+gameState,neutralHome:neutral,coefficient:config.margin_coefficient,overtimeExpected},
    context:`${period<=4?'Q'+period:'OT'+(period-4)} ${score.clock} · ${lead} · ${overtimeExpected?'Overtime expected':`${Math.floor(remaining/60)}:${String(Math.floor(remaining%60)).padStart(2,'0')} ${period<=4?'regulation':'overtime'} left`}`};
}
export function formatChance(value:number,final=false):string {
  if(!final&&value<.1)return '<0.1';
  if(!final&&value>99.9)return '>99.9';
  return value.toFixed(1);
}
