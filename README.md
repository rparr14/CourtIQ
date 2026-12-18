# CourtIQ · Basketball Prediction Accuracy Lab

Development steps 1–2: collect, validate, normalize, and query **2021–22 NBA regular-season game results**.
The full agreed scope is preserved in [docs/project-brief.txt](docs/project-brief.txt).

## Verified development status · November 9, 2026

The real NBA request succeeded: **1,230 games, 2,460 team-game records, 30 teams**, with dates from October 19, 2021 through April 10, 2022. All collection checks and the Parquet round-trip passed. The raw JSON, Parquet, and manifest are in `data/raw/2021-22/`.

**25 offline tests passed**, and `pip check` reported no broken dependencies. In the Codex sandbox, the default Windows temporary directory was unwritable; setting `TEMP` and `TMP` to a writable workspace temporary directory resolved environment setup and test execution. This did not require changes to the validation rules.

Normalization and DuckDB integration are complete: `data/cleaned/2021-22/games.parquet` contains one row per game, and `data/courtiq.duckdb` contains the persistent `games` and `dataset_imports` tables. An independent SQL cross-check reconstructed all 2,460 team results from `games` and found zero differences in dates, scores, or outcomes. Each team has 82 appearances.

This completes the one-season pipeline foundation, not the entire NBA pipeline. The next checkpoint is reviewing this schema, then extending collection and normalization to the remaining agreed seasons.

## Run on Windows (PowerShell)

From this project directory, use an installed Python 3.12 or newer:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\python.exe -m pytest -q
```

The delivered data already exists; no new NBA request is needed. For a fresh checkout with no data, run `python -m courtiq.collect` and then `python -m courtiq.normalize` using the environment's Python. Existing outputs are deliberately protected from overwrites.

If `python` opens the Microsoft Store or fails, use the full path to your Python installation for the first command. On this machine it is:

```powershell
& 'C:\Users\lion3\AppData\Local\Programs\Python\Python312\python.exe' -m venv .venv
```

Activation is optional; commands above directly use the isolated environment.
After dependencies have been installed, `requirements-lock.txt` records the versions used for this development step. To reproduce that environment, install it with `python -m pip install -r requirements-lock.txt`, then `python -m pip install --no-deps -e .`.

## What the program does

1. Requests `LeagueGameLog` once with NBA league `00`, team rows, season `2021-22`, and `Regular Season`. A timeout stops an unresponsive request; errors produce a traceback and nonzero exit code. No automatic retries.
2. Saves the original response as `response.json` before validating the table. All source columns are retained.
3. Checks 2,460 rows, 1,230 unique games, 30 teams, and 82 games per team. Rejects duplicate/null keys, unexpected seasons/dates, mismatched home/away pairs, and scores inconsistent with outcomes.
4. Writes `team_game_logs.parquet`, verifies it can be read back, and writes `manifest.json` with counts, columns, request arguments, UTC retrieval time, package versions, and file hashes.

Default output: `data/raw/2021-22/`. Nonempty output directories are rejected before making a request so source records cannot be overwritten. Reuse existing Parquet for analysis. For a deliberate fresh attempt after inspecting a failure:

```powershell
.\.venv\Scripts\python.exe -m courtiq.collect --output-dir data/raw/2021-22-attempt-2 --timeout 30
```

An incomplete run may contain JSON or Parquet but no manifest. Only a successful exit and manifest indicate the full validation completed. A manifest establishes internal checks, not independent proof that the upstream source is correct.

## Why these pieces exist

`collect.py` separates requesting/storage from `validate()`, so data quality can be tested without network requests. Parquet keeps column types and is ready for later Pandas and DuckDB analysis. The JSON keeps the source response available for investigation. The manifest makes the downloaded version traceable.

These are post-game results, including scores and outcomes. They must not become same-game pre-game features. Later rolling features must use strictly earlier games; preprocessing and tuning must preserve the agreed season boundaries.

## Source and limitations

- Client documentation: https://github.com/swar/nba_api
- Endpoint and parameter implementation: https://github.com/swar/nba_api/blob/master/src/nba_api/stats/endpoints/leaguegamelog.py
- This third-party client requests NBA Stats; upstream availability and schema may change. No service guarantee or published numeric rate limit is assumed. This step issues one request and retains local files to avoid repeated downloads.
- NBA terms: https://www.nba.com/termsofuse . Public endpoint access does not establish redistribution rights; the repository excludes downloaded data by default. Broader collection and redistribution policy review remains pending.
- Player statistics, timestamped injuries, features, models, API, and frontend are later steps. No model performance is claimed.

## Step 2: normalized games and DuckDB

See [docs/normalization.md](docs/normalization.md) for the schema and logic, and [docs/inspect_games.sql](docs/inspect_games.sql) for example queries.

```powershell
# Run only when cleaned output and this season's database import do not exist:
.\.venv\Scripts\python.exe -m courtiq.normalize
```

The command reads local Parquet, verifies its checksum against the collection manifest, revalidates the raw season, pairs rows by game ID, and sorts by date and ID. It saves a cleaned Parquet file and imports a value-checked copy into DuckDB within a transaction. Database constraints reject contradictory outcomes. The final cleaned manifest records source and output hashes; `dataset_imports` stores the import metadata inside DuckDB.

The current normalizer is intentionally specific to 2021–22. It does not download data. It rejects an existing output directory or an already-imported season. A failed import rolls back database changes, but may leave a cleaned folder without a manifest; inspect it before retrying. If a database commit succeeds but writing the final manifest fails, the import metadata remains in `dataset_imports` for diagnosis. Do not delete the raw files to retry.

## Next learning checkpoint

The first pre-game trend exploration is now implemented. Review its counts and patterns, then parameterize the collector and normalizer for the remaining seasons with season-specific validation. Keep the 2025–26 test season isolated from model development.

## Exploratory trend notebook

`notebooks/01_pregame_trends.ipynb` explains and displays the analysis. `reports/2021-22/pregame_trends.html` is the executed, browser-readable export; opening it requires no Python. PNG charts and JSON summary tables are saved alongside it. Feature data and its provenance manifest live in `data/features/2021-22/`.

To regenerate from the local DuckDB dataset, install the analysis extras in your environment and run:

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[dev,analysis]'
.\.venv\Scripts\python.exe scripts/build_trend_notebook.py
```

