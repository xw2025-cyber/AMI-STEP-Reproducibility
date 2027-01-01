import argparse, hashlib, importlib.util, json, shutil, traceback

from datetime import datetime, timezone

from pathlib import Path

import numpy as np

import pandas as pd

from scipy.special import logit

from sklearn.linear_model import LogisticRegression

from sklearn.preprocessing import StandardScaler

from threadpoolctl import threadpool_limits

WINDOWS=((24,48),(48,168))

THRESHOLDS=np.array([.005,.01,.02,.03,.05,.10]);B=1000;SEED=20261215;C=.1

def need(x,m):
 if not x:raise RuntimeError(m)

def interval_risk(cif,all_causes,L,H):
 a=L//24-1;b=H//24-1;surv=1-all_causes[:,a,:].sum(1);need((surv>1e-12).all(),'zero model survivor probability');r=(cif[:,b]-cif[:,a])/surv;need(np.isfinite(r).all() and (r>=-1e-10).all() and (r<=1+1e-10).all(),'conditional risk bounds');return np.clip(r,1e-9,1-1e-9)

def covariates(score,cr,delta,kind):
 z=logit(np.clip(score,1e-9,1-1e-9))[:,None]
 if kind=='dynamic':
  cr=np.where(cr>0,cr,np.nan);z=np.column_stack([z,np.log(cr),delta,np.isnan(cr).astype(float),np.isnan(delta).astype(float)])
 return z

def fit_update(X,y,tr,te):
 need(tr.sum()>0 and te.sum()>0 and np.unique(y[tr]).size==2,'fold event support');med=np.nanmedian(X[tr],axis=0);need(np.isfinite(med).all(),'unavailable training feature');Z=np.where(np.isnan(X),med,X);sc=StandardScaler().fit(Z[tr]);z=sc.transform(Z)
 with threadpool_limits(limits=1):f=LogisticRegression(C=C,solver='lbfgs',max_iter=1000,tol=1e-9).fit(z[tr],y[tr]);p=f.predict_proba(z[te])[:,1]
 need(f.n_iter_[0]<1000 and np.isfinite(p).all(),'fit convergence');return p,dict(median=med.tolist(),mean=sc.mean_.tolist(),scale=sc.scale_.tolist(),coef=f.coef_.ravel().tolist(),intercept=float(f.intercept_[0]),iterations=int(f.n_iter_[0]))

def stats(sm,y,P,g,task,L,H,pop):
 labels=['frozen_interval_reference','score_only_update','dynamic_renal_update'];names=['AUROC','AUPRC','Brier','Scaled_Brier','OE','calibration_in_large','joint_intercept','calibration_slope']+[f'{k}_{t:g}' for k in ('DCA','treat_all','treat_none') for t in THRESHOLDS];_,gi=np.unique(g,return_inverse=True);G=gi.max()+1;rng=np.random.default_rng(SEED);W=rng.multinomial(G,np.ones(G)/G,size=B);pt=np.stack([sm.measure(y,p,np.ones(len(y)),THRESHOLDS) for p in P]);a=np.empty((B,3,len(names)))
 for b,w in enumerate(W):
  for k,p in enumerate(P):a[b,k]=sm.measure(y,p,w[gi].astype(float),THRESHOLDS)
 rows=[];diff=[];bins=[];ev=int(y.sum());info=dict(task=task,landmark_h=L,horizon_end_h=H,population=pop,n=len(y),events=ev)
 def ci(v):
  z=v[np.isfinite(v)];return (*np.quantile(z,[.025,.975]),len(z)) if len(z)>=.95*B and ev>=10 and len(y)-ev>=10 else (np.nan,np.nan,len(z))
 for k,lab in enumerate(labels):
  for j,name in enumerate(names):
   lo,hi,v=ci(a[:,k,j]);rows.append(dict(**info,model=lab,metric=name,estimate=pt[k,j],lower=lo,upper=hi,valid_draws=v,observed=y.mean(),predicted=P[k].mean()))
  for b,ix in enumerate(np.array_split(np.argsort(P[k],kind='stable'),5),1):bins.append(dict(**info,model=lab,bin=b,bin_n=len(ix),bin_events=int(y[ix].sum()),observed=y[ix].mean(),predicted=P[k][ix].mean()))
 for k,l in [(2,1),(2,0),(1,0)]:
  for j,name in enumerate(names):
   if name.startswith(('treat_all','treat_none')):continue
   lo,hi,v=ci(a[:,k,j]-a[:,l,j]);diff.append(dict(**info,contrast=labels[k]+' minus '+labels[l],metric=name,estimate=pt[k,j]-pt[l,j],lower=lo,upper=hi,valid_draws=v))
 return rows,diff,bins

