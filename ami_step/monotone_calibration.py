import argparse, csv, hashlib, io, json, shutil, subprocess, sys, zipfile, os

from datetime import datetime

from pathlib import Path

from urllib.parse import unquote

import numpy as np

from scipy.special import expit, logit

from scipy.optimize import brentq

from sklearn.model_selection import GroupKFold

from sklearn.metrics import roc_auc_score, average_precision_score

import pandas as pd

FIELDS=['result_id','analysis_name','cohort','sample_size','result_summary','source_file','source_code','database_version','execution_date','evidence_status','qc_status','version','notes']

def need(ok,msg):
 if not ok:raise ValueError(msg)

def transform(X,pars):
 X=np.asarray(X,float);k=X.shape[1];med,mean,std=[np.asarray(pars[n],float) for n in ('median','mean','std')];alpha=np.asarray(pars['alpha'],float);beta=np.asarray(pars['beta'],float)
 need(all(a.shape==(k,) and np.isfinite(a).all() for a in (med,mean,std)) and (std>0).all(),'invalid preprocessing');need(alpha.shape==(7,2) and beta.shape==(k,2) and np.isfinite(alpha).all() and np.isfinite(beta).all(),'invalid coefficients')
 return (np.where(np.isfinite(X),X,med)-mean)/std,alpha,beta

def predict(X,pars):
 X,alpha,beta=transform(X,pars);surv=np.ones(len(X));risk=np.zeros(len(X));out=[];alive=np.zeros(len(X))
 for j in range(7):
  eta=X@beta+alpha[j];den=np.logaddexp(0,np.logaddexp(eta[:,0],eta[:,1]));risk+=surv*np.exp(eta[:,0]-den);alive+=surv*np.exp(eta[:,1]-den);surv*=np.exp(-den);out.append(risk.copy());need(np.max(np.abs(risk+alive+surv-1))<1e-10,'CIF mass')
 return np.column_stack(out)

def prep(X):
 X=np.asarray(X,float);X=np.where(np.isfinite(X),X,np.nan);med=np.nanmedian(X,axis=0);med=np.where(np.isfinite(med),med,0.);X=np.where(np.isfinite(X),X,med);std=X.std(axis=0);return [med,X.mean(axis=0),np.where(std>1e-9,std,1.)]

def calibration(p,y,g,splits=None):
 need(p.shape==y.shape and p.shape[1]==7 and len(g)==len(y),'shape');adj=np.full_like(p,np.nan);rr=[]
 for j in range(7):
  q=np.clip(p[:,j],1e-7,1-1e-7);yy=y[:,j];lp=logit(q)
  for f,(tr,te) in enumerate(splits if splits is not None else GroupKFold(n_splits=5).split(q,yy,g),1):
   need(not set(g[tr])&set(g[te]) and 0<yy[tr].sum()<len(tr),'hospital fold overlap or no events');a=brentq(lambda c:expit(lp[tr]+c).mean()-yy[tr].mean(),-12,12);adj[te,j]=expit(lp[te]+a)
   rr.append(dict(day=j+1,fold=f,train_centers=len(set(g[tr])),test_centers=len(set(g[te])),train_n=len(tr),test_n=len(te),shift=a,train_events=int(yy[tr].sum()),test_events=int(yy[te].sum())))
 need(np.isfinite(adj).all(),'incomplete OOF');return adj,rr

def normalized_id(x):
 # Normalize only numeric representation, not actual group membership.
 if pd.isna(x):return ''
 s=str(x).strip()
 if s.lower() in ('','nan','none','null','<na>'):return ''
 if s.endswith('.0') and s[:-2].lstrip('-').isdigit():return s[:-2]
 return s

def metrics(p,y):return dict(AUROC=roc_auc_score(y,p),AUPRC=average_precision_score(y,p),Brier=float(np.mean((p-y)**2)),OE=float(y.mean()/p.mean()),mean_risk=float(p.mean()))