The script rebuilds and executes the notebook, refreshing the derived reports/features. It does not download or modify raw results or the DuckDB database. It supports running from this project directory and uses the invoking Python for the notebook kernel. The development run used the original Codex development environment; install the extras locally to reproduce it in this Documents copy.

Features use only strictly earlier games in the same season: prior win percentage, prior average margin, previous-five-game win percentage, previous-ten-game scoring margin, and calendar rest days. Missing histories are retained. The main feature plots share a 1,073-game cohort in which both teams have ten earlier games. Rule summaries exclude each feature's ties and therefore use different denominators; they are not a fair model ranking.

The full test suite now has **30 passing tests**, including hand-calculated history checks, season resets, input-order invariance, and tests proving current/future outcomes cannot affect current pre-game features. This is descriptive analysis of one training season; it provides no held-out accuracy or calibration claim.

## Lead size and time remaining · early timeline exploration

At your request, a separate exploratory analysis now examines how in-game leads relate to eventual wins. It does not change the selected MVP stack or implement a live prediction model.

- Notebook: `notebooks/02_lead_size_and_time.ipynb`.
- Browser-readable executed report: `reports/timeline-2021-22/lead_size_and_time.html`.
- Charts, counts, Wilson intervals, and complete game audit: `reports/timeline-2021-22/`.
- Checkpoint data and provenance: `data/cleaned/2021-22-timeline/`.
- Cached upstream season file: `data/raw/espn-pbp-2021-22/`.

Regenerate with the analysis environment:

```powershell
.\.venv\Scripts\python.exe scripts/collect_pbp.py
.\.venv\Scripts\python.exe scripts/build_timeline_notebook.py
```

The collector downloads one 2022-ending season asset from SportsDataverse's ESPN NBA play-by-play release and verifies its size/digest. Later runs verify and reuse the cached file. The notebook reads that file and the existing NBA DuckDB results without modifying either. It refreshes only its derived outputs.

Matchups are joined by date and home/away teams after explicit abbreviation normalization, never by assuming ESPN IDs equal NBA IDs. All 1,230 NBA regular-season matchups match the file. After integrity/coverage checks, **1,225 games** remain: three are excluded for decreasing/inconsistent score sequences (one also has a final score mismatch), and two for missing verified opening states. The extra All-Star game tagged as regular-season in the upstream feed is excluded by matching against our NBA regular-season schedule.

We sample end-Q1, halftime, end-Q3, and Q4 with five, two, and one minute left. One game contributes once per checkpoint. The leader's eventual win includes overtime; ties have no leader and are reported separately. At clock boundaries, all events at that exact clock are included, with no following-quarter events at quarter-end checkpoints. `game_play_number` preserves provider feed order; ESPN `sequence_number` is not reliably in game-clock order in this file.

