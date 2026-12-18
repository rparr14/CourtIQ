"""Export a real, reproducible research snapshot for the website."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

import duckdb
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from courtiq.elo import elo_predictions,evaluate


def main():
    out=ROOT/'web/public/data'
    out.mkdir(parents=True,exist_ok=True)
    with duckdb.connect(str(ROOT/'data/courtiq.duckdb'),read_only=True) as con:
        games=con.execute('SELECT * FROM games ORDER BY game_date,game_id').df()
        factors=con.execute('SELECT * FROM pregame_player_factors').df()
        players=con.execute('SELECT * FROM pregame_player_rotations').df()
    predictions=elo_predictions(games)
    metrics=evaluate(predictions,games)
    raw=pd.read_parquet(ROOT/'data/raw/2021-22/team_game_logs.parquet')
    names=dict(zip(raw.TEAM_ID,raw.TEAM_NAME))
    dataset=factors.merge(predictions,on='game_id',validate='one_to_one')
    records=[]
    for row in dataset.to_dict('records'):
        item={k:row[k] for k in ['game_id','home_probability','home_elo','away_elo','home_win','home_score','away_score']}
        item['date']=pd.Timestamp(row['game_date']).strftime('%Y-%m-%d')
        for side in ['home','away']:
            item[side]={'id':int(row[f'{side}_team_id']),'abbr':row[f'{side}_team_abbreviation'],
                'name':names[row[f'{side}_team_id']],
                'win_pct':row[f'{side}_prior_win_pct'],
                'margin':row[f'{side}_last10_avg_margin'],
                'form':row[f'{side}_last5_win_pct'], 'rest':row[f'{side}_rest_days'],
                'production':row[f'{side}_player_available_eff36'],
                'out_minutes':row[f'{side}_player_out_rotation_minutes'],
                'report_missing':bool(row[f'{side}_player_report_missing']),
                'identity_incomplete':bool(row[f'{side}_player_availability_identity_incomplete']),
                'report_time':str(row[f'{side}_player_selected_report_time_utc']) if pd.notna(row[f'{side}_player_selected_report_time_utc']) else None}
        records.append(item)
    # Pandas serializes NaN to JSON null, preserving missingness.
    (out/'games.json').write_text(pd.DataFrame(records).to_json(orient='records',double_precision=10),encoding='utf-8')
    grouped={}
    for game_id,group in players.groupby('game_id'):
        fields=group[['player_id','team_id','player_name','status','baseline_minutes','minutes_if_uncertain_play','recent_eff36','prior_appearances']]
        grouped[game_id]=json.loads(fields.to_json(orient='records',double_precision=3))
    (out/'players.json').write_text(json.dumps(grouped,separators=(',',':')),encoding='utf-8')
    metrics.update({'player_estimates':len(players),'availability_games':int((dataset.home_player_report_missing.eq(0)&dataset.away_player_report_missing.eq(0)).sum()),
        'usable_player_comparisons':int(dataset.player_available_eff36_advantage.notna().sum()),
        'season':'2021–22','exported_at':datetime.now(timezone.utc).isoformat(),
        'source_games_sha256':hashlib.sha256((ROOT/'data/cleaned/2021-22/games.parquet').read_bytes()).hexdigest()})
    (out/'metrics.json').write_text(json.dumps(metrics,indent=2),encoding='utf-8')
    predictions.to_parquet(ROOT/'data/features/2021-22-player/elo_predictions.parquet',index=False)
    print(json.dumps(metrics,indent=2))


if __name__=='__main__':
    main()
