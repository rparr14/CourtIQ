"""Execute lead-size vs game-clock exploration from the cached season feed."""
from pathlib import Path
import sys

import nbformat as nbf
from nbclient import NotebookClient
from nbconvert import HTMLExporter
from jupyter_client import KernelManager

root = Path(__file__).resolve().parents[1]
out = root / 'reports/timeline-2021-22'
out.mkdir(parents=True, exist_ok=True)
nb = nbf.v4.new_notebook()
md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
nb.cells = [
md("""# CourtIQ · How safe is a lead?
## Lead size, time remaining, and eventual wins · 2021–22 NBA

Question: when a team led by a given number of points at a fixed time, how often did it eventually win? This is **retrospective descriptive analysis**, not a trained or calibrated live win-probability model and not a causal estimate.

We take one observation per game at each checkpoint. Quarter-end scores include that quarter only. Within Q4, we use the latest event at or before the checkpoint; all events stamped exactly at that clock are included. We never use the next event to fill an earlier state. Overtime winners count as eventual winners, but overtime events never enter regulation checkpoints.
"""),
code("""from pathlib import Path
import sys, json, hashlib
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import duckdb
import matplotlib.pyplot as plt
from IPython.display import display

ROOT = Path.cwd()
if not (ROOT / 'src').exists(): ROOT = ROOT.parent
sys.path.insert(0, str(ROOT / 'src'))
from courtiq.timeline import checkpoints, leader_rates, PBP_COLUMNS, CHECKPOINTS, LEAD_LABELS
OUT = ROOT / 'reports/timeline-2021-22'
OUT.mkdir(parents=True, exist_ok=True)
DATA = ROOT / 'data/cleaned/2021-22-timeline'
DATA.mkdir(parents=True, exist_ok=True)
raw_dir = ROOT / 'data/raw/espn-pbp-2021-22'
raw_path = raw_dir / 'play_by_play_2022.parquet'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
source = json.loads((raw_dir / 'manifest.json').read_text())
assert sha(raw_path) == source['sha256']
with duckdb.connect(str(ROOT / 'data/courtiq.duckdb'), read_only=True) as con:
    games = con.execute("SELECT * FROM games WHERE season = '2021-22'").df()
pbp = pd.read_parquet(raw_path, columns=PBP_COLUMNS)
states, audit = checkpoints(pbp, games)
rates = leader_rates(states)
order = [label for label, _, _ in CHECKPOINTS]
print(f'{len(games)} NBA games; {int((audit.status == "included").sum())} passed timeline checks.')
display(audit.status.value_counts().rename('games').to_frame())
display(audit.loc[audit.status != 'included'])
"""),
md("""## Source checks and exclusions
ESPN IDs differ from NBA IDs, so we match on calendar date and normalized home/away team labels, requiring a unique match. Only the 1,230 matchups in our NBA regular-season table are eligible; an All-Star game tagged regular-season in the source is not included.

We require matching final scores, an opening 0–0 state, all regulation quarter-end markers, game-end confirmation, valid clocks/scores, monotonic feed clocks/scores, unique feed positions, and no in-quarter event gap over 60 seconds. Every exclusion is listed above. Passing these checks does not prove that every intermediate event is perfect. This strict filter may create selection bias; results describe the included games.

The SportsDataverse file is an ESPN-derived, provider-cleaned retrospective feed. Many score sequences are rebuilt upstream. Later corrections may appear; these are not verified as-published historical snapshots. **Never use this file alone to claim leakage-free historical real-time replay.**
"""),
code("""coverage = states.groupby('checkpoint', observed=True).agg(games=('game_id', 'count'),
    tied_games=('lead_size', lambda x: int((x == 0).sum())))
coverage['games_with_leader'] = coverage.games - coverage.tied_games
coverage = coverage.reindex(order)
display(coverage)
assert (states.selected_event_elapsed <= states.cutoff_elapsed).all()
assert not states.duplicated(['game_id', 'checkpoint']).any()
assert states.groupby('game_id').size().eq(len(CHECKPOINTS)).all()
"""),
md("""## Lead size and the chance of holding on
Each cell is the fraction of games the **team leading at that checkpoint** eventually won. `n` counts games with that lead size at that time. Tied games have no leader and are excluded from these rates; their counts are reported above. The same game may appear at different checkpoints, so the columns are not independent samples.

Larger leads and less time usually make a lead safer, but small samples can produce irregular patterns. A cell displaying 100% means no observed losses in that sample; it does not mean a guaranteed win. The full table below includes descriptive 95% Wilson intervals. Repeated teams/games mean these are not adjusted significance tests.
"""),
code("""plt.style.use('seaborn-v0_8-whitegrid')
grid = rates.pivot(index='lead_bin', columns='checkpoint', values='leader_win_rate').reindex(index=LEAD_LABELS, columns=order)
counts = rates.pivot(index='lead_bin', columns='checkpoint', values='games').reindex(index=LEAD_LABELS, columns=order)
fig, ax = plt.subplots(figsize=(13, 6.8), constrained_layout=True)
im = ax.imshow(grid.to_numpy(dtype=float), vmin=.45, vmax=1, cmap='YlGnBu', aspect='auto')
ax.grid(False)
ax.set_xticks(range(len(order)), ['End Q1\\n36 min left', 'Halftime\\n24 min left',
    'End Q3\\n12 min left', '5 min left', '2 min left', '1 min left'])
ax.set_yticks(range(len(LEAD_LABELS)), [f'{label} points' for label in LEAD_LABELS])
for r in range(len(grid)):
    for c in range(len(order)):
        rate, n = grid.iloc[r,c], counts.iloc[r,c]
        if pd.notna(rate):
            ax.text(c, r, f'{rate:.1%}\\nn={int(n)}', ha='center', va='center',
                    color='white' if rate > .82 else '#152c35', fontsize=12)
ax.set(title='How often did the leading team eventually win?', xlabel='Regulation checkpoint', ylabel='Lead at checkpoint')
fig.colorbar(im, ax=ax, format=plt.FuncFormatter(lambda v, _: f'{v:.0%}'), label='Observed leader win rate')
fig.savefig(OUT / 'lead_time_heatmap.png', dpi=170, bbox_inches='tight')
plt.show()
display(grid.map(lambda value: f'{value:.1%}' if pd.notna(value) else 'No games'))
"""),
md("""## Follow a five-point or ten-point lead through the game
These use **exactly** five or ten points, not broad lead bins. Each checkpoint can contain different games; these are not the same leads followed longitudinally. Counts and intervals help distinguish a stable pattern from sparse evidence.
"""),
code("""exact = states[states.lead_size.isin([5,10])].copy()
exact['lead_bin'] = exact.lead_size.map({5:'Exactly 5 points',10:'Exactly 10 points'})
exact_rates = leader_rates(exact)
fig, ax = plt.subplots(figsize=(12,5.5), constrained_layout=True)
for label, color in [('Exactly 5 points', '#16769a'), ('Exactly 10 points', '#b15d20')]:
    table = exact_rates[exact_rates.lead_bin == label].set_index('checkpoint').reindex(order)
    y = table.leader_win_rate.to_numpy(dtype=float)
    ax.errorbar(np.arange(len(order)), y,
        yerr=[np.maximum(0,y-table.lower_95.to_numpy(dtype=float)), np.maximum(0,table.upper_95.to_numpy(dtype=float)-y)],
        fmt='o-', capsize=4, label=label, color=color)
    for i, (_, row) in enumerate(table.iterrows()):
        if pd.notna(row.games):
            ax.annotate(f'n={int(row.games)}', (i, row.leader_win_rate), xytext=(0,-18 if label=='Exactly 5 points' else 10), textcoords='offset points', ha='center', fontsize=8)
ax.set_xticks(np.arange(len(order)), order)
ax.set(title='The same lead size at different game times', ylabel='Observed leader win rate', ylim=(.4,1.05))
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f'{v:.0%}'))
ax.legend(loc='lower right')
fig.savefig(OUT / 'exact_leads_over_time.png', dpi=170, bbox_inches='tight')
plt.show()
display(exact_rates.round(4))
"""),
md("""## Inspect the underlying checkpoint observations
`selected_event_elapsed` is the game-clock time of the selected event, not the time it was published. A checkpoint can fall between events; the last known game-clock score carries forward. These sample rows let us inspect what fed the summaries.
"""),
code("""display(states[['game_id', 'checkpoint', 'home_score_at_checkpoint', 'away_score_at_checkpoint',
    'home_margin', 'lead_size', 'leader_won', 'cutoff_elapsed', 'selected_event_elapsed']].head(12))
display(rates.round(4))
"""),
md("""## Reproducibility and next questions
The snapshot dataset and audit preserve the game crosswalk, source selection, and excluded cases. Source hashes and code hashes record this analysis version. Raw input and the existing pre-game database remain unchanged.

Next research question: for the same lead and time, does pre-game team strength change the observed win rate? That requires joining our earlier features, checking sample size, and eventually using chronological held-out evaluation and probability calibration. We have not built or validated an in-game model here.

Sources: [hoopR play-by-play documentation](https://hoopr.sportsdataverse.org/reference/load_nba_pbp.html), [upstream loader](https://github.com/sportsdataverse/hoopR/blob/main/R/load_nba.R), and [season data release](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nba_pbp).
"""),
code("""states.to_parquet(DATA / 'checkpoints.parquet', index=False)
audit.to_json(OUT / 'game_audit.json', orient='records', indent=2)
for name, frame in [('leader_rates',rates), ('exact_lead_rates',exact_rates), ('coverage',coverage.reset_index())]:
    frame.to_json(OUT / f'{name}.json', orient='records', indent=2)
summary = {'season':'2021-22', 'nba_games':len(games),
    'included_games':int((audit.status == 'included').sum()), 'excluded_games':int((audit.status != 'included').sum()),
    'checkpoint_observations':len(states), 'checkpoints':order, 'scope':'retrospective associations, not live model probabilities'}
(OUT / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
manifest = {'dataset_version':'2021-22-checkpoints-v1', 'created_at_utc':datetime.now(timezone.utc).isoformat(),
    'source_pbp_sha256':source['sha256'], 'source_database_sha256':sha(ROOT/'data/courtiq.duckdb'),
    'code_sha256':sha(ROOT/'src/courtiq/timeline.py'), 'snapshots_sha256':sha(DATA/'checkpoints.parquet'),
    'checkpoint_rule':'last feed event at or before clock; all exact-clock events included; no later quarter at boundaries',
    'coverage_rule':'see notebook and full game audit', 'source_limitations':source['limitations'], **summary}
(DATA / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
print(json.dumps(summary, indent=2))
"""),
]
nb.metadata.kernelspec = {'display_name':'Python 3 (CourtIQ)', 'language':'python', 'name':'python3'}
path = root / 'notebooks/02_lead_size_and_time.ipynb'
path.parent.mkdir(exist_ok=True)
nbf.write(nb, path)
km = KernelManager(kernel_name='python3')
km.kernel_spec.argv = [sys.executable,'-m','ipykernel_launcher','-f','{connection_file}']
try:
    NotebookClient(nb, km=km, timeout=180, resources={'metadata':{'path':str(root)}}).execute()
finally:
    if km.has_kernel: km.shutdown_kernel(now=True)
nbf.write(nb, path)
html, _ = HTMLExporter().from_notebook_node(nb)
(out / 'lead_size_and_time.html').write_text(html, encoding='utf-8')
print('Executed:', path)
print('Report:', out/'lead_size_and_time.html')
