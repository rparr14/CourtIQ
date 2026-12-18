"""Step 2: validated team rows -> chronological games -> Parquet and DuckDB."""

import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import logging
from pathlib import Path

import duckdb
import pandas as pd

from courtiq.collect import SEASON, validate


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalize(frame: pd.DataFrame, *, expected_games=1230,
              expected_teams=30, games_per_team=82) -> pd.DataFrame:
    """Pair home/away rows by GAME_ID, never by their position in the file."""
    validate(frame, expected_games, expected_teams, games_per_team)
    team_ids = pd.to_numeric(frame.TEAM_ID, errors="raise")
    if not ((team_ids > 0) & (team_ids % 1 == 0)).all():
        raise ValueError("Team identifiers must be positive integers")
    columns = ["GAME_ID", "GAME_DATE", "TEAM_ID", "TEAM_ABBREVIATION", "PTS"]
    home = frame.loc[frame.MATCHUP.str.contains(" vs. ", regex=False), columns]
    away = frame.loc[frame.MATCHUP.str.contains(" @ ", regex=False), columns]
    pairs = home.merge(away, on="GAME_ID", suffixes=("_home", "_away"), validate="one_to_one")
    games = pd.DataFrame({
        "game_id": pairs.GAME_ID.astype(str),
        "season": SEASON,
        "game_date": pd.to_datetime(pairs.GAME_DATE_home).dt.normalize(),
        "home_team_id": pd.to_numeric(pairs.TEAM_ID_home).astype("int64"),
        "home_team_abbreviation": pairs.TEAM_ABBREVIATION_home.astype(str),
        "away_team_id": pd.to_numeric(pairs.TEAM_ID_away).astype("int64"),
        "away_team_abbreviation": pairs.TEAM_ABBREVIATION_away.astype(str),
        "home_score": pd.to_numeric(pairs.PTS_home).astype("int64"),
        "away_score": pd.to_numeric(pairs.PTS_away).astype("int64"),
    })
    games["home_win"] = games.home_score > games.away_score
    games["winner_team_id"] = games.home_team_id.where(games.home_win, games.away_team_id)
    return games.sort_values(["game_date", "game_id"]).reset_index(drop=True)


def build(raw_dir: Path, output_dir: Path, database: Path) -> dict:
    """Verify source lineage; publish a cleaned dataset and transactional DB import.

    Existing outputs/seasons are never replaced. A failed attempt may leave files
    without a manifest; inspect those before using a new output directory.
    """
    raw_path = raw_dir / "team_game_logs.parquet"
    source_manifest_path = raw_dir / "manifest.json"
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    source_hash = digest(raw_path)
    if source_hash != source_manifest["sha256"][raw_path.name]:
        raise ValueError("Raw Parquet checksum differs from collection manifest")
    games = normalize(pd.read_parquet(raw_path))
    # Exclusive creation prevents overwriting source or earlier cleaned artifacts.
    output_dir.mkdir(parents=True, exist_ok=False)
    database.parent.mkdir(parents=True, exist_ok=True)
    parquet_path = output_dir / "games.parquet"
    games.to_parquet(parquet_path, index=False)
    pd.testing.assert_frame_equal(games, pd.read_parquet(parquet_path))
    created_at = datetime.now(timezone.utc).isoformat()
    manifest = {
        "dataset_version": "2021-22-games-v1", "transform_version": 1,
        "created_at_utc": created_at,
        "source_dataset_version": source_manifest["dataset_version"],
        "source_parquet_sha256": source_hash,
        "source_manifest_sha256": digest(source_manifest_path),
        "games_parquet_sha256": digest(parquet_path),
        "season": SEASON, "games": len(games),
        "first_game": str(games.game_date.min().date()),
        "last_game": str(games.game_date.max().date()),
        "duckdb_version": version("duckdb"),
        "database": str(database.resolve()), "table": "games",
        "usage": "Post-game outcomes. game_date is a date, not a tipoff timestamp.",
    }
    with duckdb.connect(str(database)) as con:
        con.execute("BEGIN TRANSACTION")
        try:
            con.execute("""
                CREATE TABLE IF NOT EXISTS games (
                    game_id VARCHAR PRIMARY KEY, season VARCHAR NOT NULL,
                    game_date DATE NOT NULL,
                    home_team_id BIGINT NOT NULL, home_team_abbreviation VARCHAR NOT NULL,
                    away_team_id BIGINT NOT NULL, away_team_abbreviation VARCHAR NOT NULL,
                    home_score INTEGER NOT NULL CHECK (home_score >= 0),
                    away_score INTEGER NOT NULL CHECK (away_score >= 0),
                    home_win BOOLEAN NOT NULL, winner_team_id BIGINT NOT NULL,
                    CHECK (home_team_id <> away_team_id),
                    CHECK (home_score <> away_score),
                    CHECK (home_win = (home_score > away_score)),
                    CHECK (winner_team_id = CASE WHEN home_win THEN home_team_id ELSE away_team_id END)
                )
            """)
            if con.execute("SELECT count(*) FROM games WHERE season = ?", [SEASON]).fetchone()[0]:
                raise ValueError(f"{SEASON} is already imported; existing database was not changed")
            con.register("incoming_games", games)
            con.execute("INSERT INTO games BY NAME SELECT * FROM incoming_games")
            stored = con.execute("SELECT * FROM games WHERE season = ? ORDER BY game_date, game_id", [SEASON]).df()
            stored["game_date"] = pd.to_datetime(stored.game_date).astype("datetime64[ns]")
            # SQL INTEGER scores read back as int32; compare values after canonical casts.
            stored = stored.astype(games.dtypes.to_dict())
            pd.testing.assert_frame_equal(games, stored)
            con.execute("""CREATE TABLE IF NOT EXISTS dataset_imports (
                season VARCHAR PRIMARY KEY, metadata_json VARCHAR NOT NULL
            )""")
            con.execute("INSERT INTO dataset_imports VALUES (?, ?)", [SEASON, json.dumps(manifest)])
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    # Written last: a manifest plus successful exit marks a complete run.
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw/2021-22"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/cleaned/2021-22"))
    parser.add_argument("--database", type=Path, default=Path("data/courtiq.duckdb"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        manifest = build(args.raw_dir, args.output_dir, args.database)
    except Exception:
        logging.exception("Normalization/import failed; inspect outputs before retrying")
        return 1
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
