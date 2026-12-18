"""Cache NBA player logs and timestamped historical injury-report records."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from nba_api.stats.endpoints import playergamelogs
import requests

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    directory = ROOT/'data/raw/player-logs-2021-22'
    directory.mkdir(parents=True, exist_ok=True)
    path = directory/'player_game_logs.parquet'
    manifest_path = directory/'manifest.json'
    if path.exists():
        assert sha(path) == json.loads(manifest_path.read_text())['sha256'], 'Player cache checksum mismatch'
        print('Verified cached player logs')
    else:
        endpoint = playergamelogs.PlayerGameLogs(season_nullable='2021-22',
            season_type_nullable='Regular Season', league_id_nullable='00', timeout=40)
        (directory/'response.json').write_text(endpoint.nba_response.get_response(),encoding='utf-8')
        frame = endpoint.player_game_logs.get_data_frame()
        frame.to_parquet(path,index=False)
        manifest_path.write_text(json.dumps({'season':'2021-22','endpoint':'PlayerGameLogs',
            'rows':len(frame),'sha256':sha(path),'retrieved_at_utc':datetime.now(timezone.utc).isoformat()},indent=2))
    directory = ROOT/'data/raw/injury-reports-2021-22'
    directory.mkdir(parents=True,exist_ok=True)
    path = directory/'injury_report_2022.parquet'
    manifest_path = directory/'manifest.json'
    if path.exists():
        assert sha(path) == json.loads(manifest_path.read_text())['sha256'], 'Injury cache checksum mismatch'
        print('Verified cached injury reports')
        return
    response = requests.get('https://api.github.com/repos/sportsdataverse/sportsdataverse-data/releases/tags/nba_stats_injury_report',timeout=30)
    response.raise_for_status()
    asset = next(a for a in response.json()['assets'] if a['name']==path.name)
    response = requests.get(asset['browser_download_url'],timeout=60)
    response.raise_for_status()
    assert len(response.content)==asset['size'], 'Incomplete injury download'
    digest = hashlib.sha256(response.content).hexdigest()
    if asset.get('digest'):
        assert asset['digest']==f'sha256:{digest}', 'Upstream injury checksum mismatch'
    path.write_bytes(response.content)
    manifest_path.write_text(json.dumps({'url':asset['browser_download_url'], 'asset_id':asset['id'],
        'upstream_updated_at':asset['updated_at'],'sha256':digest,
        'retrieved_at_utc':datetime.now(timezone.utc).isoformat()},indent=2))


if __name__=='__main__':
    main()
