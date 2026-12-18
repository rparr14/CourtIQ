"""Fit an experimental margin/time update anchored to a frozen pregame prior.

The 2021-22 retrospective checkpoint feed is not an as-published replay.
ESPN priors used on the website differ from historical Elo training priors.
This evaluation cannot establish current-season calibration.
"""
from pathlib import Path
import json
import hashlib
import numpy as np
import pandas as pd

ROOT = Path(r'C:\Users\lion3\Documents\CourtIQ')
OUTPUT = Path(__file__).parent / 'live-model.json'
states_path = ROOT/'data/cleaned/2021-22-timeline/checkpoints.parquet'
prior_path = ROOT/'data/features/2021-22-player/elo_predictions.parquet'
games_path = ROOT/'data/cleaned/2021-22/games.parquet'
states = pd.read_parquet(states_path)
priors = pd.read_parquet(prior_path)
games = pd.read_parquet(games_path)
d = states.merge(priors[['game_id','home_probability']],on='game_id',validate='many_to_one').merge(games[['game_id','game_date']],on='game_id',validate='many_to_one')
fraction = d.regulation_seconds_remaining.to_numpy()/2880
x = d.home_margin.to_numpy()/np.sqrt(fraction)
p = np.clip(d.home_probability.to_numpy(),.001,.999)
prior_term = np.log(p/(1-p))*np.sqrt(fraction)
y = d.eventual_home_win.to_numpy(dtype=float)
train = (pd.to_datetime(d.game_date) < '2022-03-01').to_numpy()
test = ~train
sigmoid = lambda z: 1/(1+np.exp(-np.clip(z,-700,700)))
loss = lambda y,p: float(-np.mean(y*np.log(np.clip(p,1e-12,1))+(1-y)*np.log(np.clip(1-p,1e-12,1))))
def fit(offset):
    candidates=np.linspace(.01,.35,341)
    return float(min(candidates,key=lambda b:loss(y[train],sigmoid(offset[train]+b*x[train]))))
beta = fit(prior_term)
neutral_beta = fit(np.zeros(len(d)))
def metrics(pred):
    return {'brier':float(np.mean((pred-y[test])**2)), 'log_loss':loss(y[test],pred),'winner_accuracy':float(np.mean((pred>=.5)==y[test]))}
report = {
 'version':'prior-margin-time-v1','margin_coefficient':beta,'regulation_seconds':2880,
 'formula':'logit(p_live) = logit(p_pregame) * sqrt(seconds_remaining/2880) + beta * home_margin / sqrt(seconds_remaining/2880)',
 'training_cutoff':'2022-03-01','training_games':int(d.loc[train].game_id.nunique()),'training_states':int(train.sum()),
 'validation_games':int(d.loc[test].game_id.nunique()),'validation_states':int(test.sum()),
 'validation_with_prior':metrics(sigmoid(prior_term[test]+beta*x[test])),
 'validation_margin_only':metrics(sigmoid(neutral_beta*x[test])),
 'margin_only_coefficient':neutral_beta,
 'limits':'Experimental. Six regulation checkpoints, 2021–22 season; chronological game-separated split. Retrospective corrected feed, not an as-published replay. Training priors are Elo; website priors are frozen ESPN Matchup Predictor estimates. Current-season calibration, overtime and possession/foul/injury effects are not validated. No 2025–26 final-test data used.',
 'source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [states_path,prior_path,games_path]}
}
OUTPUT.write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
