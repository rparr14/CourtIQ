from datetime import datetime, timedelta

import pandas as pd
import pytest

from courtiq.trends import pregame_features, rate_summary


def sample_games():
    rows = []
    for i in range(12):
        rows.append({"game_id": f"g{i:02}", "season": "s1", "game_date": datetime(2021, 10, 1) + timedelta(days=2*i),
                     "home_team_id": 1, "away_team_id": 2, "home_score": 100+i+int(i>=5),
                     "away_score": 105, "home_win": i>=5})
    return pd.DataFrame(rows)


def test_hand_computed_history_and_missing_openers():
    f = pregame_features(sample_games())
    assert pd.isna(f.loc[0, "home_prior_win_pct"])
    assert pd.isna(f.loc[0, "home_rest_days"])
    assert pd.isna(f.loc[4, "home_last5_win_pct"])
    assert f.loc[5, "home_last5_win_pct"] == 0
    assert f.loc[1, "home_prior_avg_margin"] == -5
    assert f.loc[1, "home_rest_days"] == 1
    assert pd.isna(f.loc[9, "home_last10_avg_margin"])
    assert f.loc[10, "home_last10_avg_margin"] == pytest.approx(0)
    assert f.loc[10, "home_prior_win_pct"] == pytest.approx(0.5)


def test_current_and_future_outcomes_cannot_change_pregame_features():
    original = sample_games()
    changed = original.copy()
    changed.loc[7:, "home_score"] = 300
    changed.loc[7:, "home_win"] = True
    a, b = pregame_features(original), pregame_features(changed)
    feature_columns = [c for c in a if c not in original.columns]
    pd.testing.assert_frame_equal(a.loc[:7, feature_columns], b.loc[:7, feature_columns])
    assert a.loc[8, "home_prior_avg_margin"] != b.loc[8, "home_prior_avg_margin"]


def test_shuffle_invariance_and_season_reset():
    games = sample_games()
    pd.testing.assert_frame_equal(pregame_features(games), pregame_features(games.sample(frac=1, random_state=7)))
    games.loc[6:, "season"] = "s2"
    f = pregame_features(games)
    assert f.loc[6, "home_prior_games"] == 0
    assert pd.isna(f.loc[6, "home_prior_win_pct"])


def test_rejects_ambiguous_same_date():
    games = sample_games()
    games.loc[1, "game_date"] = games.loc[0, "game_date"]
    with pytest.raises(ValueError, match="Multiple games"):
        pregame_features(games)


def test_wilson_summary_counts_and_bounds():
    data = pd.DataFrame({"group": ["a"]*4, "home_win": [True, False, True, False]})
    summary = rate_summary(data, "group").iloc[0]
    assert summary.games == 4 and summary.home_win_rate == 0.5
    assert 0 < summary.lower_95 < 0.5 < summary.upper_95 < 1
