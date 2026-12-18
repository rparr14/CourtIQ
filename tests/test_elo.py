import pandas as pd
import pytest

from courtiq.elo import elo_predictions,evaluate


def sample():
    return pd.DataFrame([
        {'game_id':'a','game_date':'2021-10-01','home_team_id':1,'away_team_id':2,'home_score':100,'away_score':90,'home_win':True},
        {'game_id':'b','game_date':'2021-10-03','home_team_id':1,'away_team_id':2,'home_score':90,'away_score':100,'home_win':False},
        {'game_id':'c','game_date':'2021-10-05','home_team_id':2,'away_team_id':1,'home_score':100,'away_score':90,'home_win':True},
    ])


def test_expected_start_and_conservation():
    p=elo_predictions(sample())
    assert p.iloc[0].home_probability==pytest.approx(1/(1+10**(-65/400)))
    assert p.iloc[1].home_elo>1500 and p.iloc[1].away_elo<1500
    assert p.iloc[1].home_elo+p.iloc[1].away_elo==pytest.approx(3000)


def test_current_outcome_never_changes_its_prediction():
    g=sample()
    before=elo_predictions(g)
    g.loc[1,['home_score','away_score']]=[120,80]
    after=elo_predictions(g)
    pd.testing.assert_frame_equal(before.iloc[:2],after.iloc[:2])
    assert before.iloc[2].home_probability!=after.iloc[2].home_probability


def test_metrics_and_input_order():
    g=sample()
    p=elo_predictions(g)
    pd.testing.assert_frame_equal(p,elo_predictions(g.sample(frac=1,random_state=4)))
    m=evaluate(p,g)
    assert m['games']==3 and 0<=m['brier']<=1 and m['log_loss']>0
