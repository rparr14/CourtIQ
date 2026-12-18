2026–27 current-season model integration

This is an early-season research release, not a claim of established calibration. The page exposes three modes: the original margin/time form using a current-season Elo strength prior; that baseline with a current-season calibration; and an experimental full model. The provisional recalibrated baseline is the default. The full model performed worse on the later-game diagnostic and is not promoted as an improvement.

Data and time boundaries

- ESPN daily scoreboards yielded 154 regular-season games for October 20–November 9, 2026. Only the 146 completed games dated before November 9 were eligible for fitting. Tonight's results never enter fitting or player history.
- 107 games passed monotonic clock/score, final-score and shooting reconciliation checks. 39 games were excluded, creating potential coverage/selection bias. Retrospective provider corrections mean this is not an as-published replay.
- Twenty fixed regulation snapshots per included game. Every snapshot uses only plays at or before its checkpoint. Gaps exceeding 90 seconds suppress a snapshot. Games with score corrections or inconsistent final shooting totals are excluded.
- Fit: 52 games October 20–30; calibration: 34 games October 31–November 4; later diagnostic: 21 games November 5–8. Entire games and dates stay in one split. The later slice was inspected during parser QA; it is an exploratory diagnostic, not a fresh independent final test. A future untouched cohort is still needed.
- The planned 2025–26 final-test dataset was not accessed.

Features

1. Pregame strength: Elo rebuilt chronologically from this season, initialized at 1500 with home advantage 65 and K=20. All predictions on a calendar day precede that day's outcome updates. The website's season models use the same Elo prior as the offline check, eliminating the prior ESPN/Elo training-serving mismatch. Original frozen ESPN pregame percentages remain a comparison only.
2. Score margin and regulation seconds remaining. Their coefficients are constrained nonnegative, as is the pregame-strength coefficient; current-season calibration slopes are positive.
3. Inferred possession from rebounds, turnovers, made baskets, free-throw sequence and jump-ball events. Ambiguous states remain unknown. Estimated possession counts use FGA − offensive player rebounds + TOV + 0.44×FTA and are displayed as estimates.
4. Quarter fouls and a player-foul-trouble proxy. An offensive-foul turnover is not counted as a second personal foul. Technical/violation events are excluded from personal-foul counts. Quarter counters reset; player fouls persist.
5. Five-player lineup reconstructed from actual starters and substitutions. An unexplained participant outside those five invalidates the reconstruction. At a fully synchronized live header/last-play state, an explicit active-five feed may supply the current five. Never use final active-five flags at earlier historical checkpoints.
6. Production proxy for on-floor players from strictly earlier-date performances, shrunk toward 20 production units per 36 over 100 prior minutes. This is not adjusted plus/minus or a causal impact estimate. Expected rotation minutes use the preceding five team games with absences counted as zero. Identity lookups can use current rosters, but future performance never enters the proxy.
7. Out-player rotation impact and uncertain-status rotation minutes from archived NBA reports selected at or before scheduled tipoff, distributed by SportsDataverse. Names are matched through ESPN identities; unmatched identities and unsubmitted reports remain flagged. Live summaries supply current reported injuries when available. They can differ from archived report timing and coverage. No invented participation probabilities. Uncertain-status weight is zero in this small fit because training data did not support learning it. A player with no earlier appearances has no established rotation impact.
8. Current shooting: smoothed effective FG and FT differences, reconstructed play by play. eFG prior: 20 attempts at 54%; FT prior: 10 attempts at 78%. Missed team heaves are included in PBP team attempts even when omitted from individual box-score totals. See https://www.nba.com/news/nbas-heave-rule-will-allow-deep-end-of-quarter-shots-without-hurting-shooting-percentages.
9. Explicit possession, lineup and injury missingness indicators. Missing injury coverage is not a healthy roster; inferred possession is not a verified tracking feed.

Model and evaluation

The all-factor candidate is a constrained L2 logistic regression. Standardization uses training data only; regularization was fixed before the initial evaluation. Its positive-slope, regularized Platt calibration uses only the calibration split. The default baseline's separate Platt scaling is fitted on that same calibration split. Inputs, per-feature log-odds terms, intercept and final sigmoid are visible on each card. Coefficients are predictive associations and must not be described as causal benefits of injury, fouls or substitutions.

Later diagnostic Brier: baseline 0.0975; provisional recalibration 0.0965; full candidate 0.1371. The tiny baseline difference is not evidence of a reliable gain. Full-model test coverage: possession 85.0%, lineup 86.7%, injury 81.0%. Game-cluster bootstrap uncertainty and reliability bins are in public/data/season-model.json. Multiple states within a game are correlated; do not interpret 420 diagnostic states as 420 independent games.

The model is regulation-only. Overtime uses the older explicitly unvalidated margin/time fallback and must not be called season-calibrated. Confirmed final results alone produce exactly 100/0. Stale or invalid data suppress experimental live estimates. The original ESPN pregame snapshot is genuinely frozen before tipoff; new model pregame values for tonight are reconstructions produced after tipoff from earlier-date histories, not forecasts published beforehand.

Reproduction

Python environment needs pandas, numpy, pyarrow, requests, scipy and scikit-learn (installed in the existing CourtIQ venv). Source data: Documents/CourtIQ/data/raw/espn-2026-27. Intermediate states, contexts, audits and fitted report: data/features/2026-27-live.

Run scripts/season/collect_current_season.py; prepare_season_context.py; node scripts/season/build_season_states.mjs; fit_current_season.py. Copy the resulting model.json to src/season-model.json and public/data/season-model.json, then run node scripts/season/export_contexts.mjs. These collection scripts have an explicit November 9 snapshot cutoff; advancing the dataset requires an intentional cutoff update and a new untouched evaluation window. Live browser polling refreshes scores and current factors, not the training fit or scheduled slate.

Validate with node --test tests/*.test.mjs and npm run build. The exact same src/seasonFeatures.mjs and seasonPredict.mjs are used offline and in the browser.
