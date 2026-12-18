"""Cache one SportsDataverse/ESPN season asset for lead-and-time exploration."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/raw/espn-pbp-2021-22'
OUT.mkdir(parents=True, exist_ok=True)
path = OUT / 'play_by_play_2022.parquet'
manifest_path = OUT / 'manifest.json'
if path.exists():
    manifest = json.loads(manifest_path.read_text())
    if hashlib.sha256(path.read_bytes()).hexdigest() != manifest['sha256']:
        raise ValueError('Cached play-by-play checksum mismatch')
    print('Using cached play-by-play:', path)
else:
    url = 'https://api.github.com/repos/sportsdataverse/sportsdataverse-data/releases/tags/espn_nba_pbp'
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    asset = next(a for a in response.json()['assets'] if a['name'] == path.name)
    partial = path.with_suffix('.parquet.partial')
    with requests.get(asset['browser_download_url'], stream=True, timeout=(15, 60)) as download:
        download.raise_for_status()
        with partial.open('wb') as stream:
            for chunk in download.iter_content(1024*1024):
                stream.write(chunk)
    if partial.stat().st_size != asset['size']:
        raise ValueError('Downloaded byte count differs from GitHub asset metadata')
    checksum = hashlib.sha256(partial.read_bytes()).hexdigest()
    if asset.get('digest') and asset['digest'] != f'sha256:{checksum}':
        raise ValueError('Downloaded content differs from GitHub asset digest')
    partial.replace(path)
    manifest = {'source': 'SportsDataverse/ESPN retrospective play-by-play',
                'url': asset['browser_download_url'], 'asset_id': asset['id'],
                'upstream_updated_at': asset['updated_at'],
                'retrieved_at_utc': datetime.now(timezone.utc).isoformat(),
                'bytes': asset['size'], 'sha256': checksum,
                'limitations': 'Provider-cleaned retrospective feed, not an archive of exactly what was published at each moment. Scores may include later corrections. ESPN IDs differ from NBA Stats IDs.'}
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print('Downloaded:', path, 'bytes:', asset['size'])
