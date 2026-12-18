from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta, datetime, timezone
import json, time, hashlib, requests

ROOT=Path(r'C:\Users\lion3\Documents\CourtIQ\data\raw\espn-2026-27')
ROOT.mkdir(parents=True,exist_ok=True)
BASE='https://site.api.espn.com/apis/site/v2/sports/basketball/nba/'
def fetch(key,url):
    path=ROOT/(key+'.json')
    if path.exists(): return json.loads(path.read_text(encoding='utf-8'))
    for attempt in range(3):
        try:
            r=requests.get(url,timeout=35);r.raise_for_status();data=r.json()
            path.write_text(json.dumps(data),encoding='utf-8')
            return data
        except Exception:
            if attempt==2: raise
            time.sleep(1+attempt)
dates=[date(2026,10,20)+timedelta(days=i) for i in range((date(2026,11,9)-date(2026,10,20)).days+1)]
events={}
with ThreadPoolExecutor(max_workers=4) as pool:
    jobs={pool.submit(fetch,'scoreboard-'+d.isoformat(),BASE+'scoreboard?dates='+d.strftime('%Y%m%d')+'&limit=100'):d for d in dates}
    for task in as_completed(jobs):
        board=task.result()
        for event in board.get('events',[]): events[event['id']]=event
print('Schedule',len(events),'games',flush=True)
(ROOT/'events.json').write_text(json.dumps(list(events.values())),encoding='utf-8')
eligible=[e for e in events.values() if e.get('season',{}).get('type')==2]
fail=[]
with ThreadPoolExecutor(max_workers=4) as pool:
    jobs={pool.submit(fetch,'summary-'+e['id'],BASE+'summary?event='+e['id']):e for e in eligible}
    for i,task in enumerate(as_completed(jobs),1):
        try: task.result()
        except Exception as exc: fail.append({'game':jobs[task]['id'],'error':str(exc)})
        if i%20==0:print('Summaries',i,'/',len(eligible),flush=True)
injury=ROOT/'injury_report_2027.parquet'
if not injury.exists():
    r=requests.get('https://github.com/sportsdataverse/sportsdataverse-data/releases/download/nba_stats_injury_report/injury_report_2027.parquet',timeout=60);r.raise_for_status();injury.write_bytes(r.content)
manifest={'season':'2026-27','fetched_at':datetime.now(timezone.utc).isoformat(),'events':len(events),'eligible':len(eligible),'failures':fail,'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in ROOT.glob('*') if p.name!='manifest.json'}}
(ROOT/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in manifest.items() if k!='files'}),flush=True)

