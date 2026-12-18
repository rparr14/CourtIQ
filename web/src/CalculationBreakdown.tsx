import type { Score } from './scores';
import { formatChance, type ModelChance } from './liveModel';
import { SeasonBreakdown } from './SeasonDetails';
type Team={abbreviation:string;probability:number|null};
const signed=(n:number,digits=1)=>(n>=0?'+':'')+n.toFixed(digits);
export function CalculationBreakdown({home,away,score,chance,stale}:{home:Team;away:Team;score?:Score;chance:ModelChance|null;stale:boolean}) {
  if(chance?.seasonBreakdown)return <SeasonBreakdown chance={chance} home={home.abbreviation} away={away.abbreviation}/>;
  const b=chance?.breakdown;
  return <section className="calculation-panel" aria-label={`How the percentage is calculated for ${home.abbreviation}`}>
    <h3>How this percentage is calculated</h3>
    {chance?.kind==='final'?<p>The feed confirms a final score of {away.abbreviation} {score?.away} – {home.abbreviation} {score?.home}. The winning team gets 100%; the losing team gets 0%. This is a recorded result, not a prediction.</p>:b&&chance?<>
      <p className="calculation-caption">Calculation for <strong>{home.abbreviation} (home)</strong>. {away.abbreviation} gets the remaining percentage.</p>
      <dl className="calculation-rows">
        <div><dt>Starting strength prior</dt><dd>{b.homePrior.toFixed(1)}%</dd></div>
        <div><dt>Score margin for {home.abbreviation}</dt><dd>{signed(b.homeMargin,0)} points</dd></div>
        <div><dt>Time used by the model</dt><dd>{Math.floor(b.remainingSeconds/60)}:{String(Math.floor(b.remainingSeconds%60)).padStart(2,'0')} left</dd></div>
        <div><dt>Same score/time, evenly matched teams</dt><dd>{formatChance(b.neutralHome)}%</dd></div>
        <div><dt>Adjustment from pregame outlook</dt><dd>{signed(chance.priorEffect??0)} pp</dd></div>
        <div className="calculation-total"><dt>Current {home.abbreviation} estimate</dt><dd>{formatChance(chance.home)}%</dd></div>
      </dl>
      <p className="calculation-caption">“pp” means percentage points. The {away.abbreviation} estimate is 100% − the {home.abbreviation} estimate. Displayed values are rounded.</p>
      {b.overtimeExpected&&<p className="calculation-limit">Tied at the horn: the model assumes five more minutes of overtime. That extension has not been validated.</p>}
      <details><summary>Show the exact formula and numbers</summary><div className="formula-body">
        <p>p = {b.homePrior.toFixed(1)} ÷ 100. r = max(1, seconds left) ÷ 2,880 = {b.timeFraction.toFixed(5)}.</p>
        <p>Pregame term = ln(p ÷ (1 − p)) × √r = <strong>{signed(b.pregameTerm,4)}</strong>.</p>
        <p>Score/time term = {b.coefficient.toFixed(3)} × ({b.homeMargin}) ÷ √r = <strong>{signed(b.scoreTerm,4)}</strong>.</p>
        <p>z = pregame term + score/time term = <strong>{signed(b.combinedTerm,4)}</strong>.</p>
        <p>{home.abbreviation} chance = 100 ÷ (1 + exp(−z)) = <strong>{formatChance(chance.home)}%</strong>.</p>
        <p>ln is the natural logarithm; exp is the exponential function. The pregame term fades with time. The two terms are on a log-odds scale, not percentage points or a simple weighted average. The model limits unfinished games to 0.001%–99.999%.</p>
        <p>The 0.093 score coefficient was fitted on 916 games from 2021–22, then checked on 309 later games at six checkpoints per game. That check is not proof of accuracy for tonight’s games. Training used Elo priors; this page uses ESPN priors.</p>
      </div></details>
    </>:<p>{stale?'Live data is stale, so the current calculation is hidden.':'The selected model does not have a valid, fresh game-state snapshot. The all-factor model also requires an auditable play-by-play feed; score corrections or incomplete data can make it unavailable. The simpler season model can still be selected when the scoreboard is valid.'}</p>}
    {chance?.kind!=='final'&&<p className="calculation-limit">{(score?.period??0)>4?'Overtime uses the older score/time fallback. It is not calibrated for this season and does not apply the extra factors.':'Unknown inputs are not invented. Current-season recalibration remains provisional; the all-factor model is research-only and has not established reliable accuracy.'}</p>}
  </section>;
}
