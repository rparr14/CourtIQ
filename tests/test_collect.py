import json

import pandas as pd
import pytest

from courtiq.collect import collect, validate


@pytest.fixture
def game():
    # Synthetic fixture for validation only; these are not historical results.
    return pd.DataFrame([
        {"SEASON_ID": "22021", "GAME_ID": "0022100001", "TEAM_ID": 1,
         "TEAM_ABBREVIATION": "AAA", "GAME_DATE": "2021-10-19", "MATCHUP": "AAA vs. BBB", "WL": "W", "PTS": 110},
        {"SEASON_ID": "22021", "GAME_ID": "0022100001", "TEAM_ID": 2,
         "TEAM_ABBREVIATION": "BBB", "GAME_DATE": "2021-10-19", "MATCHUP": "BBB @ AAA", "WL": "L", "PTS": 100},
    ])


def check(game):
    return validate(game, expected_games=1, expected_teams=2, games_per_team=1)


def test_valid_pair(game):
    assert check(game)["unique_games"] == 1


@pytest.mark.parametrize("column,value", [
    ("WL", "L"), ("PTS", 100), ("MATCHUP", "AAA @ BBB"),
    ("GAME_DATE", "2022-10-19"), ("SEASON_ID", "42021"),
    ("TEAM_ID", None), ("PTS", -1), ("GAME_ID", "0042100001"),
])
def test_rejects_corrupted_results(game, column, value):
    game.loc[0, column] = value
    with pytest.raises(ValueError):
        check(game)


def test_rejects_duplicate(game):
    with pytest.raises(ValueError, match="Duplicate"):
        check(pd.concat([game, game.iloc[[0]]]))


def test_rejects_partial_season(game):
    with pytest.raises(ValueError, match="1230"):
        validate(game)


def test_refuses_overwrite_before_request(tmp_path, monkeypatch):
    (tmp_path / "response.json").write_text("preserve me")
    def unexpected_request(**kwargs):
        pytest.fail("Must not download when output directory contains data")
    monkeypatch.setattr("courtiq.collect.leaguegamelog.LeagueGameLog", unexpected_request)
    with pytest.raises(FileExistsError):
        collect(tmp_path)
    assert (tmp_path / "response.json").read_text() == "preserve me"


def test_preserves_response_on_validation_failure(tmp_path, monkeypatch, game):
    class FakeResponse:
        def get_response(self):
            return json.dumps({"fixture": "partial season"})
    class FakeDataset:
        def get_data_frame(self):
            return game
    class FakeEndpoint:
        nba_response = FakeResponse()
        league_game_log = FakeDataset()
    monkeypatch.setattr("courtiq.collect.leaguegamelog.LeagueGameLog", lambda **kwargs: FakeEndpoint())
    with pytest.raises(ValueError, match="1230"):
        collect(tmp_path)
    assert json.loads((tmp_path / "response.json").read_text()) == {"fixture": "partial season"}
    assert not (tmp_path / "manifest.json").exists()
    assert not (tmp_path / "team_game_logs.parquet").exists()


def test_transport_failure_is_not_silently_skipped(tmp_path, monkeypatch):
    def fail(**kwargs):
        raise TimeoutError("source unavailable")
    monkeypatch.setattr("courtiq.collect.leaguegamelog.LeagueGameLog", fail)
    with pytest.raises(TimeoutError):
        collect(tmp_path)
    assert not (tmp_path / "manifest.json").exists()


def test_successful_storage_round_trip(tmp_path, monkeypatch, game):
    class FakeEndpoint:
        nba_response = type("Response", (), {"get_response": lambda self: '{"synthetic":true}'})()
        league_game_log = type("Dataset", (), {"get_data_frame": lambda self: game})()
    monkeypatch.setattr("courtiq.collect.leaguegamelog.LeagueGameLog", lambda **kwargs: FakeEndpoint())
    # Tiny fixture exercises storage; production validation still requires a full season.
    monkeypatch.setattr("courtiq.collect.validate", check)
    assert collect(tmp_path)["unique_games"] == 1
    pd.testing.assert_frame_equal(game, pd.read_parquet(tmp_path / "team_game_logs.parquet"))
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["validation"]["team_game_rows"] == 2
    assert set(manifest["sha256"]) == {"response.json", "team_game_logs.parquet"}
