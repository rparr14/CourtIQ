"""Step 1: preserve and validate 2021–22 team game logs before modeling."""

import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import logging
from pathlib import Path

import pandas as pd
from nba_api.stats.endpoints import leaguegamelog

SEASON = "2021-22"
PARAMETERS = {
    "season": SEASON,
    "season_type_all_star": "Regular Season",
    "league_id": "00",
    "player_or_team_abbreviation": "T",
}


def validate(frame: pd.DataFrame, expected_games: int = 1230,
             expected_teams: int = 30, games_per_team: int = 82) -> dict:
    """Reject incomplete/contradictory results; never silently drop records."""
    required = {"SEASON_ID", "TEAM_ID", "TEAM_ABBREVIATION", "GAME_ID",
                "GAME_DATE", "MATCHUP", "WL", "PTS"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")
    if frame[list(required)].isna().any().any():
        raise ValueError("Nulls in required fields")
    if frame.duplicated(["GAME_ID", "TEAM_ID"]).any():
        raise ValueError("Duplicate team/game records")
    if not frame["SEASON_ID"].astype(str).eq("22021").all():
        raise ValueError("Results contain a different season or game type")
    if not frame["GAME_ID"].astype(str).str.fullmatch(r"00221\d{5}").all():
        raise ValueError("Unexpected regular-season game identifiers")
    dates = pd.to_datetime(frame["GAME_DATE"], errors="raise")
    if not dates.between("2021-10-19", "2022-04-10").all():
        raise ValueError("Game dates outside the 2021–22 regular season")
    points = pd.to_numeric(frame["PTS"], errors="raise")
    if not ((points >= 0) & (points % 1 == 0)).all():
        raise ValueError("Scores must be nonnegative integers")
    if len(frame) != expected_games * 2 or frame["GAME_ID"].nunique() != expected_games:
        raise ValueError(f"Expected {expected_games} games / {2 * expected_games} rows; "
                         f"received {frame['GAME_ID'].nunique()} games / {len(frame)} rows")
    if frame["TEAM_ID"].nunique() != expected_teams:
        raise ValueError(f"Expected {expected_teams} teams")
    if not frame.groupby("TEAM_ID").size().eq(games_per_team).all():
        raise ValueError(f"Expected {games_per_team} games per team")
    for game_id, game in frame.groupby("GAME_ID"):
        if len(game) != 2 or game["TEAM_ID"].nunique() != 2:
            raise ValueError(f"{game_id}: expected two distinct teams")
        if pd.to_datetime(game["GAME_DATE"]).nunique() != 1:
            raise ValueError(f"{game_id}: inconsistent dates")
        home = game[game["MATCHUP"].str.contains(" vs. ", regex=False)]
        away = game[game["MATCHUP"].str.contains(" @ ", regex=False)]
        if len(home) != 1 or len(away) != 1:
            raise ValueError(f"{game_id}: expected one home and one away row")
        h, a = home.iloc[0], away.iloc[0]
        if (h["MATCHUP"] != f"{h['TEAM_ABBREVIATION']} vs. {a['TEAM_ABBREVIATION']}"
                or a["MATCHUP"] != f"{a['TEAM_ABBREVIATION']} @ {h['TEAM_ABBREVIATION']}"):
            raise ValueError(f"{game_id}: matchup teams disagree")
        hp, ap = float(h["PTS"]), float(a["PTS"])
        if hp == ap or h["WL"] != ("W" if hp > ap else "L") or a["WL"] != ("W" if ap > hp else "L"):
            raise ValueError(f"{game_id}: scores and outcomes disagree")
    return {"season": SEASON, "team_game_rows": len(frame),
            "unique_games": int(frame["GAME_ID"].nunique()),
            "teams": int(frame["TEAM_ID"].nunique()),
            "first_game": str(dates.min().date()), "last_game": str(dates.max().date()),
            "columns": list(frame.columns)}


def collect(output_dir: Path, timeout: float = 30) -> dict:
    """Make one bounded request; save raw JSON even if validation fails.

    Each attempt needs a new directory so source records cannot be overwritten.
    Reuse the resulting Parquet in later steps instead of downloading again.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    if any(output_dir.iterdir()):
        raise FileExistsError(f"{output_dir} is not empty. Inspect existing data; "
                              "use a new --output-dir for a deliberate new download.")
    logging.info("Requesting %s regular season (one request, timeout=%ss)", SEASON, timeout)
    endpoint = leaguegamelog.LeagueGameLog(**PARAMETERS, timeout=timeout)
    raw_path = output_dir / "response.json"
    raw_path.write_text(endpoint.nba_response.get_response(), encoding="utf-8")
    frame = endpoint.league_game_log.get_data_frame()
    logging.info("Received %s rows; fields: %s", len(frame), ", ".join(frame.columns))
    summary = validate(frame)
    parquet_path = output_dir / "team_game_logs.parquet"
    frame.to_parquet(parquet_path, engine="pyarrow", index=False)
    # Round-trip the stored file so a successful run means the artifact is usable.
    pd.testing.assert_frame_equal(frame, pd.read_parquet(parquet_path))
    manifest = {
        "dataset_version": "2021-22-team-game-logs-v1",
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": "https://stats.nba.com/stats/leaguegamelog",
        "request_parameters": PARAMETERS,
        "packages": {name: version(name) for name in ("nba_api", "pandas", "pyarrow")},
        "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in (raw_path, parquet_path)},
        "validation": summary,
        "usage": "Post-game results only. Not pre-game features or injury information.",
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("data/raw/2021-22"))
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        summary = collect(args.output_dir, args.timeout)
    except Exception:
        logging.exception("Collection failed; no dataset success is claimed. Inspect any saved raw response.")
        return 1
    print(json.dumps(summary, indent=2))
    print(f"Validated dataset saved to {args.output_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