def deterministic_folds(g,k=5):
 g=np.array([int(normalized_id(x)) for x in g],dtype=np.int64)
 u,inv,c=np.unique(g,return_inverse=True,return_counts=True)
 need(len(u)>=k,'not enough hospitals');loads=np.zeros(k,dtype=int);assign=np.full(len(u),-1,int)
 for i in sorted(range(len(u)),key=lambda i:(-int(c[i]),int(u[i]))):
  f=int(np.argmin(loads));assign[i]=f;loads[f]+=c[i]
 f=assign[inv];splits=[(np.flatnonzero(f!=j),np.flatnonzero(f==j)) for j in range(k)]
 need(all(len(te)>0 and not set(g[tr])&set(g[te]) for tr,te in splits),'invalid splits')
 return f,splits

def project_monotone(p):
 # Equal-weight least-squares isotonic projection of each cumulative risk curve.
 ans=np.empty_like(p)
 for i,row in enumerate(p):
  means=[];counts=[]
  for v in row:
   means.append(float(v));counts.append(1)
   while len(means)>1 and means[-2]>means[-1]:
    a,b=counts[-2:];means[-2:]=[(a*means[-2]+b*means[-1])/(a+b)];counts[-2:]=[a+b]
  ans[i]=np.repeat(means,counts)
 return ans

def fit_shared(p,y):
 lp=logit(np.clip(p,1e-7,1-1e-7));need(0<y.mean()<1,'no train events');return float(brentq(lambda a:expit(lp+a).mean()-y.mean(),-30,30))

def new_cal(p,y,g,splits):
 need(p.shape==y.shape and p.shape[1]==7 and (np.diff(y,axis=1)>=0).all(),'invalid cumulative labels')
 direct=p.copy();daily,ff=calibration(p,y,g,splits);shared=np.full_like(p,np.nan);coefs=[]
 for f,(tr,te) in enumerate(splits,1):
  a=fit_shared(p[tr],y[tr]);shared[te]=expit(logit(np.clip(p[te],1e-7,1-1e-7))+a)
  coefs.append(dict(fold=f,shift=a,train_n=len(tr),test_n=len(te),train_centers=len(set(g[tr])),test_centers=len(set(g[te]))))
 projected=project_monotone(daily)
 out=dict(direct=direct,daily_independent=daily,shared_intercept=shared,daily_isotonic_projection=projected)
 for n,v in out.items():
  need(np.isfinite(v).all() and ((v>=0)&(v<=1)).all(),'invalid probability '+n)
  if n!='daily_independent':need((np.diff(v,axis=1)>=-1e-12).all(),'monotonicity '+n)
 need(np.mean((projected-y)**2)<=np.mean((daily-y)**2)+1e-12,'projection squared-error inequality')
 return out,ff,coefs

def boot(P,y,g,B=1000):
 # Cluster resampling of fixed held-out predictions, not refitting calibration in bootstrap.
 u,inv=np.unique(g,return_inverse=True);members=[np.flatnonzero(inv==i) for i in range(len(u))];rng=np.random.default_rng(20261210)
 keys=[(m,n,j) for m in P for n in ('shared_intercept','daily_isotonic_projection') for j in (0,1,6)]
 vals={k:[] for k in keys}
 for _ in range(B):
  ii=np.concatenate([members[k] for k in rng.integers(len(u),size=len(u))]);
  for m,n,j in keys:
   yy=y[ii,j];a=P[m][n][ii,j];b=P[m]['direct'][ii,j]
   if yy.min()==yy.max():continue
   vals[m,n,j].append([roc_auc_score(yy,a)-roc_auc_score(yy,b),float(np.mean((a-yy)**2-(b-yy)**2))])
 rows=[]
 for m,n,j in keys:
  a=P[m][n][:,j];b=P[m]['direct'][:,j];yy=y[:,j];v=np.asarray(vals[m,n,j]);need(len(v)>=0.95*B,'insufficient valid bootstrap')
  for i,(metric,d) in enumerate([('AUROC',roc_auc_score(yy,a)-roc_auc_score(yy,b)),('Brier',np.mean((a-yy)**2-(b-yy)**2))]):
   lo,hi=np.quantile(v[:,i],[.025,.975]);rows.append(dict(model=m,method=n,day=j+1,metric=metric,difference=float(d),ci_low=float(lo),ci_high=float(hi),valid_replicates=len(v)))
 return rows

