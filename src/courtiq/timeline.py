"""Retrospective fixed-checkpoint lead analysis; not a live probability model."""
import numpy as np
import pandas as pd

ALIASES = {'GS': 'GSW', 'NO': 'NOP', 'SA': 'SAS', 'UTAH': 'UTA', 'NY': 'NYK', 'WSH': 'WAS'}
CHECKPOINTS = [('End Q1', 1, 0), ('Halftime', 2, 0), ('End Q3', 3, 0),
               ('5 min left', 4, 300), ('2 min left', 4, 120), ('1 min left', 4, 60)]
LEAD_LABELS = ['1–3', '4–6', '7–9', '10–14', '15+']
PBP_COLUMNS = ['game_id', 'game_date', 'home_team_abbrev', 'away_team_abbrev',
               'home_score', 'away_score', 'period_number', 'clock_display_value',
               'game_play_number', 'type_text', 'season_type', 'score_source']


def checkpoints(pbp: pd.DataFrame, games: pd.DataFrame):
    """Match by date/home/away, audit coverage, sample only clock-earlier events.

    game_play_number is provider feed order; ESPN sequence_number can be out of
    clock order. All events exactly at a checkpoint clock are included. Final
    scores are used for source validation and outcome labels only, never to
    fill missing earlier scores. Overtime affects eventual winner, not clocks.
    """
    p = pbp.loc[pbp.season_type == 2].copy()
    for col in ['game_play_number', 'period_number', 'home_score', 'away_score']:
        p[col] = pd.to_numeric(p[col], errors='raise')
    p['game_date'] = pd.to_datetime(p.game_date).dt.normalize()
    p['home_team_abbreviation'] = p.home_team_abbrev.replace(ALIASES)
    p['away_team_abbreviation'] = p.away_team_abbrev.replace(ALIASES)
    keys = ['game_date', 'home_team_abbreviation', 'away_team_abbreviation']
    metadata = p[['game_id', *keys]].drop_duplicates()
    if metadata.game_id.duplicated().any():
        raise ValueError('Conflicting matchup metadata within a play-by-play game')
    metadata = metadata.rename(columns={'game_id': 'espn_game_id'})
    g = games.copy()
    g['game_date'] = pd.to_datetime(g.game_date).dt.normalize()
    matches = g.merge(metadata, on=keys, how='left', validate='one_to_one')
    parts = p.clock_display_value.str.extract(r'^(\d+):(\d+(?:\.\d+)?)$')
    clock = parts.apply(pd.to_numeric, errors='coerce')
    p['clock_seconds'] = clock[0]*60 + clock[1]
    p['elapsed'] = np.where(p.period_number <= 4,
                            (p.period_number-1)*720 + 720-p.clock_seconds,
                            2880 + (p.period_number-5)*300 + 300-p.clock_seconds)
    groups = {key: part.sort_values('game_play_number') for key, part in p.groupby('game_id')}
    audit, snapshots = [], []
    for row in matches.itertuples(index=False):
        reasons = []
        if pd.isna(row.espn_game_id):
            audit.append({'game_id': row.game_id, 'espn_game_id': None, 'status': 'missing_feed'})
            continue
        events = groups[row.espn_game_id]
        if events.game_play_number.duplicated().any():
            reasons.append('duplicate_feed_order')
        periods = events.period_number
        limits = np.where(periods <= 4, 720, 300)
        if (periods.isna().any() or not ((periods >= 1) & (periods % 1 == 0)).all()
                or events.clock_seconds.isna().any()
                or not ((clock.loc[events.index, 1] >= 0) & (clock.loc[events.index, 1] < 60)).all()
                or not ((events.clock_seconds >= 0) & (events.clock_seconds <= limits)).all()):
            reasons.append('invalid_clock_or_period')
        if events.elapsed.diff().lt(0).any():
            reasons.append('clock_reversal')
        if events[['home_score', 'away_score']].isna().any().any() or not (
                (events[['home_score', 'away_score']] >= 0) &
                (events[['home_score', 'away_score']] % 1 == 0)).all().all():
            reasons.append('invalid_score')
        if events[['home_score', 'away_score']].diff().lt(0).any().any():
            reasons.append('score_decrease')
        first, last = events.iloc[0], events.iloc[-1]
        if first.elapsed != 0 or first.home_score != 0 or first.away_score != 0:
            reasons.append('missing_opening_state')
        if (last.home_score != row.home_score or last.away_score != row.away_score):
            reasons.append('final_score_mismatch')
        if last.type_text != 'End Game' or last.clock_seconds != 0 or last.period_number < 4:
            reasons.append('missing_game_end')
        for period in range(1, 5):
            quarter = events[events.period_number == period]
            if not ((quarter.type_text == 'End Period') & (quarter.clock_seconds == 0)).any():
                reasons.append(f'missing_q{period}_end')
            if (quarter.empty or quarter.elapsed.diff().gt(60).any()
                    or quarter.elapsed.iloc[0]-(period-1)*720 > 60):
                reasons.append(f'q{period}_coverage_gap')
        status = ';'.join(reasons) if reasons else 'included'
        audit.append({'game_id': row.game_id, 'espn_game_id': int(row.espn_game_id),
                      'status': status, 'score_source': ','.join(sorted(events.score_source.dropna().unique()))})
        if reasons:
            continue
        for label, period, remaining in CHECKPOINTS:
            cutoff = (period-1)*720 + 720-remaining
            earlier = events[(events.period_number <= period) & (events.elapsed <= cutoff)]
            state = earlier.iloc[-1]
            margin = int(state.home_score-state.away_score)
            snapshots.append({'game_id': row.game_id, 'espn_game_id': int(row.espn_game_id),
                'checkpoint': label, 'regulation_seconds_remaining': 2880-cutoff,
                'cutoff_elapsed': cutoff, 'selected_event_elapsed': float(state.elapsed),
                'selected_game_play_number': int(state.game_play_number),
                'home_score_at_checkpoint': int(state.home_score),
                'away_score_at_checkpoint': int(state.away_score),
                'home_margin': margin, 'lead_size': abs(margin),
                'leader_won': None if margin == 0 else bool(row.home_win == (margin > 0)),
                'eventual_home_win': bool(row.home_win)})
    audit = pd.DataFrame(audit)
    snapshots = pd.DataFrame(snapshots)
    if snapshots.empty:
        raise ValueError('No games passed timeline validation; inspect the source')
    snapshots['lead_bin'] = pd.cut(snapshots.lead_size, bins=[0,3,6,9,14,np.inf], labels=LEAD_LABELS)
    return snapshots, audit


def leader_rates(snapshots: pd.DataFrame) -> pd.DataFrame:
    """One observation per game per checkpoint, excluding ties (no leader)."""
    if snapshots.duplicated(['game_id', 'checkpoint']).any():
        raise ValueError('Duplicate checkpoint observations would overweight a game')
    leading = snapshots[snapshots.lead_size > 0].copy()
    leading['leader_won'] = leading.leader_won.astype('int64')
    rates = leading.groupby(['checkpoint', 'lead_bin'], observed=True).leader_won.agg(games='count', wins='sum').reset_index()
    rates['leader_win_rate'] = rates.wins / rates.games
    n, p, z = rates.games, rates.leader_win_rate, 1.959963984540054
    center = (p+z*z/(2*n))/(1+z*z/n)
    width = z*np.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    rates['lower_95'], rates['upper_95'] = center-width, center+width
    return rates
