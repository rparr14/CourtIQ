"""Pre-game player form and availability factors, with explicit uncertainty."""
import numpy as np
import pandas as pd

STATS = ['PTS','REB','AST','STL','BLK','TOV','FGM','FGA','FTM','FTA']
UNCERTAIN = {'Questionable','Doubtful','Probable'}


def validate_logs(logs, games):
    required = {'GAME_ID','GAME_DATE','TEAM_ID','PLAYER_ID','PLAYER_NAME','MIN',*STATS}
    if required-set(logs):
        raise ValueError(f'Missing player fields: {sorted(required-set(logs))}')
    if logs[list(required)].isna().any().any() or logs.duplicated(['GAME_ID','PLAYER_ID']).any():
        raise ValueError('Null or duplicate player game records')
    if not set(logs.GAME_ID).issubset(set(games.game_id)):
        raise ValueError('Player source contains games outside this dataset')
    if (logs[['MIN',*STATS]] < 0).any().any() or (logs.MIN > 73).any():
        raise ValueError('Invalid player minutes or statistics')
    expected = []
    for side in ['home','away']:
        expected.append(games[['game_id','game_date',f'{side}_team_id',f'{side}_score']].rename(columns={
            f'{side}_team_id':'TEAM_ID',f'{side}_score':'expected_score','game_id':'GAME_ID'}))
    expected = pd.concat(expected)
    actual = logs.groupby(['GAME_ID','TEAM_ID']).agg(points=('PTS','sum'),date=('GAME_DATE','first')).reset_index()
    paired = expected.merge(actual,on=['GAME_ID','TEAM_ID'],how='outer',validate='one_to_one',indicator=True)
    if not paired._merge.eq('both').all() or not paired.points.eq(paired.expected_score).all():
        raise ValueError('Player scoring totals do not reproduce the team results')
    dates = pd.to_datetime(logs.GAME_DATE).dt.normalize()
    lookup = games.set_index('game_id').game_date
    if not dates.eq(pd.to_datetime(logs.GAME_ID.map(lookup)).dt.normalize()).all():
        raise ValueError('Player game dates disagree with the game table')


def allocate_minutes(weights):
    """Conditional regulation rotation: 240 minutes total, maximum 48 per player.

    Insufficient positive-weight depth returns missing values rather than
    inventing new players or assigning more than 48 minutes to someone.
    """
    w = np.asarray(weights,dtype=float)
    if not np.isfinite(w).all() or (w < 0).any():
        raise ValueError('Rotation weights must be finite and nonnegative')
    out = np.zeros(len(w))
    active = w > 0
    if active.sum() < 5:
        return np.full(len(w),np.nan)
    remaining = 240.0
    while active.any():
        proposals = remaining*w[active]/w[active].sum()
        indices = np.flatnonzero(active)
        capped = proposals > 48
        if not capped.any():
            out[indices] = proposals
            break
        out[indices[capped]] = 48
        remaining -= 48*capped.sum()
        active[indices[capped]] = False
    return out


def player_form(history):
    """Count totals per minute; shrink recent-10 rates toward prior season form.

    The 100-minute shrinkage constant is a declared heuristic, not tuned here.
    Box efficiency is a transparent production proxy, not causal player impact.
    """
    if not history:
        return None
    minutes = np.array([row['MIN'] for row in history],dtype=float)
    counts = np.array([[row[stat] for stat in STATS] for row in history],dtype=float)
    if minutes.sum() <= 0:
        return None
    season = counts.sum(axis=0)/minutes.sum()
    smooth = (counts[-10:].sum(axis=0)+100*season)/(minutes[-10:].sum()+100)
    def eff(values):
        pts,reb,ast,stl,blk,tov,fgm,fga,ftm,fta = values
        return (pts+reb+ast+stl+blk-(fga-fgm)-(fta-ftm)-tov)*36
    return {'prior_appearances':len(history), 'prior_minutes':float(minutes.sum()),
        'last5_minutes_per_appearance':float(minutes[-5:].mean()),
        'last5_eff36':float(eff(counts[-5:].sum(axis=0)/minutes[-5:].sum())) if len(history)>=5 else np.nan,
        'season_eff36':float(eff(season)), 'recent_eff36':float(eff(smooth)),
        'recent_form_change_eff36':float(eff(smooth)-eff(season)),
        **{f'recent_{stat.lower()}36':float(smooth[i]*36) for i,stat in enumerate(STATS)}}