This provider-cleaned retrospective source can incorporate score corrections or upstream score reconstruction. It is not a verified archive of information exactly as published at each moment. These rates are descriptive associations, not causal effects, calibrated probabilities, or held-out model results. Filtering bad feeds may also introduce selection bias. Full uncertainty/count tables accompany the charts; 100% observed wins is not certainty.

The full suite now has **43 passing tests**, covering clock boundaries, same-clock events, future-event exclusion, ties, overtime, source inconsistencies, and duplicate observations in addition to the previous pipeline and pre-game checks.

The notebook executed successfully, and all **7,350 checkpoint selections** matched an independent SQL selection from the raw feed. The source NBA results database remained unchanged. For example, an exact five-point lead was followed by a win in 50/76 halftime observations (65.8%), 52/64 with five minutes remaining (81.3%), and 53/60 with two minutes remaining (88.3%). These checkpoint groups contain different games and are not a single set of leads followed over time.

Source documentation: [SportsDataverse/hoopR play-by-play](https://hoopr.sportsdataverse.org/reference/load_nba_pbp.html), [upstream loader](https://github.com/sportsdataverse/hoopR/blob/main/R/load_nba.R), and [release assets](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nba_pbp).

## Pre-game player form and availability

Player factors are now joined to the existing pre-game team factors for all **1,230 games**. Source player logs contain **26,039 player-game records covering 605 players**; the chronological builder produced **38,776 pre-game player estimates**.

The default forecast cutoff is **00:00 America/New_York on game day**. Only prior-date performance and injury reports published at or before that cutoff are eligible. This conservative cutoff is necessary because the existing game table has dates rather than verified tipoff timestamps; same-day injury updates are intentionally unavailable to this forecast version.

Files and tables:

- `data/features/2021-22-player/game_features.parquet`: existing pre-game features plus home/away player factors and their differences.
- `team_factors.parquet`, `player_rotations.parquet`, `report_audit.parquet`, and a provenance `manifest.json` in the same directory.
- DuckDB tables `pregame_player_factors` and `pregame_player_rotations`. The original `games` table is preserved and independently compared to cleaned Parquet.
- Executed notebook `notebooks/03_pregame_player_factors.ipynb` and browser-readable report `reports/players-2021-22/pregame_player_factors.html`.

Run the analysis environment's Python from the project directory:

```powershell
.\.venv\Scripts\python.exe scripts/collect_player_data.py
.\.venv\Scripts\python.exe scripts/build_player_features.py
.\.venv\Scripts\python.exe scripts/build_player_notebook.py
```

The collector reuses checksum-verified caches. The builder refreshes only derived player files/tables. It does not change game outcomes. Adding derived tables changes the DuckDB file fingerprint even when original game rows are unchanged; the cleaned games Parquet checksum provides a stable source reference.

The feature layer calculates minutes-weighted recent production, season-to-date production, recent-form changes, estimated shooting efficiency, assists, rebounds, turnovers, projected out/uncertain rotation minutes, and changes after replacement-minute redistribution. Current-game `AVAILABLE_FLAG`, ranks, DNPs, actual participants and minutes are never forecast inputs. Missing reports and unmatched injury identities do not become healthy-player assumptions. Probable/questionable/doubtful players have conditional scenarios rather than invented participation probabilities.

Coverage at this cutoff: **2,021 of 2,460 team-games** have submitted reports, 439 lack them, and 159 have unmatched listed player identities. **701 games** have usable availability-adjusted comparisons for both teams. The audit also records 1,692 listed player rows without earlier performance history. Those players receive no invented contribution estimate.

The inferred rotation uses prior participants and known report identities, not a verified transaction/roster archive. New players, trades, returning players and minute restrictions remain limitations. The box-production proxy does not isolate causal player impact or fully represent defense. Long absences may already be reflected in recent team rotations. See the notebook for the exact formulas and assumptions.

**52 tests passed.** Every one of the 38,776 player-form estimates matched an independent SQL calculation; minute totals/caps, injury removal, source hashes, and preservation of original game results were also checked. These features are ready for later chronological model comparison. Their effect on win probability must be learned and validated rather than assigned a fixed injury deduction.

Sources: [NBA PlayerGameLogs](https://github.com/swar/nba_api/blob/master/docs/nba_api/stats/endpoints/playergamelogs.md) and [SportsDataverse injury-report schema](https://py.sportsdataverse.org/docs/nba/reference/loaders/stats#load_nba_stats_injury_report).
