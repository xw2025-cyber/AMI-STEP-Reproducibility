import argparse, hashlib, importlib.util, json, shutil, traceback, re, os

from pathlib import Path

from datetime import datetime, timezone

import numpy as np

import pandas as pd

from scipy.special import softmax, expit, logit

from scipy.optimize import brentq, minimize

from sklearn.metrics import roc_auc_score, average_precision_score

from threadpoolctl import threadpool_limits

B=1000; SEED=20261215; GRID=(.05,.15); L1=.25; TASKS=('strict_return','death_or_strict_return'); KEYS=('lo','hi','median','mean','scale','coef','intercept','classes')

def need(x,m):
 if not x:raise RuntimeError(m)

def daily(t,s):return (s[:,None]==1)&(t[:,None]<=24*np.arange(1,8)+1e-7)

def endpoints(death,discharge,ret):
 end=np.minimum(death,discharge);need(np.isfinite(end).all() and (end>0).all(),'terminal followup');need(np.all((np.isfinite(death)^np.isfinite(discharge))),'terminal states');need(np.all(~np.isfinite(ret)|((ret>0)&(ret<end-1e-9))),'invalid first return');out={}
 for task in TASKS:
  et=np.minimum(end,ret);s=np.where(ret<end,1,np.where(death<discharge,2 if task==TASKS[0] else 1,3));s=np.where(et<=168+1e-7,s,0);t=np.minimum(et,168);out[task]=(t,s,daily(t,s))
 return out

def portable(par):
 z={k:np.asarray(par[k]) for k in KEYS[:5]};z.update(coef=par['model'].coef_,intercept=par['model'].intercept_,classes=par['model'].classes_);return z

def predict(X,a):
 z=np.clip(np.where(np.isnan(X),a['median'],X),a['lo'],a['hi']);z=np.column_stack(((z-a['mean'])/a['scale'],np.isnan(X).astype(float)));cl=list(a['classes']);need(0 in cl and 1 in cl and len(cl)>=3,'classes');s=np.ones(len(X));f=np.zeros((len(X),len(cl)-1));out=[];others=[k for k in cl if k!=0]
 for d in range(7):
  pr=softmax(np.column_stack((z,np.tile(np.eye(7)[d,1:],(len(X),1))))@a['coef'].T+a['intercept'],axis=1);f+=s[:,None]*pr[:,[cl.index(k) for k in others]];s*=pr[:,cl.index(0)];need(np.max(np.abs(f.sum(1)+s-1))<1e-9,'probability mass');out.append(f.copy())
 p=np.stack(out,axis=1);need(np.isfinite(p).all() and (np.diff(p,axis=1)>=-1e-12).all(),'CIF');return p[:,:,others.index(1)],p,np.asarray(others)

def measure(y,p,w,thresholds):
 n=w.sum();e=w@y;r=e/n;pred=w@p/n;b=w@((p-y)**2)/n;z=logit(np.clip(p,1e-12,1-1e-12));v=np.full(8,np.nan);v[2:5]=[b,1-b/(r*(1-r)) if 0<r<1 else np.nan,r/pred if pred>0 else np.nan]
 if 0<e<n:
  v[:2]=[roc_auc_score(y,p,sample_weight=w),average_precision_score(y,p,sample_weight=w)]
  try:
   a=brentq(lambda x:float(w@(expit(z+x)-y)),-100,100);v[5]=a
   def loss(q):
    zz=q[0]+q[1]*z;rr=w*(expit(zz)-y);return float(w@(np.logaddexp(0,zz)-y*zz)),np.array([rr.sum(),rr@z])
   f=minimize(loss,[a,1],jac=True,method='BFGS');
   if np.isfinite(f.x).all() and np.max(np.abs(loss(f.x)[1]))<1e-3 and abs(f.x[1])<100:v[6:]=f.x
  except (ValueError,FloatingPointError):pass
 nb=w@((p[:,None]>=thresholds)*(y[:,None]-(1-y[:,None])*thresholds/(1-thresholds)))/n;return np.r_[v,nb,r-(1-r)*thresholds/(1-thresholds),np.zeros(len(thresholds))]

def evaluation(db,task,y,p,g,thresholds,B=B):
 thresholds=np.asarray(thresholds,float);_,gi=np.unique(g,return_inverse=True);G=gi.max()+1;names=['AUROC','AUPRC','Brier','Scaled_Brier','OE','calibration_in_large','joint_intercept','calibration_slope']+[f'{k}_{t:g}' for k in ('DCA','treat_all','treat_none') for t in thresholds];rng=np.random.default_rng(SEED);W=rng.multinomial(G,np.ones(G)/G,size=B);rows=[];bins=[]
 for j in range(7):
  yy=y[:,j].astype(int);pp=p[:,j];point=measure(yy,pp,np.ones(len(y)),thresholds);a=np.stack([measure(yy,pp,w[gi].astype(float),thresholds) for w in W]);events=int(yy.sum())
  for k,name in enumerate(names):
   v=a[:,k];v=v[np.isfinite(v)];ci=np.quantile(v,[.025,.975]) if len(v)>=.95*B and events>=10 and len(y)-events>=10 else [np.nan,np.nan];rows.append(dict(cohort=db,task=task,day=j+1,n=len(y),events=events,observed=yy.mean(),predicted=pp.mean(),metric=name,estimate=point[k],lower=ci[0],upper=ci[1],valid_draws=len(v)))
  for i,ix in enumerate(np.array_split(np.argsort(pp,kind='stable'),10),1):bins.append(dict(cohort=db,task=task,day=j+1,bin=i,n=len(ix),events=int(yy[ix].sum()),observed=yy[ix].mean(),predicted=pp[ix].mean()))
 return rows,bins

