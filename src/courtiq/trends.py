"""Pre-game features for exploratory analysis, not a trained prediction model."""

import numpy as np
import pandas as pd

MEASURES = ["prior_games", "prior_win_pct", "prior_avg_margin", "last5_win_pct",
            "last10_avg_margin", "rest_days", "latest_prior_game_date"]


def pregame_features(games: pd.DataFrame) -> pd.DataFrame:
    """Use earlier games in the same season; never include the current outcome.

    Same-team/same-date games are rejected because dates cannot order tipoffs.
    Opening-day and incomplete rolling histories stay missing, not zero-filled.
    """
    if games.empty or games.game_id.duplicated().any():
        raise ValueError("Expected nonempty games with unique game IDs")
    frames = []
    for side, other in [("home", "away"), ("away", "home")]:
        frames.append(pd.DataFrame({
            "game_id": games.game_id, "season": games.season,
            "game_date": pd.to_datetime(games.game_date).dt.normalize(),
            "team_id": games[f"{side}_team_id"],
            "win": (games[f"{side}_score"] > games[f"{other}_score"]).astype(int),
            "margin": games[f"{side}_score"] - games[f"{other}_score"],
        }))
    team_games = pd.concat(frames, ignore_index=True).sort_values(["season", "team_id", "game_date", "game_id"])
    if team_games.duplicated(["season", "team_id", "game_date"]).any():
        raise ValueError("Multiple games for one team on one date; reliable tipoff times required")
    histories = []
    for _, history in team_games.groupby(["season", "team_id"], sort=False):
        h = history.copy()
        h["prior_games"] = np.arange(len(h))
        h["prior_win_pct"] = h.win.shift(1).expanding().mean()
        h["prior_avg_margin"] = h.margin.shift(1).expanding().mean()
        h["last5_win_pct"] = h.win.shift(1).rolling(5, min_periods=5).mean()
        h["last10_avg_margin"] = h.margin.shift(1).rolling(10, min_periods=10).mean()
        h["latest_prior_game_date"] = h.game_date.shift(1)
        h["rest_days"] = (h.game_date - h.latest_prior_game_date).dt.days - 1
        histories.append(h)
    history = pd.concat(histories, ignore_index=True)
    result = games.copy()
    result["game_date"] = pd.to_datetime(result.game_date).dt.normalize()
    for side in ("home", "away"):
        lookup = history[["game_id", "team_id", *MEASURES]].rename(columns={
            "team_id": f"{side}_team_id", **{m: f"{side}_{m}" for m in MEASURES}})
        result = result.merge(lookup, on=["game_id", f"{side}_team_id"], validate="one_to_one")
    for measure in ["prior_win_pct", "prior_avg_margin", "last5_win_pct", "last10_avg_margin", "rest_days"]:
        result[f"{measure}_advantage"] = result[f"home_{measure}"] - result[f"away_{measure}"]
    for side in ("home", "away"):
        known = result[f"{side}_latest_prior_game_date"].notna()
        if not (result.loc[known, f"{side}_latest_prior_game_date"] < result.loc[known, "game_date"]).all():
            raise ValueError("Feature history reaches the prediction date")
    return result.sort_values(["game_date", "game_id"]).reset_index(drop=True)


def rate_summary(frame: pd.DataFrame, group_column: str) -> pd.DataFrame:
    """Home win rates with descriptive 95% Wilson intervals and sample counts.

    Games involving the same teams are dependent; these intervals are rough
    descriptive guides, not adjusted significance tests or causal estimates.
    """
    summary = frame.groupby(group_column, observed=False).home_win.agg(games="count", home_wins="sum")
    summary = summary[summary.games > 0].copy()
    n = summary.games
    p = summary.home_wins / n
    z = 1.959963984540054
    center = (p + z*z/(2*n)) / (1 + z*z/n)
    width = z * np.sqrt(p*(1-p)/n + z*z/(4*n*n)) / (1 + z*z/n)
    summary["home_win_rate"] = p
    summary["lower_95"] = center - width
    summary["upper_95"] = center + width
    return summary.reset_index()
