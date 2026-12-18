CourtIQ experimental pregame-aware live model

Historical prototype notes. The current 2026–27 integration and model selector are documented in SEASON_MODEL.md. This older formula remains a comparison and an explicitly unvalidated overtime fallback; it is not the new all-factor model.

Pregame probabilities and season records are frozen in public/data/tonight.json from an ESPN snapshot captured before the November 9, 2026 games. They remain visible after tip-off. These are not current-season CourtIQ player-adjusted estimates.

Live log odds = logit(pregame home probability) × sqrt(r) + beta × home score margin / sqrt(r), where r is regulation seconds remaining / 2880, and beta = 0.093. The pregame log-odds contribution declines with remaining time. No ESPN live probability is blended in; that would risk counting the same prior twice.

scripts/fit_live_prior.py fits beta on 5,496 checkpoint states from 916 games dated before March 1, 2022. The six checkpoints per game come from the audited 2021–22 timeline dataset. Evaluation uses 1,854 states from 309 different games from March onward, with no tuning on that evaluation set. The separately fitted margin-only comparator has beta = 0.096. Brier error: 0.1180 with prior versus 0.1255 for margin only. The states within each game are correlated. This is an exploratory chronological evaluation, not a current-season accuracy claim. 2025–26 final-test data remain untouched.

The original training priors are chronological Elo estimates; the website uses ESPN pregame estimates. That mismatch, season drift, retrospective provider corrections, and sparse checkpoint coverage limit transfer. Do not claim the website is calibrated or that these percentages are bookmaker odds. Possession, foul strategy, current lineups and injuries are not separate inputs. The older player feature research is not integrated here.

Overtime uses time left in the current five-minute period; a tied game at the horn assumes another five-minute period. This extension is unvalidated. A one-second floor handles a nonfinal clock of zero. In-progress values stay strictly inside (0, 100) and display <0.1% / >99.9% at extremes; only confirmed final results return exactly 0 or 100. A tie at the horn does not declare a winner. Missing priors or invalid game-state data suppress the live model. Feed failures hide current estimates and retain clearly marked last-received scores; the frozen pregame panel remains available.

public/data/live-model.json and src/model-config.json contain the fitted coefficient, evaluation metrics, source hashes and limitations. To reproduce, run scripts/fit_live_prior.py with the original CourtIQ data paths available, then copy its live-model.json output to both locations and rebuild.

Verification: node --test tests/*.test.mjs; npm run build.
