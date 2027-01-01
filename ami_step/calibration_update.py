import argparse, hashlib, importlib.util, json, shutil, traceback, re

from pathlib import Path

from datetime import datetime, timezone

import numpy as np

import pandas as pd

from scipy.special import softmax, logsumexp

from scipy.optimize import minimize

from sklearn.model_selection import GroupKFold

from threadpoolctl import threadpool_limits

B=1000; SEED=20261211; PHASE=np.array([0,1,2,2,2,2,2])

def need(x,m):
 if not x:raise RuntimeError(m)

def logits(X,a):
 need(a['classes'].tolist()==[0,1,3] and X.shape[1]==len(a['median']),'model shape/class')
 z=np.clip(np.where(np.isnan(X),a['median'],X),a['lo'],a['hi']);z=np.column_stack(((z-a['mean'])/a['scale'],np.isnan(X).astype(float)))
 return np.stack([np.column_stack((z,np.tile(np.eye(7)[d,1:],(len(X),1))))@a['coef'].T+a['intercept'] for d in range(7)],axis=1)

def cif(z):
 p=softmax(z,axis=-1);S=np.cumprod(p[:,:,0],axis=1);at=np.column_stack([np.ones(len(z)),S[:,:-1]]);D=np.cumsum(at*p[:,:,1],axis=1);C=np.cumsum(at*p[:,:,2],axis=1)
 need(np.isfinite(D).all() and np.max(np.abs(D+C+S-1))<1e-10 and (np.diff(D,axis=1)>=-1e-12).all() and (np.diff(C,axis=1)>=-1e-12).all(),'competing risk invariant');return D,C,S

def person_days(t,s):
 # Inherit original trainer interval mapping, not a newly invented boundary.
 d=np.clip(np.ceil(np.asarray(t)/24-1e-9).astype(int),1,7);i=np.repeat(np.arange(len(t)),d);j=np.concatenate([np.arange(k) for k in d]);y=np.zeros(len(i),int);y[np.cumsum(d)-1]=np.where(s==3,2,s);return i,j,y

def update(z,t,s,g):
 pred=np.full_like(z,np.nan);folds=[];assign=np.zeros(len(z),int)
 for k,(tr,te) in enumerate(GroupKFold(5).split(z,groups=g),1):
  need(not set(g[tr])&set(g[te]),'hospital overlap');i,j,y=person_days(t[tr],s[tr]);base=z[tr][i,j];offs=np.zeros((3,3))
  for phase in range(3):
   ix=PHASE[j]==phase;v=base[ix];yy=y[ix];need(len(v)>0,'empty phase')
   def fun(b):
    w=v+np.r_[0.,b];pr=softmax(w,axis=1);loss=(logsumexp(w,axis=1)-w[np.arange(len(w)),yy]).sum()+.5*(b@b);grad=pr[:,1:].sum(0)-np.bincount(yy,minlength=3)[1:]+b;return float(loss),grad
   f=minimize(fun,np.zeros(2),jac=True,method='BFGS',options={'gtol':1e-7});need(np.isfinite(f.x).all() and np.max(np.abs(fun(f.x)[1]))<1e-4,'offset optimizer failed');offs[phase,1:]=f.x
   folds.append(dict(fold=k,phase=['D1','D2','D3_D7'][phase],training_hospitals=len(set(g[tr])),held_hospitals=len(set(g[te])),training_rows=len(v),death_rows=int((yy==1).sum()),discharge_rows=int((yy==2).sum()),death_offset=float(f.x[0]),discharge_offset=float(f.x[1]),gradient_max=float(np.max(np.abs(fun(f.x)[1])))))
  pred[te]=z[te]+offs[PHASE];assign[te]=k
 need((assign>0).all() and np.isfinite(pred).all(),'update incomplete');return cif(pred),folds,assign

def ci_table(ev,y,pp,g,thresholds,labels):
 r,b,n=ev.fixed_prediction_ci(y,np.stack(pp),g,thresholds,B=B,seed=SEED);mp=dict(zip(['locked20','EN32_direct_archived','EN8_direct_archived'],labels))
 for a in r:a['model_or_comparison']=' minus '.join(mp.get(x,x) for x in a['model_or_comparison'].split(' minus '))
 for a in b:a['model']=mp.get(a['model'],a['model'])
 return pd.DataFrame(r),pd.DataFrame(b),n

