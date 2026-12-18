import json

import duckdb
import pandas as pd
import pytest

from courtiq.normalize import build, digest, normalize


@pytest.fixture
def paired_game():
    # Away row first: pairing cannot rely on API row order. Synthetic values only.
    return pd.DataFrame([
        {"SEASON_ID": "22021", "GAME_ID": "0022100001", "TEAM_ID": 2,
         "TEAM_ABBREVIATION": "BBB", "GAME_DATE": "2021-10-19", "MATCHUP": "BBB @ AAA", "WL": "W", "PTS": 110},
        {"SEASON_ID": "22021", "GAME_ID": "0022100001", "TEAM_ID": 1,
         "TEAM_ABBREVIATION": "AAA", "GAME_DATE": "2021-10-19", "MATCHUP": "AAA vs. BBB", "WL": "L", "PTS": 100},
    ])


def small_normalize(frame):
    return normalize(frame, expected_games=1, expected_teams=2, games_per_team=1)


def test_pairs_by_id_and_preserves_leading_zeros(paired_game):
    games = small_normalize(paired_game)
    row = games.iloc[0]
    assert row.game_id == "0022100001"
    assert row.home_team_id == 1 and row.away_team_id == 2
    assert row.home_score == 100 and row.away_score == 110
    assert not row.home_win and row.winner_team_id == 2
    pd.testing.assert_frame_equal(games, small_normalize(paired_game.iloc[::-1]))


def test_home_win_and_input_not_mutated(paired_game):
    paired_game.loc[0, ["PTS", "WL"]] = [90, "L"]
    paired_game.loc[1, "WL"] = "W"
    original = paired_game.copy(deep=True)
    games = small_normalize(paired_game)
    assert games.iloc[0].home_win
    assert games.iloc[0].winner_team_id == 1
    pd.testing.assert_frame_equal(original, paired_game)


@pytest.mark.parametrize("column,value", [("WL", "L"), ("TEAM_ID", 2.5), ("MATCHUP", "BBB @ CCC")])
def test_bad_pair_is_rejected(paired_game, column, value):
    paired_game[column] = paired_game[column].astype(object)
    paired_game.loc[0, column] = value
    with pytest.raises(ValueError):
        small_normalize(paired_game)


def prepare_raw(tmp_path, paired_game):
    raw = tmp_path / "raw"
    raw.mkdir()
    path = raw / "team_game_logs.parquet"
    paired_game.to_parquet(path, index=False)
    (raw / "manifest.json").write_text(json.dumps({
        "dataset_version": "synthetic-test", "sha256": {path.name: digest(path)}
    }))
    return raw


def test_real_parquet_and_duckdb_import_then_duplicate_refusal(tmp_path, paired_game, monkeypatch):
    raw = prepare_raw(tmp_path, paired_game)
    monkeypatch.setattr("courtiq.normalize.normalize", small_normalize)
    output = tmp_path / "cleaned"
    db = tmp_path / "games.duckdb"
    result = build(raw, output, db)
    assert result["games"] == 1
    assert result["games_parquet_sha256"] == digest(output / "games.parquet")
    with duckdb.connect(str(db), read_only=True) as con:
        assert con.execute("SELECT game_id, home_score, winner_team_id FROM games").fetchone() == ("0022100001", 100, 2)
        assert con.execute("SELECT count(*) FROM dataset_imports").fetchone()[0] == 1
    with pytest.raises(ValueError, match="already imported"):
        build(raw, tmp_path / "second-output", db)
    assert not (tmp_path / "second-output" / "manifest.json").exists()
    with duckdb.connect(str(db), read_only=True) as con:
        assert con.execute("SELECT count(*) FROM games").fetchone()[0] == 1
        assert con.execute("SELECT count(*) FROM dataset_imports").fetchone()[0] == 1


def test_rejects_modified_raw_data_before_output_creation(tmp_path, paired_game):
    raw = prepare_raw(tmp_path, paired_game)
    paired_game.iloc[:1].to_parquet(raw / "team_game_logs.parquet", index=False)
    with pytest.raises(ValueError, match="checksum"):
        build(raw, tmp_path / "cleaned", tmp_path / "games.duckdb")
    assert not (tmp_path / "cleaned").exists()


def test_existing_output_is_preserved(tmp_path, paired_game, monkeypatch):
    raw = prepare_raw(tmp_path, paired_game)
    monkeypatch.setattr("courtiq.normalize.normalize", small_normalize)
    output = tmp_path / "cleaned"
    output.mkdir()
    (output / "keep.txt").write_text("original")
    with pytest.raises(FileExistsError):
        build(raw, output, tmp_path / "games.duckdb")
    assert (output / "keep.txt").read_text() == "original"


def test_multiple_games_are_sorted_chronologically(paired_game):
    later = paired_game.copy()
    later["GAME_ID"] = "0022100002"
    later["GAME_DATE"] = "2021-10-21"
    combined = pd.concat([later, paired_game], ignore_index=True)
    games = normalize(combined, expected_games=2, expected_teams=2, games_per_team=2)
    assert games.game_id.tolist() == ["0022100001", "0022100002"]


def test_database_constraint_failure_rolls_back_import(tmp_path, paired_game, monkeypatch):
    raw = prepare_raw(tmp_path, paired_game)
    invalid = small_normalize(paired_game)
    invalid["home_win"] = True  # Deliberately bypass normalization to test SQL protection.
    monkeypatch.setattr("courtiq.normalize.normalize", lambda frame: invalid)
    db = tmp_path / "games.duckdb"
    output = tmp_path / "cleaned"
    with pytest.raises(duckdb.ConstraintException):
        build(raw, output, db)
    with duckdb.connect(str(db), read_only=True) as con:
        assert con.execute("SHOW TABLES").fetchall() == []
    assert not (output / "manifest.json").exists()