def build_player_factors(games, logs, reports, *, progress=None):
    """Build one row per game/team and estimated player rotations at 00:00 ET.

    Candidates come from earlier team appearances (previous 10 team games) and
    known report identities, not current-game boxscores. Team membership is an
    observed-history proxy, not an authoritative transaction/roster archive.
    """
    validate_logs(logs,games)
    g = games.copy()
    g['game_date'] = pd.to_datetime(g.game_date).dt.normalize()
    logs = logs[['GAME_ID','GAME_DATE','TEAM_ID','PLAYER_ID','PLAYER_NAME','MIN',*STATS]].copy()
    logs['GAME_DATE'] = pd.to_datetime(logs.GAME_DATE).dt.normalize()
    r = reports.copy()
    r['game_date'] = pd.to_datetime(r.game_date).dt.normalize()
    r['report_time_utc'] = pd.to_datetime(r.report_datetime).dt.tz_localize(
        'America/New_York',ambiguous='NaT',nonexistent='NaT').dt.tz_convert('UTC')
    dates = g.set_index('game_id').game_date
    r = r[r.game_id.isin(dates.index) & r.game_date.eq(r.game_id.map(dates))].copy()
    report_groups = {key:part for key,part in r.groupby(['game_id','team_id'])}
    game_logs = {key:part for key,part in logs.groupby('GAME_ID')}
    histories, last_team, team_history, form_cache = {}, {}, {}, {}
    team_rows, player_rows, audits = [], [], []
    for day_number,(day, day_games) in enumerate(g.sort_values(['game_date','game_id']).groupby('game_date',sort=True)):
        cutoff = day.tz_localize('America/New_York').tz_convert('UTC')
        for game in day_games.itertuples(index=False):
            for side in ['home','away']:
                team_id = getattr(game,f'{side}_team_id')
                report = report_groups.get((game.game_id,team_id),pd.DataFrame())
                eligible = report.loc[report.report_time_utc <= cutoff] if not report.empty else report
                selected_time = eligible.report_time_utc.max() if not eligible.empty else pd.NaT
                selected = eligible[eligible.report_time_utc == selected_time] if not eligible.empty else eligible
                submitted = bool(not selected.empty and not selected.reason.fillna('').str.contains('NOT YET SUBMITTED',case=False).any())
                status_by_id = {}
                if submitted:
                    known = selected[selected.person_id.notna() & selected.current_status.notna()]
                    if known.person_id.duplicated().any():
                        raise ValueError('Conflicting player statuses within selected team report')
                    status_by_id = dict(zip(known.person_id.astype(int),known.current_status))
                prior_team_games = team_history.get(team_id,[])
                recent10 = prior_team_games[-10:]
                recent5 = prior_team_games[-5:]
                candidate_ids = {int(record['PLAYER_ID']) for part in recent10 for record in part
                                 if last_team.get(int(record['PLAYER_ID']))==team_id}
                candidate_ids |= {pid for pid in status_by_id if pid in histories}
                estimates = []
                for pid in sorted(candidate_ids):
                    prior = histories.get(pid,[])
                    cache_key = (pid,len(prior))
                    if cache_key not in form_cache:
                        form_cache[cache_key] = player_form(prior)
                    form = form_cache[cache_key]
                    if form is None:
                        continue
                    prior = histories[pid]
                    recent_minutes = sum(float(record['MIN']) for part in recent5 for record in part if int(record['PLAYER_ID'])==pid)
                    base_weight = recent_minutes/len(recent5) if recent5 else 0
                    last_date = prior[-1]['GAME_DATE']
                    if last_date >= day:
                        raise ValueError('Player history reaches prediction day')
                    estimates.append({'game_id':game.game_id,'team_id':team_id,'player_id':pid,
                        'player_name':prior[-1]['PLAYER_NAME'],'cutoff_utc':cutoff,
                        'latest_prior_game_date':last_date,'selected_report_time_utc':selected_time,
                        'status':status_by_id.get(pid,'Not listed' if submitted else 'Unknown report'),
                        'raw_rotation_weight':base_weight, **form})
                frame = pd.DataFrame(estimates)
                values = {'game_id':game.game_id,'team_id':team_id,'side':side,'cutoff_utc':cutoff,
                    'report_missing':int(not submitted),'selected_report_time_utc':selected_time,
                    'inferred_rotation_players':len(frame),'prior_team_games':len(prior_team_games),
                    'unmatched_report_players':int(selected.loc[selected.current_status.notna(),'person_id'].isna().sum()) if not selected.empty else 0,
                    'reported_players_without_history':sum(pid not in histories for pid in status_by_id)}
                values['availability_identity_incomplete'] = int(values['unmatched_report_players']>0)
                numeric = ['baseline_eff36','available_eff36','uncertain_out_eff36','available_ts_proxy',
                    'available_pts36','available_ast36','available_reb36','available_tov36',
                    'form_change_eff36','out_rotation_minutes','uncertain_rotation_minutes',
                    'availability_loss_eff36','uncertainty_range_eff36','history_5game_minutes_share']
                values.update({name:np.nan for name in numeric})
                if not frame.empty:
                    base = allocate_minutes(frame.raw_rotation_weight)
                    # Probable/questionable/doubtful get scenarios, not invented participation odds.
                    usable_report = submitted and not values['availability_identity_incomplete']
                    conditional = allocate_minutes(frame.raw_rotation_weight.where(frame.status!='Out',0)) if usable_report else np.full(len(frame),np.nan)
                    uncertain_out = allocate_minutes(frame.raw_rotation_weight.where(~frame.status.isin(UNCERTAIN|{'Out'}),0)) if usable_report else np.full(len(frame),np.nan)
                    frame['baseline_minutes'] = base
                    frame['minutes_if_uncertain_play'] = conditional
                    frame['minutes_if_all_uncertain_out'] = uncertain_out
                    def weighted(minutes,column):
                        return float(np.dot(minutes/240,frame[column])) if np.isfinite(minutes).all() else np.nan
                    values['baseline_eff36'] = weighted(base,'recent_eff36')
                    values['available_eff36'] = weighted(conditional,'recent_eff36')
                    values['uncertain_out_eff36'] = weighted(uncertain_out,'recent_eff36')
                    values['form_change_eff36'] = weighted(base,'recent_form_change_eff36')
                    values['history_5game_minutes_share'] = float(np.dot(base/240,frame.prior_appearances>=5)) if np.isfinite(base).all() else np.nan
                    for stat in ['pts','ast','reb','tov']:
                        values[f'available_{stat}36'] = weighted(conditional,f'recent_{stat}36')
                    pts = weighted(conditional,'recent_pts36')
                    attempts = weighted(conditional,'recent_fga36') + .44*weighted(conditional,'recent_fta36')
                    values['available_ts_proxy'] = pts/(2*attempts) if attempts>0 else np.nan
                    if usable_report and np.isfinite(base).all():
                        values['out_rotation_minutes'] = float(base[frame.status.eq('Out')].sum())
                        values['uncertain_rotation_minutes'] = float(base[frame.status.isin(UNCERTAIN)].sum())
                    values['availability_loss_eff36'] = values['baseline_eff36']-values['available_eff36']
                    values['uncertainty_range_eff36'] = values['available_eff36']-values['uncertain_out_eff36']
                    player_rows.extend(frame.to_dict('records'))
                audits.append({'game_id':game.game_id,'team_id':team_id,'cutoff_utc':cutoff,
                    'selected_report_time_utc':selected_time,'submitted':submitted,
                    'selected_rows':len(selected),'unmatched_report_players':values['unmatched_report_players'],
                    'reported_players_without_history':values['reported_players_without_history']})
                team_rows.append(values)
        # Append outcomes only after all predictions for the day are constructed.
        for game in day_games.itertuples(index=False):
            records = game_logs[game.game_id].to_dict('records')
            for record in records:
                pid = int(record['PLAYER_ID'])
                if record['MIN'] > 0:
                    histories.setdefault(pid,[]).append(record)
                    last_team[pid] = int(record['TEAM_ID'])
            for team_id in [game.home_team_id,game.away_team_id]:
                team_history.setdefault(team_id,[]).append([record for record in records if record['TEAM_ID']==team_id])
        if progress is not None and (day_number%20==0):
            progress(len(team_rows)//2)
    return pd.DataFrame(team_rows), pd.DataFrame(player_rows), pd.DataFrame(audits)


def join_game_factors(base, teams):
    """Join home/away player factors onto the existing pre-game feature table."""
    result = base.copy()
    result['prediction_cutoff_utc'] = pd.to_datetime(result.game_date).dt.tz_localize('America/New_York').dt.tz_convert('UTC')
    exclude = {'game_id','team_id','side','cutoff_utc'}
    columns = [c for c in teams if c not in exclude]
    for side in ['home','away']:
        subset = teams[teams.side==side][['game_id',*columns]].rename(columns={c:f'{side}_player_{c}' for c in columns})
        result = result.merge(subset,on='game_id',how='left',validate='one_to_one')
    for measure in ['baseline_eff36','available_eff36','available_ts_proxy','available_pts36',
                    'available_ast36','available_reb36','available_tov36','form_change_eff36',
                    'out_rotation_minutes','uncertain_rotation_minutes','availability_loss_eff36']:
        result[f'player_{measure}_advantage'] = result[f'home_player_{measure}']-result[f'away_player_{measure}']
    return result
