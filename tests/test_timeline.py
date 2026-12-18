import pandas as pd
import pytest

from courtiq.timeline import checkpoints, leader_rates


@pytest.fixture
def timeline_game():
    events = []
    for period in range(1, 5):
        for clock in range(720, -1, -60):
            elapsed = (period-1)*720+720-clock
            events.append({'game_id': 101, 'game_date': '2021-10-19',
                'home_team_abbrev': 'NY', 'away_team_abbrev': 'GS',
                'home_score': elapsed//60, 'away_score': 0,
                'period_number': period, 'clock_display_value': f'{clock//60}:{clock%60:02}',
                'game_play_number': len(events)+1, 'type_text': 'End Period' if clock == 0 else 'Play',
                'season_type': 2, 'score_source': 'synthetic'})
    events.append({**events[-1], 'game_play_number': len(events)+1, 'type_text': 'End Game'})
    games = pd.DataFrame([{'game_id': '0022100001', 'game_date': '2021-10-19',
        'home_team_abbreviation': 'NYK', 'away_team_abbreviation': 'GSW',
        'home_score': 48, 'away_score': 0, 'home_win': True}])
    return pd.DataFrame(events), games


def test_known_checkpoint_scores_and_shuffled_feed(timeline_game):
    events, games = timeline_game
    states, audit = checkpoints(events.sample(frac=1, random_state=3), games)
    assert audit.status.tolist() == ['included']
    assert states.home_score_at_checkpoint.tolist() == [12,24,36,43,46,47]
    assert (states.selected_event_elapsed <= states.cutoff_elapsed).all()
    assert len(states) == 6 and states.leader_won.all()


def test_later_score_changes_cannot_fill_earlier_state(timeline_game):
    events, games = timeline_game
    original, _ = checkpoints(events, games)
    events.loc[events.index[-1], 'home_score'] = 60
    games.loc[0, 'home_score'] = 60
    changed, _ = checkpoints(events, games)
    pd.testing.assert_series_equal(original.home_score_at_checkpoint, changed.home_score_at_checkpoint)


def test_boundary_does_not_read_next_quarter_and_ties_have_no_leader(timeline_game):
    events, games = timeline_game
    events.loc[events.period_number == 1, 'home_score'] = 0
    states, _ = checkpoints(events, games)
    assert states.iloc[0].home_margin == 0
    assert pd.isna(states.iloc[0].leader_won)
    assert leader_rates(states).games.sum() == 5


@pytest.mark.parametrize('issue', ['wrong_final', 'score_decrease', 'bad_clock', 'duplicate_order', 'missing_quarter_end', 'missing_feed'])
def test_untrustworthy_or_incomplete_source_is_rejected(timeline_game, issue):
    events, games = timeline_game
    if issue == 'wrong_final':
        games.loc[0, 'home_score'] = 49
    elif issue == 'score_decrease':
        events.loc[5, 'home_score'] = 0
    elif issue == 'bad_clock':
        events.loc[5, 'clock_display_value'] = 'unknown'
    elif issue == 'duplicate_order':
        events.loc[5, 'game_play_number'] = events.loc[4, 'game_play_number']
    elif issue == 'missing_quarter_end':
        events = events[~((events.period_number == 2) & (events.type_text == 'End Period'))]
    else:
        games.loc[0, 'home_team_abbreviation'] = 'BOS'
    with pytest.raises(ValueError, match='No games passed'):
        checkpoints(events, games)


def test_rejects_double_counting_snapshots(timeline_game):
    events, games = timeline_game
    states, _ = checkpoints(events, games)
    with pytest.raises(ValueError, match='Duplicate checkpoint'):
        leader_rates(pd.concat([states, states]))


@pytest.mark.parametrize('clock,expected', [('4:59',43), ('5:00',44)])
def test_checkpoint_boundary_and_equal_clock_policy(timeline_game, clock, expected):
    events, games = timeline_game
    events['game_play_number'] *= 2
    boundary = events[(events.period_number == 4) & (events.clock_display_value == '5:00')].iloc[0].to_dict()
    extra = {**boundary, 'game_play_number': boundary['game_play_number']+1,
             'clock_display_value': clock, 'home_score':44}
    states, _ = checkpoints(pd.concat([events, pd.DataFrame([extra])], ignore_index=True), games)
    assert states.loc[states.checkpoint == '5 min left', 'home_score_at_checkpoint'].iloc[0] == expected


def test_overtime_winner_does_not_enter_regulation_scores(timeline_game):
    events, games = timeline_game
    events = events[events.type_text != 'End Game'].copy()
    events.loc[events.index[-1], 'away_score'] = 48
    end = events.iloc[-1].to_dict()
    extra = [
        {**end, 'period_number':5, 'clock_display_value':'5:00', 'type_text':'Play', 'game_play_number':100},
        {**end, 'period_number':5, 'clock_display_value':'0:00', 'type_text':'End Period', 'away_score':50, 'game_play_number':101},
        {**end, 'period_number':5, 'clock_display_value':'0:00', 'type_text':'End Game', 'away_score':50, 'game_play_number':102},
    ]
    games.loc[0, ['away_score','home_win']] = [50,False]
    states, _ = checkpoints(pd.concat([events, pd.DataFrame(extra)], ignore_index=True), games)
    assert states.away_score_at_checkpoint.eq(0).all()
    assert (~states.leader_won.astype(bool)).all()
