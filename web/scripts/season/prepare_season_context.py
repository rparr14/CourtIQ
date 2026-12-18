from pathlib import Path
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd, numpy as np, json, re, unicodedata, requests
from concurrent.futures import ThreadPoolExecutor

ROOT=Path(r'C:\Users\lion3\Documents\CourtIQ')
RAW=ROOT/'data/raw/espn-2026-27'
OUT=ROOT/'data/features/2026-27-live';OUT.mkdir(parents=True,exist_ok=True)
events=json.loads((RAW/'events.json').read_text())
def localday(e):return datetime.fromisoformat(e['date'].replace('Z','+00:00')).astimezone(ZoneInfo('America/Chicago')).date().isoformat()
def fetch(e):
 p=RAW/('summary-'+e['id']+'.json')
 if not p.exists():
  r=requests.get('https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event='+e['id'],timeout=35);r.raise_for_status();p.write_text(json.dumps(r.json()))
 return e['id'],json.loads(p.read_text())
with ThreadPoolExecutor(max_workers=4) as pool:summaries=dict(pool.map(fetch,events))
def norm(n):
 n=''.join(c for c in unicodedata.normalize('NFKD',n or '') if not unicodedata.combining(c))
 if ',' in n:n=' '.join(n.split(',')[::-1])
 return re.sub(r'[^a-z0-9]','',re.sub(r'\b(jr|sr|ii|iii|iv)\b','',n.lower()))
names=defaultdict(set)
team_ids={str(t['id']) for e in events for t in e['competitions'][0]['competitors']}
def roster(tid):
 p=RAW/('roster-'+tid+'.json')
 if not p.exists():
  r=requests.get('https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/'+tid+'/roster?season=2027',timeout=30);r.raise_for_status();p.write_text(json.dumps(r.json()))
 return json.loads(p.read_text())
with ThreadPoolExecutor(max_workers=4) as pool:
 for data in pool.map(roster,team_ids):
  for a in data.get('athletes',[]):
   if a.get('displayName') and a.get('id'):names[norm(a['displayName'])].add(str(a['id']))
for s in summaries.values():
 for team in s.get('boxscore',{}).get('players',[]):
  for block in team.get('statistics',[])[:1]:
   for a in block.get('athletes',[]):names[norm(a['athlete']['displayName'])].add(a['athlete']['id'])
inj=pd.read_parquet(RAW/'injury_report_2027.parquet')
inj['game_date']=pd.to_datetime(inj.game_date).dt.date.astype(str)
inj['report_datetime']=pd.to_datetime(inj.report_datetime)
alias={'GS':'GSW','SA':'SAS','NO':'NOP','NY':'NYK','WSH':'WAS','UTAH':'UTA'}
g=pd.read_parquet(ROOT/'data/cleaned/2021-22/games.parquet')
nba_ids=dict(zip(g.home_team_abbreviation,g.home_team_id))
team_history=defaultdict(list); player_history=defaultdict(lambda:{'min':0.,'eff':0.,'games':0,'name':'','team':None});ratings=defaultdict(lambda:1500.)
contexts={};audit=[]
def parsed_minutes(v):
 try:
  if ':' in str(v):a,b=str(v).split(':');return float(a)+float(b)/60
  return float(v)
 except:return 0.
def player_info(pid):
 h=player_history[pid]
 return {'id':pid,'name':h['name'],'teamId':h['team'],'eff36':(h['eff']+100*20/36)/(h['min']+100)*36,'priorGames':h['games']}
