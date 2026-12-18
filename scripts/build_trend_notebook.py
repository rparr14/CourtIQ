"""Build, execute, and export the first exploratory notebook. Run from project root."""
from pathlib import Path
import sys

import nbformat as nbf
from nbclient import NotebookClient
from nbconvert import HTMLExporter
from jupyter_client import KernelManager

root = Path(__file__).resolve().parents[1]
notebooks = root / "notebooks"
notebooks.mkdir(exist_ok=True)
report = root / "reports" / "2021-22"
report.mkdir(parents=True, exist_ok=True)
nb = nbf.v4.new_notebook()
md = nbf.v4.new_markdown_cell
code = nbf.v4.new_code_cell
nb.cells = [
md("""# CourtIQ · What preceded a win?
## 2021–22 NBA regular-season exploration

We investigate home court, prior season record, recent form, and rest using real historical results. This is exploratory analysis of our training season, **not evidence of future predictive performance**.

Every rolling statistic excludes the current game. Full five/ten-game histories are required for their rolling measures; opening-game values remain missing. Dates cannot order same-day tipoffs, so the feature builder rejects a team playing twice on the same date. Histories reset each season.
"""),
code("""from pathlib import Path
import sys, json, hashlib
from datetime import datetime, timezone
from importlib.metadata import version
import duckdb
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from IPython.display import display, Markdown

ROOT = Path.cwd()
if not (ROOT / 'src').exists():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT / 'src'))
from courtiq.trends import pregame_features, rate_summary

OUT = ROOT / 'reports' / '2021-22'
OUT.mkdir(parents=True, exist_ok=True)
plt.style.use('seaborn-v0_8-whitegrid')
plt.rcParams.update({'figure.dpi': 120, 'axes.spines.top': False, 'axes.spines.right': False})
with duckdb.connect(str(ROOT / 'data/courtiq.duckdb'), read_only=True) as con:
    games = con.execute("SELECT * FROM games WHERE season = '2021-22' ORDER BY game_date, game_id").df()
assert len(games) == 1230 and games.game_id.nunique() == 1230
features = pregame_features(games)
display(features[['game_date', 'home_team_abbreviation', 'away_team_abbreviation',
                  'home_prior_games', 'home_prior_win_pct', 'away_prior_win_pct', 'home_win']].head(8))
print(f'{len(games):,} games. Scores and home_win are outcomes, never same-game inputs.')
"""),
md("""## 1. The home-court baseline
Count actual home wins across the whole season. This describes this dataset; it does not isolate a causal home-court effect. The intervals below are 95% Wilson intervals, useful as rough descriptive guides. Games involving the same teams are dependent; these are not adjusted significance tests.
"""),
code("""overall = rate_summary(features.assign(sample='All games'), 'sample')
display(overall.round(4))
full_rate = float(overall.home_win_rate.iloc[0])
print(f'Home teams won {int(overall.home_wins.iloc[0])}/{len(games)} games ({full_rate:.1%}).')
"""),
md("""## 2. Use a shared, sufficiently observed set of games
For the following feature plots we require both teams to have at least ten earlier games in this season. This reduces unstable opening-season estimates and keeps the same underlying games for all plots. It does not eliminate bias or create a test set.

An advantage is **home minus away**. Positive values favor the home team; negative values favor the away team. Rest means calendar days off between games: back-to-backs have zero days off. Long breaks are retained, not silently capped.
"""),
code("""cohort = features.loc[(features.home_prior_games >= 10) & (features.away_prior_games >= 10)].copy()
assert cohort[['prior_win_pct_advantage', 'last5_win_pct_advantage', 'last10_avg_margin_advantage', 'rest_days_advantage']].notna().all().all()
baseline = float(cohort.home_win.mean())
print(f'Shared cohort: {len(cohort)} games; excluded early games: {len(features)-len(cohort)}.')
print(f'Home win rate in this cohort: {baseline:.1%}.')
display(cohort[['game_date', 'home_team_abbreviation', 'away_team_abbreviation',
                'home_prior_win_pct', 'away_prior_win_pct', 'last10_avg_margin_advantage',
                'rest_days_advantage', 'home_win']].head(10).round(3))
display(features[['home_prior_win_pct', 'away_prior_win_pct', 'home_last5_win_pct',
                  'away_last5_win_pct', 'home_last10_avg_margin', 'away_last10_avg_margin',
                  'home_rest_days', 'away_rest_days']].isna().sum().rename('missing_games').to_frame())
"""),
md("""## 3. Do larger pre-game advantages accompany more wins?
Each point shows the home win rate in a fixed, interpretable bin. Labels show sample counts; bars show the descriptive Wilson intervals. The dashed line is the home win rate for the shared cohort. Bins are chosen for exploration, not tuned to maximize an apparent relationship. Interval labels such as `(-0.1, 0.0]` exclude the left endpoint and include the right endpoint.
"""),
code("""specs = [
    ('prior_win_pct_advantage', 'Season-to-date win percentage', [-np.inf, -.2, -.1, 0, .1, .2, np.inf]),
    ('last5_win_pct_advantage', 'Win percentage in previous 5 games', [-np.inf, -.4, -.2, 0, .2, .4, np.inf]),
    ('last10_avg_margin_advantage', 'Average scoring margin in previous 10 games', [-np.inf, -10, -5, 0, 5, 10, np.inf]),
    ('rest_days_advantage', 'Calendar rest days', [-np.inf, -2, -.5, .5, 2, np.inf]),
]
fig, axes = plt.subplots(2, 2, figsize=(15, 10), constrained_layout=True)
tables = []
for ax, (feature, title, bins) in zip(axes.flat, specs):
    grouped = cohort.assign(advantage_bin=pd.cut(cohort[feature], bins=bins))
    table = rate_summary(grouped, 'advantage_bin')
    table['feature'] = feature
    tables.append(table)
    x = np.arange(len(table))
    y = table.home_win_rate.to_numpy()
    ax.errorbar(x, y, yerr=[y-table.lower_95, table.upper_95-y], fmt='o-', color='#146c94', capsize=4)
    ax.axhline(baseline, linestyle='--', color='#af6a24', linewidth=1, label='Cohort home baseline')
    for i, row in table.iterrows():
        ax.annotate(f'n={int(row.games)}', (i, row.upper_95), xytext=(0, 6), textcoords='offset points', ha='center', fontsize=8)
    ax.set_xticks(x, table.advantage_bin.astype(str), rotation=25, ha='right', fontsize=8)
    ax.set(title=title, xlabel='Home minus away advantage', ylabel='Home win rate', ylim=(0, 1.08))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda value, _: f'{value:.0%}'))
axes.flat[0].legend(fontsize=8, loc='lower right')
fig.suptitle('CourtIQ · Conditions before tipoff and eventual wins', fontsize=17, fontweight='bold')
fig.savefig(OUT / 'pregame_advantages.png', dpi=160, bbox_inches='tight')
plt.show()
bin_rates = pd.concat(tables, ignore_index=True)
bin_rates['advantage_bin'] = bin_rates.advantage_bin.astype(str)
display(bin_rates.round(4))
"""),
md("""## 4. A simple descriptive check
If we always chose the team with the higher value, how often would that team have won? These are **in-sample descriptive hit rates**, not trained-model scores. Each rule excludes its own tied values, so denominators differ and these rates should not be ranked as a fair model comparison. Home-court baseline uses the complete shared cohort.
"""),
code("""rules = []
for feature, title, _ in specs:
    usable = cohort.loc[cohort[feature].abs() > 1e-12]
    correct = np.where(usable[feature] > 0, usable.home_win, ~usable.home_win)
    rules.append({'comparison': title, 'games': len(usable), 'tied_games_excluded': len(cohort)-len(usable),
                  'advantaged_team_win_rate': float(correct.mean())})
rules = pd.DataFrame(rules)
display(rules.round(4))
"""),
md("""## 5. Does the home baseline change through the season?
Monthly variation is another check against treating a single percentage as a fixed truth. Schedule composition, team strength, and randomness can all contribute. This panel uses every game, including the early-season games excluded from the feature plots.
"""),
code("""monthly = rate_summary(features.assign(month=features.game_date.dt.to_period('M').astype(str)), 'month')
fig, ax = plt.subplots(figsize=(11, 4.5), constrained_layout=True)
y = monthly.home_win_rate.to_numpy()
ax.errorbar(np.arange(len(monthly)), y, yerr=[y-monthly.lower_95, monthly.upper_95-y], fmt='o-', capsize=4, color='#146c94')
ax.set_xticks(np.arange(len(monthly)), monthly.month)
ax.axhline(full_rate, linestyle='--', color='#af6a24', label='Full season home win rate')
for i, row in monthly.iterrows():
    ax.annotate(f'n={int(row.games)}', (i, row.upper_95), xytext=(0, 7), textcoords='offset points', ha='center')
ax.set(title='Home win rate by month', ylabel='Home win rate', ylim=(0, 1))
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda value, _: f'{value:.0%}'))
ax.legend()
fig.savefig(OUT / 'monthly_home_wins.png', dpi=160, bbox_inches='tight')
plt.show()
display(monthly.round(4))
"""),
md("""## 6. Save reproducible results
The feature dataset includes game outcomes for evaluation, clearly separated by column names from pre-game measures. Do not feed `home_score`, `away_score`, `home_win`, or `winner_team_id` into a same-game model. Rolling values must still be generated chronologically when expanding to other seasons.
"""),
code("""feature_dir = ROOT / 'data/features/2021-22'
feature_dir.mkdir(parents=True, exist_ok=True)
features.to_parquet(feature_dir / 'pregame_features.parquet', index=False)
bin_rates.to_json(OUT / 'binned_rates.json', orient='records', indent=2)
summary = {'season': '2021-22', 'all_games': len(features), 'all_home_wins': int(features.home_win.sum()),
           'all_home_win_rate': full_rate, 'cohort_games': len(cohort), 'cohort_home_win_rate': baseline,
           'rules': rules.to_dict(orient='records'), 'status': 'Exploratory training-season analysis, not held-out evaluation'}
(OUT / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
manifest = {'created_at_utc': datetime.now(timezone.utc).isoformat(), 'dataset_version': '2021-22-pregame-v1',
            'source_database_sha256': sha(ROOT / 'data/courtiq.duckdb'),
            'feature_code_sha256': sha(ROOT / 'src/courtiq/trends.py'),
            'features_sha256': sha(feature_dir / 'pregame_features.parquet'),
            'packages': {p: version(p) for p in ['pandas', 'numpy', 'duckdb', 'matplotlib']},
            'history_rule': 'strictly earlier calendar dates; full rolling windows; season reset; missing retained',
            'cohort_rule': 'both teams have at least 10 earlier season games'}
(feature_dir / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
print(json.dumps(summary, indent=2))
"""),
md("""## What this does and does not establish
These plots reveal associations worth testing. Season record and recent scoring margin may measure overlapping team strength. Rest advantages can be entangled with travel, opponent quality, and schedule difficulty. No injury or player-impact features are present yet. A high rule hit rate does not demonstrate well-calibrated probabilities.

Next: inspect the counts and patterns, then evaluate candidate features on the agreed chronological validation season. Keep 2025–26 isolated as the final test season. Do not choose a model from this notebook alone.
"""),
]
nb.metadata.kernelspec = {'display_name': 'Python 3 (CourtIQ)', 'language': 'python', 'name': 'python3'}
path = notebooks / '01_pregame_trends.ipynb'
nbf.write(nb, path)
km = KernelManager(kernel_name='python3')
km.kernel_spec.argv = [sys.executable, '-m', 'ipykernel_launcher', '-f', '{connection_file}']
try:
    NotebookClient(nb, km=km, timeout=180, resources={'metadata': {'path': str(root)}}).execute()
finally:
    if km.has_kernel:
        km.shutdown_kernel(now=True)
nbf.write(nb, path)
html, _ = HTMLExporter().from_notebook_node(nb)
(report / 'pregame_trends.html').write_text(html, encoding='utf-8')
print(f'Executed notebook: {path}')
print(f'HTML report: {report / "pregame_trends.html"}')
