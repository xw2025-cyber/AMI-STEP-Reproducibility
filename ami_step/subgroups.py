import argparse, hashlib, json, shutil, traceback, importlib.util

from pathlib import Path

from datetime import datetime, timezone

import numpy as np

import pandas as pd

from scipy.special import expit, logit

from scipy.optimize import brentq

from sklearn.metrics import roc_auc_score, average_precision_score

from threadpoolctl import threadpool_limits

B=1000; SEED=20261211; DAYS=(1,3,7)

METRICS=['AUROC','AUPRC','Brier','OE','calibration_in_large','joint_intercept','calibration_slope']

def need(x,m):
 if not x: raise RuntimeError(m)

def cal(y,x,w):
 out=np.full(3,np.nan);n=w.sum();e=w@y
 if not 0<e<n:return out
 try:
  a=brentq(lambda b:float(w@(expit(x+b)-y)),-100,100);out[0]=a
  A=np.column_stack((np.ones(len(x)),x));b=np.array([a,1.]);
  for _ in range(60):
   f=expit(A@b);grad=A.T@(w*(f-y));H=A.T@((w*f*(1-f))[:,None]*A)
   if np.max(np.abs(grad))<1e-6:
    if np.max(np.abs(b))<50 and np.min(np.linalg.eigvalsh(H))>1e-8:out[1:]=b
    break
   step=np.linalg.solve(H,grad);b-=step/max(1.,np.max(np.abs(step))/3.)
   if np.max(np.abs(b))>=50:break
 except (ValueError,RuntimeError,np.linalg.LinAlgError,FloatingPointError):pass
 return out

def calc(y,p,x,w,allow_cal):
 a=np.full(7,np.nan);n=w.sum();e=w@y;expected=w@p
 if n<=0:return a
 a[2]=w@((y-p)**2)/n
 if expected>0:a[3]=e/expected
 if 0<e<n:
  a[0]=roc_auc_score(y,p,sample_weight=w);a[1]=average_precision_score(y,p,sample_weight=w)
  if allow_cal:a[4:]=cal(y,x,w)
 return a

def interval(v,B):
 v=np.asarray(v);v=v[np.isfinite(v)];return (*np.quantile(v,[.025,.975]),len(v)) if len(v)>=.95*B else (np.nan,np.nan,len(v))

def grouping(X,names):
 age,sex,cr,mp,gcs=[X[:,names.index(k)] for k in ['age','female','creatinine_last72h','map_min6_hourly','gcs_last24h']]
 need(np.isfinite(age).all() and np.isin(sex,[0,1]).all(),'age/sex invalid');need(((gcs[np.isfinite(gcs)]>=3)&(gcs[np.isfinite(gcs)]<=15)).all(),'GCS range')
 return {'age_lt65':age<65,'age_ge65':age>=65,'female':sex==1,'male':sex==0,'creatinine_lt1.5':cr<1.5,'creatinine_ge1.5':cr>=1.5,'creatinine_missing':~np.isfinite(cr),'MAP_lt70':mp<70,'MAP_ge70':mp>=70,'MAP_missing':~np.isfinite(mp),'GCS_lt15':gcs<15,'GCS_eq15':gcs==15,'GCS_missing':~np.isfinite(gcs)}

def evaluate(y,p,g,masks,B=B):
 _,gi=np.unique(g,return_inverse=True);G=gi.max()+1;W=np.random.default_rng(SEED).multinomial(G,np.ones(G)/G,size=B);out=[];draw={};est={}
 for lab,mask in masks.items():
  for day in DAYS:
   yy=y[mask,day-1];pp=p[mask,day-1];ii=gi[mask];n=len(yy);e=int(yy.sum());x=logit(np.clip(pp,1e-12,1-1e-12));allow=min(e,n-e)>=20
   a=calc(yy,pp,x,np.ones(n),allow);z=np.full((B,7),np.nan)
   if min(e,n-e)>=10:
    for k,w in enumerate(W):z[k]=calc(yy,pp,x,w[ii],allow)
   draw[lab,day]=z;est[lab,day]=a
   for j,metric in enumerate(METRICS):
    lo,hi,v=interval(z[:,j],B);out.append(dict(group=lab,day=day,n=n,events=e,hospitals=len(set(g[mask])),observed=e/n if n else np.nan,predicted=pp.mean() if n else np.nan,metric=metric,estimate=a[j],lower=lo,upper=hi,valid_draws=v,status='CI_OK' if np.isfinite(lo) else 'NO_STABLE_CI'))
 return out,draw,est

def contrasts(draw,est,B):
 out=[]
 for a,b in [('age_ge65','age_lt65'),('female','male'),('creatinine_ge1.5','creatinine_lt1.5'),('MAP_lt70','MAP_ge70'),('GCS_lt15','GCS_eq15'),('renal_RISE_DETECTED','renal_PAIRED_NO_RISE_DETECTED')]:
  for d in DAYS:
   if (a,d) not in draw or (b,d) not in draw:continue
   for j,m in enumerate(METRICS):
    lo,hi,n=interval(draw[a,d][:,j]-draw[b,d][:,j],B);out.append(dict(group_A=a,group_B=b,day=d,metric=m,estimate=est[a,d][j]-est[b,d][j],lower=lo,upper=hi,valid_draws=n))
 return out