for day,group in pd.DataFrame([{'day':localday(e),'event':e} for e in events]).sort_values('day').groupby('day'):
 for e in group.event:
  sides={t['homeAway']:t for t in e['competitions'][0]['competitors']}
  h,a=str(sides['home']['id']),str(sides['away']['id'])
  p=1/(1+10**((ratings[a]-ratings[h]-65)/400))
  team_context={};lookup={}
  for side in ['home','away']:
   team=sides[side];tid=str(team['id']);abbr=alias.get(team['team']['abbreviation'],team['team']['abbreviation'])
   recent=team_history[tid][-5:];minutes=defaultdict(float)
   for game in recent:
    for pid,m in game.items():
     if player_history[pid]['team']==tid:minutes[pid]+=m/max(1,len(recent))
   roster=[]
   for pid,m in sorted(minutes.items(),key=lambda x:-x[1]):
    info=player_info(pid);info['minutes']=m;lookup[pid]=info;roster.append(info)
   rows=inj[(inj.game_date==day)&(inj.team_id==nba_ids.get(abbr))]
   cutoff=pd.Timestamp(datetime.fromisoformat(e['date'].replace('Z','+00:00')).astimezone(ZoneInfo('America/New_York')).replace(tzinfo=None))
   rows=rows[rows.report_datetime<=cutoff]
   latest=rows.report_datetime.max() if len(rows) else None
   selected=rows[rows.report_datetime==latest] if latest is not None else rows
   submitted=bool(len(selected)) and not selected.reason.fillna('').str.contains('NOT YET SUBMITTED',case=False).any()
   injuries=[];unmatched=0
   if submitted:
    for row in selected.itertuples():
     if not row.report_player_name:continue
     ids=names.get(norm(row.report_player_name),set());pid=next(iter(ids)) if len(ids)==1 else None
     if not pid:unmatched+=1
     if pid and pid not in lookup:lookup[pid]=player_info(pid)
     injuries.append({'id':pid,'name':row.report_player_name,'status':row.current_status,'reason':row.reason})
   team_context[side]={'id':tid,'abbr':team['team']['abbreviation'],'roster':roster,'injuries':injuries,'submitted':submitted,'identityIncomplete':unmatched>0,'reportAt':str(latest) if latest is not None else None}
   audit.append({'game_id':e['id'],'day':day,'team':abbr,'submitted':submitted,'unmatched':unmatched})
  # Identity lookup can include players who first appear today; their strength
  # remains a cold-start prior rather than their current-game box-score stats.
  for team in summaries[e['id']].get('boxscore',{}).get('players',[]):
   for block in team.get('statistics',[])[:1]:
    for row in block.get('athletes',[]):
     pid=row['athlete']['id']
     if pid not in lookup:lookup[pid]=player_info(pid)
     lookup[pid]['name']=row['athlete']['displayName'];lookup[pid]['teamId']=str(team['team']['id'])
  contexts[e['id']]={'id':e['id'],'day':day,'priorHome':100*p,'teams':team_context,'players':lookup}
 # Publish all predictions for a calendar day before incorporating any outcomes.
 for e in group.event:
  if not e['status']['type'].get('completed') or day>='2026-11-09':continue
  c=contexts[e['id']]; sides={t['homeAway']:t for t in e['competitions'][0]['competitors']};h=c['teams']['home']['id'];a=c['teams']['away']['id']
  win=float(int(sides['home']['score'])>int(sides['away']['score']));shift=20*(win-c['priorHome']/100);ratings[h]+=shift;ratings[a]-=shift
  for team in summaries[e['id']].get('boxscore',{}).get('players',[]):
   game_minutes={};tid=str(team['team']['id'])
   for block in team.get('statistics',[])[:1]:
    labels=block.get('labels',block.get('names',[]))
    for row in block.get('athletes',[]):
     if row.get('didNotPlay') or not row.get('stats'):continue
     stats=dict(zip(labels,row['stats']));m=parsed_minutes(stats.get('MIN',0));pid=row['athlete']['id'];h=player_history[pid]
     def num(k):
      try:return float(stats.get(k,0))
      except:return 0.
     def misses(k):
      try:made,attempts=map(float,stats.get(k,'0-0').split('-'));return attempts-made
      except:return 0.
     eff=sum(num(k) for k in ['PTS','REB','AST','STL','BLK'])-num('TO')-misses('FG')-misses('FT')
     h['min']+=m;h['eff']+=eff;h['games']+=1;h['name']=row['athlete']['displayName'];h['team']=tid;game_minutes[pid]=m
   team_history[tid].append(game_minutes)
(OUT/'contexts.json').write_text(json.dumps(contexts),encoding='utf-8')
pd.DataFrame(audit).to_parquet(OUT/'injury_audit.parquet',index=False)
print('Contexts',len(contexts),'injury team coverage',sum(a['submitted'] for a in audit),'/',len(audit),'unmatched',sum(a['unmatched'] for a in audit))
print('Days',sorted({c['day'] for c in contexts.values()}))
