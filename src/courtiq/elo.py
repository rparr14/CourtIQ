"""Fixed-parameter Elo baseline. Every estimate precedes that day's games."""
import numpy as np
import pandas as pd

CONFIG = {'initial_rating':1500.,'home_advantage':65.,'k_factor':20.}


def elo_predictions(games, *, initial_rating=1500., home_advantage=65., k_factor=20.):
    games=games.copy()
    games['game_date']=pd.to_datetime(games.game_date).dt.normalize()
    if games.game_id.duplicated().any():
        raise ValueError('Duplicate game identifiers')
    ratings, output={},[]
    for _,day in games.sort_values(['game_date','game_id']).groupby('game_date',sort=True):
        updates={}
        for game in day.itertuples(index=False):
            if game.home_score==game.away_score or game.home_team_id==game.away_team_id:
                raise ValueError('Invalid completed game')
            h=ratings.get(game.home_team_id,initial_rating)
            a=ratings.get(game.away_team_id,initial_rating)
            p=1/(1+10**((a-h-home_advantage)/400))
            output.append({'game_id':game.game_id,'home_probability':p,
                           'home_elo':h,'away_elo':a})
            shift=k_factor*(float(game.home_score>game.away_score)-p)
            updates[game.home_team_id]=updates.get(game.home_team_id,0)+shift
            updates[game.away_team_id]=updates.get(game.away_team_id,0)-shift
        for team,change in updates.items():
            ratings[team]=ratings.get(team,initial_rating)+change
    return pd.DataFrame(output)


def evaluate(predictions, games):
    joined=predictions.merge(games[['game_id','home_win']],on='game_id',validate='one_to_one')
    p=joined.home_probability.to_numpy()
    y=joined.home_win.astype(float).to_numpy()
    calibration=[]
    for lower in np.arange(0,1,.1):
        selected=(p>=lower)&(p<lower+.1)
        if selected.any():
            calibration.append({'predicted':float(p[selected].mean()),'observed':float(y[selected].mean()),'games':int(selected.sum())})
    return {'games':len(joined),'accuracy':float(((p>=.5)==y).mean()),
        'brier':float(((p-y)**2).mean()),
        'log_loss':float(-(y*np.log(p)+(1-y)*np.log1p(-p)).mean()),
        'calibration':calibration,'config':CONFIG,
        'evaluation':'2021–22 chronological replay; fixed parameters, cold start, not a held-out final test'}
