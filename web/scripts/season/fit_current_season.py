from pathlib import Path
import json, hashlib
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

ROOT=Path(r'C:\Users\lion3\Documents\CourtIQ\data\features\2026-27-live')
raw=json.loads((ROOT/'states.json').read_text())
rows=raw['rows'];days=sorted({r['day'] for r in rows})
train_end=days[int(len(days)*.6)];cal_end=days[int(len(days)*.8)]
X=np.array([r['features'] for r in rows],float); y=np.array([r['y'] for r in rows],float)
d=np.array([r['day'] for r in rows]);train=d<train_end;cal=(d>=train_end)&(d<cal_end);test=d>=cal_end
mean=X[train].mean(0);scale=X[train].std(0);scale[scale<1e-8]=1
Z=(X-mean)/scale
# Fixed regularization; no tuning or feature selection on the final slice.
def objective(v):
 z=Z[train]@v[1:]+v[0];loss=np.mean(np.logaddexp(0,z)-y[train]*z)+.015*np.sum(v[1:]**2)
 delta=(expit(z)-y[train])/train.sum()
 grad=np.r_[delta.sum(),Z[train].T@delta+.03*v[1:]]
 return loss,grad
fit=minimize(objective,np.zeros(X.shape[1]+1),jac=True,method='L-BFGS-B',bounds=[(None,None),(0,None),(0,None)]+[(None,None)]*(X.shape[1]-2))
assert fit.success,fit.message
v=fit.x;logits=Z@v[1:]+v[0]
def calibration_objective(ab):
 z=ab[0]*logits[cal]+ab[1]
 # Weak shrinkage toward identity for a small calibration set.
 loss=np.mean(np.logaddexp(0,z)-y[cal]*z)+.01*((ab[0]-1)**2+ab[1]**2)
 delta=expit(z)-y[cal]
 return loss,np.array([np.mean(delta*logits[cal])+.02*(ab[0]-1),np.mean(delta)+.02*ab[1]])
cf=minimize(calibration_objective,[1.,0.],jac=True,method='L-BFGS-B',bounds=[(.05,5),(-3,3)])
assert cf.success,cf.message
def metrics(p,mask):
 target=y[mask];p=np.clip(p,1e-9,1-1e-9)
 return {'brier':float(np.mean((p-target)**2)),'log_loss':float(np.mean(-target*np.log(p)-(1-target)*np.log(1-p))),'winner_accuracy':float(np.mean((p>=.5)==target)),'mean_predicted_home_win':float(p.mean()),'observed_home_win':float(target.mean())}
prob=expit(cf.x[0]*logits+cf.x[1]);base=expit(X[:,0]+.093*X[:,1])
groups={name:{'games':len({rows[i]['gameId'] for i in np.flatnonzero(mask)}),'states':int(mask.sum()),'first_date':min(d[mask]),'last_date':max(d[mask])} for name,mask in [('train',train),('calibration',cal),('test',test)]}
reliability=[]
for lo,hi in [(0,.2),(.2,.4),(.4,.6),(.6,.8),(.8,1.00001)]:
 m=test&(prob>=lo)&(prob<hi)
 if m.any():reliability.append({'range':[lo,min(hi,1)],'states':int(m.sum()),'games':len({rows[i]['gameId'] for i in np.flatnonzero(m)}),'predicted':float(prob[m].mean()),'observed':float(y[m].mean())})
# Paired resampling by game, not by correlated snapshots.
ids=sorted({rows[i]['gameId'] for i in np.flatnonzero(test)});rng=np.random.default_rng(17)
game_deltas=np.array([np.mean((prob[[i for i,r in enumerate(rows) if r['gameId']==gid]]-y[[i for i,r in enumerate(rows) if r['gameId']==gid]])**2-(base[[i for i,r in enumerate(rows) if r['gameId']==gid]]-y[[i for i,r in enumerate(rows) if r['gameId']==gid]])**2) for gid in ids])
boot=np.array([rng.choice(game_deltas,len(ids),replace=True).mean() for _ in range(1000)])
report={'version':'2026-27-multifactor-v1','season':'2026–27','featureNames':raw['featureNames'],'means':mean.tolist(),'scales':scale.tolist(),'coefficients':v[1:].tolist(),'intercept':float(v[0]),'calibration':{'slope':float(cf.x[0]),'intercept':float(cf.x[1]),'method':'Regularized Platt scaling on separate chronological games'},'splits':groups,'test':metrics(prob[test],test),'test_uncalibrated':metrics(expit(logits[test]),test),'test_old_model':metrics(base[test],test),'brier_difference_bootstrap_95pct':np.quantile(boot,[.025,.975]).tolist(),'reliability':reliability,'coverage':{name:float(np.mean(X[test,index]==0)) for name,index in [('possession_known',10),('lineup_known',11),('injury_known',12)]},'training_data_sha256':hashlib.sha256((ROOT/'states.json').read_bytes()).hexdigest(),'limitations':['Provisional current-season calibration, not a guarantee of calibrated future predictions.','Early season sample; correlated states within each game. Final evaluation is separated by game and date.','Retrospective provider feed may include corrections; not an as-published replay.','Player strength uses earlier-date box-score production, not causal player impact.','Substitution reconstruction and possession inference can be missing. No possession is invented when ambiguous.','Historical injuries use reports published by scheduled tipoff. Live injury lists can differ in coverage and timing.','Regulation only; overtime uses the previous explicitly experimental fallback.','No 2025–26 final-test data used.']}
base_logits=X[:,0]+.093*X[:,1]
def base_calibration(ab):
 z=ab[0]*base_logits[cal]+ab[1];delta=expit(z)-y[cal]
 return np.mean(np.logaddexp(0,z)-y[cal]*z)+.01*((ab[0]-1)**2+ab[1]**2),np.array([np.mean(delta*base_logits[cal])+.02*(ab[0]-1),np.mean(delta)+.02*ab[1]])
bc=minimize(base_calibration,[1.,0.],jac=True,method='L-BFGS-B',bounds=[(.05,5),(-3,3)])
report['baselineCalibration']={'slope':float(bc.x[0]),'intercept':float(bc.x[1]),'test':metrics(expit(bc.x[0]*base_logits[test]+bc.x[1]),test),'status':'Provisional current-season recalibration; not established calibration accuracy'}
print('Baseline current-season calibration',report['baselineCalibration'])
(ROOT/'model.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps({k:report[k] for k in ['splits','test','test_uncalibrated','test_old_model','calibration','coverage','brier_difference_bootstrap_95pct']},indent=2))
print('Coefficients',dict(zip(raw['featureNames'],v[1:])))
