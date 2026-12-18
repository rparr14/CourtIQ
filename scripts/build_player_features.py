"""Build pre-game player factors and add them to the local analytical database."""
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from courtiq.players import build_player_factors, join_game_factors
from courtiq.trends import pregame_features


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    directory = ROOT/'data/features/2021-22-player'
    directory.mkdir(parents=True,exist_ok=True)
    source_paths = [ROOT/'data/raw/player-logs-2021-22/player_game_logs.parquet',
                    ROOT/'data/raw/injury-reports-2021-22/injury_report_2022.parquet']
    for path in source_paths:
        assert sha(path)==json.loads((path.parent/'manifest.json').read_text())['sha256'], 'Source checksum mismatch'
    with duckdb.connect(str(ROOT/'data/courtiq.duckdb'),read_only=True) as con:
        games=con.execute("SELECT * FROM games WHERE season='2021-22' ORDER BY game_date,game_id").df()
    print('Building chronological player factors for',len(games),'games...',flush=True)
    teams, players, audit = build_player_factors(games,pd.read_parquet(source_paths[0]),pd.read_parquet(source_paths[1]),
        progress=lambda count:print('Built',count,'games',flush=True))
    extended = join_game_factors(pregame_features(games),teams)
    assert len(extended)==1230 and len(teams)==2460
    assert not players.duplicated(['game_id','team_id','player_id']).any()
    assert (players.latest_prior_game_date < pd.to_datetime(players.cutoff_utc.dt.tz_convert('America/New_York').dt.date)).all()
    present = players.selected_report_time_utc.notna()
    assert (players.loc[present,'selected_report_time_utc'] <= players.loc[present,'cutoff_utc']).all()
    for name, frame in [('game_features',extended),('team_factors',teams),('player_rotations',players),('report_audit',audit)]:
        path=directory/f'{name}.parquet'
        frame.to_parquet(path,index=False)
        pd.testing.assert_frame_equal(frame,pd.read_parquet(path))
    with duckdb.connect(str(ROOT/'data/courtiq.duckdb')) as con:
        con.execute('BEGIN TRANSACTION')
        try:
            for name, frame in [('pregame_player_factors',extended),('pregame_player_rotations',players)]:
                con.register('incoming_player_data',frame)
                con.execute(f'CREATE OR REPLACE TABLE {name} AS SELECT * FROM incoming_player_data')
            assert con.execute('SELECT count(*) FROM pregame_player_factors').fetchone()[0]==1230
            con.execute('COMMIT')
        except Exception:
            con.execute('ROLLBACK')
            raise
    summary={'games':len(extended),'player_rotation_rows':len(players),'team_games':len(teams),
        'teams_with_submitted_report':int((teams.report_missing==0).sum()),
        'teams_missing_report':int(teams.report_missing.sum()),
        'games_with_two_submitted_reports':int(((extended.home_player_report_missing==0)&(extended.away_player_report_missing==0)).sum()),
        'games_with_available_strength_comparison':int(extended.player_available_eff36_advantage.notna().sum()),
        'team_games_with_unmatched_report_identities':int(teams.availability_identity_incomplete.sum()),
        'unmatched_report_player_rows':int(audit.unmatched_report_players.sum()),
        'reported_player_rows_without_history':int(audit.reported_players_without_history.sum())}
    manifest={'dataset_version':'2021-22-pregame-players-v1','created_at_utc':datetime.now(timezone.utc).isoformat(),
        'sources':{str(p.relative_to(ROOT)):sha(p) for p in source_paths},
        'source_games_parquet_sha256':sha(ROOT/'data/cleaned/2021-22/games.parquet'),
        'packages':{name:version(name) for name in ['nba_api','pandas','numpy','duckdb','pyarrow']},
        'code_sha256':sha(ROOT/'src/courtiq/players.py'),
        'outputs':{p.name:sha(p) for p in directory.glob('*.parquet')},
        'prediction_cutoff':'00:00 America/New_York on game date; prior calendar-date performances only',
        'roster_rule':'previous 10 team-game participants, latest observed team, plus known pre-cutoff report identities',
        'minutes_rule':'previous 5 team-game mean minutes, absent games count zero; conditional redistribution to 240 with cap48',
        'impact_rule':'box production proxy: PTS+REB+AST+STL+BLK-missedFG-missedFT-TOV per36; recent10 shrunk with100 prior-season-to-date minutes',
        'uncertainty':'no assumed participation probabilities; plays / all-uncertain-out scenarios',
        'outcome_columns_never_inputs':['home_score','away_score','home_win','winner_team_id'],
        'limitations':['inferred roster, not transaction archive','no confirmed starters or reliable minute restrictions',
            'player identity crosswalk is retrospective','box production is not isolated causal impact or comprehensive defense',
            'missing/unmatched reports and players are preserved; older injuries may already be reflected in recent rotations'],
        **summary}
    (directory/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2),flush=True)


if __name__=='__main__':
    main()
