from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

from courtiq.players import allocate_minutes, build_player_factors, join_game_factors, player_form
from courtiq.trends import pregame_features


def fixtures():
    games, logs, reports = [], [], []
    for number in range(1,8):
        day = pd.Timestamp(f'2021-10-{number:02}')
        game_id = f'g{number}'
        games.append({'game_id':game_id,'game_date':day,'season':'2021-22',
            'home_team_id':1,'away_team_id':2,'home_score':60,'away_score':54,'home_win':True})
        for team, score in [(1,10),(2,9)]:
            for player in range(6):
                logs.append({'GAME_ID':game_id,'GAME_DATE':day,'TEAM_ID':team,
                    'PLAYER_ID':team*100+player,'PLAYER_NAME':f'Player {team}-{player}',
                    'MIN':40.,'PTS':score,'REB':3,'AST':2,'STL':1,'BLK':0,'TOV':1,
                    'FGM':4,'FGA':8,'FTM':score-8,'FTA':score-8})
            # One pre-cutoff report per team/game.
            reports.append({'game_id':game_id,'game_date':day,'team_id':float(team),
                'report_datetime':day.to_pydatetime()-timedelta(hours=3), 'person_id':float(team*100),
                'current_status':'Available','reason':'Available'})
    return pd.DataFrame(games), pd.DataFrame(logs), pd.DataFrame(reports)


def test_minutes_are_bounded_and_replacement_minutes_are_redistributed():
    m = allocate_minutes([90,30,20,20,20,20,20])
    assert m.sum()==pytest.approx(240) and m.max()<=48
    assert m[0]==48
    absent = allocate_minutes([0,30,20,20,20,20,20])
    assert absent[0]==0 and absent.sum()==pytest.approx(240)
    assert np.isnan(allocate_minutes([40,40,40,40])).all()


def test_form_uses_total_minutes_and_hand_computed_efficiency():
    _, logs, _ = fixtures()
    history = logs[logs.PLAYER_ID==100].to_dict('records')
    form = player_form(history)
    # EFF: 10+3+2+1-4-1 = 11 per 40 minutes.
    assert form['recent_eff36']==pytest.approx(11/40*36)
    assert form['recent_pts36']==pytest.approx(9)
    assert form['recent_form_change_eff36']==pytest.approx(0)


def test_out_status_removes_minutes_and_missing_reports_stay_missing():
    games, logs, reports = fixtures()
    reports.loc[(reports.game_id=='g7') & (reports.team_id==1),'current_status']='Out'
    reports = reports[~((reports.game_id=='g7') & (reports.team_id==2))]
    teams, players, _ = build_player_factors(games,logs,reports)
    row = players[(players.game_id=='g7') & (players.player_id==100)].iloc[0]
    assert row.baseline_minutes==pytest.approx(40)
    assert row.minutes_if_uncertain_play==0
    home = teams[(teams.game_id=='g7') & (teams.team_id==1)].iloc[0]
    assert home.out_rotation_minutes==pytest.approx(40)
    away = teams[(teams.game_id=='g7') & (teams.team_id==2)].iloc[0]
    assert away.report_missing==1 and pd.isna(away.available_eff36)
    assert pd.isna(away.out_rotation_minutes)


def test_latest_team_report_replaces_old_listing_and_after_cutoff_is_ignored():
    games, logs, reports = fixtures()
    sample = reports[(reports.game_id=='g7') & (reports.team_id==1)].iloc[0].to_dict()
    earlier = {**sample,'report_datetime':pd.Timestamp('2021-10-06 18:00'),'current_status':'Out'}
    future = {**sample,'report_datetime':pd.Timestamp('2021-10-07 01:00'),'current_status':'Out'}
    reports = pd.concat([reports,pd.DataFrame([earlier,future])],ignore_index=True)
    _, players, audit = build_player_factors(games,logs,reports)
    row = players[(players.game_id=='g7') & (players.player_id==100)].iloc[0]
    assert row.status=='Available' and row.minutes_if_uncertain_play>0
    assert (audit.selected_report_time_utc.dropna() <= audit.loc[audit.selected_report_time_utc.notna(),'cutoff_utc']).all()


def test_future_player_performance_and_current_participants_cannot_leak():
    games, logs, reports = fixtures()
    original, roster, _ = build_player_factors(games,logs,reports)
    changed = logs.copy()
    # Keep current team totals valid while changing current/future player strength.
    changed.loc[(changed.GAME_ID=='g6') & (changed.PLAYER_ID==100),'PTS'] += 5
    changed.loc[(changed.GAME_ID=='g6') & (changed.PLAYER_ID==101),'PTS'] -= 5
    changed.loc[(changed.GAME_ID=='g6') & (changed.PLAYER_ID==100),'REB'] += 10
    # A new player in this game's boxscore cannot enter its pre-game rotation.
    changed.loc[(changed.GAME_ID=='g6') & (changed.PLAYER_ID==102),'PLAYER_ID']=999
    updated, updated_roster, _ = build_player_factors(games,changed,reports)
    pd.testing.assert_frame_equal(original[original.game_id=='g6'].reset_index(drop=True),updated[updated.game_id=='g6'].reset_index(drop=True))
    assert 999 not in updated_roster.loc[updated_roster.game_id=='g6','player_id'].tolist()
    assert original.loc[(original.game_id=='g7') & (original.team_id==1),'baseline_eff36'].iloc[0] != updated.loc[(updated.game_id=='g7') & (updated.team_id==1),'baseline_eff36'].iloc[0]


def test_first_games_missing_and_join_preserves_game_count():
    games, logs, reports = fixtures()
    teams, players, _ = build_player_factors(games,logs,reports)
    assert teams.loc[teams.game_id=='g1','baseline_eff36'].isna().all()
    assert not players.game_id.eq('g1').any()
    extended = join_game_factors(pregame_features(games),teams)
    assert len(extended)==len(games)
    assert 'player_available_eff36_advantage' in extended


def test_uncertain_players_have_scenarios_not_fixed_probability():
    games, logs, reports = fixtures()
    reports.loc[(reports.game_id=='g7') & (reports.team_id==1),'current_status']='Questionable'
    _, players, _ = build_player_factors(games,logs,reports)
    row=players[(players.game_id=='g7') & (players.player_id==100)].iloc[0]
    assert row.minutes_if_uncertain_play>0
    assert row.minutes_if_all_uncertain_out==0


def test_conflicting_boxscores_are_rejected():
    games, logs, reports = fixtures()
    logs.loc[0,'PTS']+=1
    with pytest.raises(ValueError,match='scoring totals'):
        build_player_factors(games,logs,reports)


def test_unmatched_injury_identity_cannot_be_treated_as_healthy():
    games, logs, reports = fixtures()
    reports.loc[(reports.game_id=='g7') & (reports.team_id==1),'person_id']=np.nan
    reports.loc[(reports.game_id=='g7') & (reports.team_id==1),'current_status']='Out'
    teams,_,_=build_player_factors(games,logs,reports)
    row=teams[(teams.game_id=='g7') & (teams.team_id==1)].iloc[0]
    assert row.report_missing==0 and row.availability_identity_incomplete==1
    assert pd.isna(row.available_eff36) and pd.isna(row.out_rotation_minutes)
    assert pd.notna(row.baseline_eff36)
