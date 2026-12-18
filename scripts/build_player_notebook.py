"""Execute a pre-game player-factor audit and empirical win-rate exploration."""
from pathlib import Path
import sys

import nbformat as nbf
from nbclient import NotebookClient
from nbconvert import HTMLExporter
from jupyter_client import KernelManager

root=Path(__file__).resolve().parents[1]
out=root/'reports/players-2021-22'
out.mkdir(parents=True,exist_ok=True)
nb=nbf.v4.new_notebook()
md,code=nbf.v4.new_markdown_cell,nbf.v4.new_code_cell
nb.cells=[
md("""# CourtIQ · Player factors before tipoff
## Recent form, projected minutes, and timestamped availability · 2021–22

We add player factors to the existing pre-game game table. Prediction cutoff: **00:00 Eastern on game day**. Game performance uses strictly earlier calendar dates. Injury rows must be from the latest team report published at or before that cutoff, for that exact game/date. This deliberately misses some same-day updates.

These are features and exploratory win frequencies. No trained win-probability model, injury point deduction, or causal player-impact claim is produced here.
"""),
code("""from pathlib import Path
import sys,json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from IPython.display import display

ROOT=Path.cwd()
if not (ROOT/'src').exists(): ROOT=ROOT.parent
sys.path.insert(0,str(ROOT/'src'))
from courtiq.trends import rate_summary
DIRECTORY=ROOT/'data/features/2021-22-player'
OUT=ROOT/'reports/players-2021-22'
OUT.mkdir(parents=True,exist_ok=True)
features=pd.read_parquet(DIRECTORY/'game_features.parquet')
players=pd.read_parquet(DIRECTORY/'player_rotations.parquet')
teams=pd.read_parquet(DIRECTORY/'team_factors.parquet')
audit=pd.read_parquet(DIRECTORY/'report_audit.parquet')
manifest=json.loads((DIRECTORY/'manifest.json').read_text())
display(pd.DataFrame([{'games':manifest['games'], 'player_rotation_rows':manifest['player_rotation_rows'],
    'team_games_with_report':manifest['teams_with_submitted_report'],
    'team_games_missing_report':manifest['teams_missing_report'],
    'games_with_two_reports':manifest['games_with_two_submitted_reports'],
    'games_with_available_strength_comparison':manifest['games_with_available_strength_comparison']}]))
print('Unmatched listed players:',manifest['unmatched_report_player_rows'])
print('Listed player rows with no earlier appearance history:',manifest['reported_player_rows_without_history'])
assert len(features)==1230
assert (players.latest_prior_game_date < pd.to_datetime(players.cutoff_utc.dt.tz_convert('America/New_York').dt.date)).all()
known=players.selected_report_time_utc.notna()
assert (players.loc[known,'selected_report_time_utc'] <= players.loc[known,'cutoff_utc']).all()
"""),
md("""## What we calculate

| Factor | Definition |
|---|---|
| Player recent form | Points, rebounds, assists, steals, blocks, turnovers and shooting counts per minute; last 10 appearances shrunk toward the player's earlier season-to-date rates using 100 minutes of prior weight |
| Last-five form | Last-five-appearance efficiency per 36 and average minutes per appearance, missing until five appearances |
| Production proxy | `(PTS + REB + AST + STL + BLK − missed FG − missed FT − TOV) / minutes × 36` |
| Baseline rotation | Minutes averaged across the team's previous five games, including zero for known players who missed them; normalized to 240 regulation minutes with a 48-minute cap |
| Availability-adjusted rotation | Reported-out players get zero minutes; known teammates absorb minutes subject to the same cap |
| Uncertain-player scenario | Separate rotation with probable, questionable and doubtful players also absent; no arbitrary participation probabilities |
| Team form | Minutes-weighted player production; recent form compared with the earlier season-to-date rate |
| Shooting/playmaking | Adjusted rotation production, assists, rebounds and turnovers per 36; estimated shooting-mix true-shooting proxy |
| Absence exposure | Baseline rotation minutes attached to reported-out and uncertain players |
| Missingness/coverage | Submitted reports, unmatched names, unknown player histories, inferred rotation depth, and minutes supported by at least five prior appearances |

The 100-minute weight is a declared smoothing heuristic, not a tuned optimum. This production proxy is not an opponent-adjusted impact metric and incompletely captures defense. More production is not automatically better probability estimation.
"""),
md("""## Inspect actual pre-game player scenarios
Candidate players come from earlier observed rotations and known report identities. We never take today's final boxscore participant list as the pre-game roster. Each row shows conditional minutes, not confirmed participation. `Not listed` means absent from a submitted injury report, not a guarantee the player will play.
"""),
code("""out_rows=players[(players.status=='Out') & (players.baseline_minutes>15)].copy()
display(out_rows[['game_id','player_name','status','baseline_minutes','minutes_if_uncertain_play',
                  'recent_eff36','prior_appearances','latest_prior_game_date','selected_report_time_utc']].head(12).round(3))
uncertain=players[players.status.isin(['Questionable','Doubtful','Probable']) & (players.baseline_minutes>15)]
display(uncertain[['game_id','player_name','status','baseline_minutes',
                  'minutes_if_uncertain_play','minutes_if_all_uncertain_out']].head(8).round(2))
"""),
md("""## Do the new factors accompany more wins?
Use one shared set of games: both teams have ten previous games, and all plotted player comparisons are available. Missing reports, unmatched injury identities, or insufficient replacement depth remove games from this exploration rather than being encoded as healthy teams. Report exclusions reduce representativeness.

Every difference is **home minus away**. A positive production advantage favors the home team. A positive out-minute difference means the home team has more projected rotation minutes reported out. Each bin shows counts and descriptive 95% Wilson intervals; repeated teams and overlapping histories mean these are not adjusted significance tests.
"""),
code("""specs=[
 ('player_baseline_eff36_advantage','Baseline player production advantage',[-np.inf,-3,-1,0,1,3,np.inf]),
 ('player_available_eff36_advantage','Availability-adjusted production advantage',[-np.inf,-3,-1,0,1,3,np.inf]),
 ('player_form_change_eff36_advantage','Recent form change advantage',[-np.inf,-1,-.3,0,.3,1,np.inf]),
 ('player_out_rotation_minutes_advantage','Reported-out rotation minutes: home minus away',[-np.inf,-30,-10,0,10,30,np.inf]),
]
columns=[s[0] for s in specs]
cohort=features[(features.home_prior_games>=10)&(features.away_prior_games>=10)].dropna(subset=columns).copy()
print(f'Shared analysis cohort: {len(cohort)} of 1,230 games.')
print(f'Home win rate in this cohort: {cohort.home_win.mean():.1%}.')
assert len(cohort)>0
plt.style.use('seaborn-v0_8-whitegrid')
fig,axes=plt.subplots(2,2,figsize=(15,10),constrained_layout=True)
tables=[]
for ax,(feature,title,bins) in zip(axes.flat,specs):
    table=rate_summary(cohort.assign(feature_bin=pd.cut(cohort[feature],bins=bins)),'feature_bin')
    table['feature']=feature
    tables.append(table)
    y=table.home_win_rate.to_numpy(dtype=float)
    ax.errorbar(np.arange(len(table)),y,
        yerr=[np.maximum(0,y-table.lower_95),np.maximum(0,table.upper_95-y)],fmt='o-',capsize=4,color='#176f91')
    ax.axhline(cohort.home_win.mean(),linestyle='--',color='#b56820')
    for i,row in table.iterrows():
        ax.annotate(f'n={int(row.games)}',(i,row.upper_95),xytext=(0,6),textcoords='offset points',ha='center',fontsize=8)
    ax.set_xticks(np.arange(len(table)),table.feature_bin.astype(str),rotation=25,ha='right',fontsize=8)
    ax.set(title=title,ylabel='Home win rate',xlabel='Pre-game home minus away factor',ylim=(0,1.08))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v,_:f'{v:.0%}'))
fig.suptitle('CourtIQ · Pre-game player factors and eventual wins',fontsize=17,fontweight='bold')
fig.savefig(OUT/'player_factors.png',dpi=150,bbox_inches='tight')
plt.show()
binned=pd.concat(tables,ignore_index=True)
binned['feature_bin']=binned.feature_bin.astype(str)
display(binned.round(4))
"""),
md("""## A small descriptive summary
For the same underlying cohort, how often did the team with higher baseline or adjusted production win? Each rule removes its own tied values, so these are not a fair ranking of predictive models. Adding injuries may move a proxy in the wrong direction; raw win percentage alone does not tell us whether a feature is useful alongside existing team strength.
"""),
code("""rows=[]
for feature,label,_ in specs[:3]:
    selected=cohort[cohort[feature].abs()>1e-12]
    correct=selected.home_win.eq(selected[feature]>0)
    rows.append({'factor':label,'games':len(selected),'wins':int(correct.sum()),
                 'advantaged_team_win_rate':float(correct.mean())})
rules=pd.DataFrame(rows)
display(rules.round(4))
summary={'season':'2021-22','games':len(features),'shared_analysis_games':len(cohort),
    'rules':rules.to_dict(orient='records'),'prediction_cutoff':'midnight Eastern on game day',
    'status':'Pre-game features and exploratory frequencies only; no trained probability model'}
binned.to_json(OUT/'binned_rates.json',orient='records',indent=2)
(OUT/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
print(json.dumps(summary,indent=2))
"""),
md("""## Limitations and what happens next
The roster is inferred from earlier participation, not a complete timestamped roster/transaction archive. New players, rookies, trades before a first appearance, and long absences can be missed. A long-injured player's lost minutes may already be reflected in the recent team rotation; this measures a change from that recent rotation, not from a hypothetical fully healthy roster. Known report identities without prior history are counted and cannot receive invented impact values.

Replacement minutes use proportional recent roles with a 48-minute cap; they do not model positions, starters, chemistry, coaching decisions, or minute restrictions. If fewer than five positive-weight players remain, the scenario is missing. The all-uncertain-out scenario is an extreme assumption, not a confidence bound; a missing player's replacement can also have a higher box-production rate.

Historical report timestamps are supplied by SportsDataverse from NBA reports. Crosswalks are retrospective. We enforce the reported publication cutoff but cannot independently certify every timestamp or name match. Missing reports remain unknown. A team injury report that omits a player does not confirm participation.

These columns are now in the DuckDB `pregame_player_factors` table beside the existing pre-game factors. Model comparisons should later use the agreed training/validation seasons, comparing models with and without player features on the same games and checking Brier score and calibration. No 2025–26 final-test data is touched here.

Sources: [NBA player game logs](https://github.com/swar/nba_api/blob/master/docs/nba_api/stats/endpoints/playergamelogs.md) and [SportsDataverse injury-report schema](https://py.sportsdataverse.org/docs/nba/reference/loaders/stats#load_nba_stats_injury_report).
"""),
]
nb.metadata.kernelspec={'display_name':'Python 3 (CourtIQ)','language':'python','name':'python3'}
path=root/'notebooks/03_pregame_player_factors.ipynb'
nbf.write(nb,path)
km=KernelManager(kernel_name='python3')
km.kernel_spec.argv=[sys.executable,'-m','ipykernel_launcher','-f','{connection_file}']
try:
    NotebookClient(nb,km=km,timeout=180,resources={'metadata':{'path':str(root)}}).execute()
finally:
    if km.has_kernel: km.shutdown_kernel(now=True)
nbf.write(nb,path)
html,_=HTMLExporter().from_notebook_node(nb)
(out/'pregame_player_factors.html').write_text(html,encoding='utf-8')
print('Executed:',path)
print('Report:',out/'pregame_player_factors.html')
