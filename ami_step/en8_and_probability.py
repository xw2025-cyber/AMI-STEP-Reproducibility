import argparse, csv, hashlib, importlib.util, json, shutil, sys, traceback, zipfile

from pathlib import Path

from datetime import datetime, timezone

import numpy as np

import pandas as pd

from scipy.special import expit, logit, softmax

from scipy.optimize import brentq

from sklearn.metrics import roc_auc_score, average_precision_score

from threadpoolctl import threadpool_limits

FEATURES=['age','female','icu_hours_at_t0','map_min6_hourly','hr_mean6_hourly','spo2_min6_hourly','gcs_last24h','creatinine_last72h']

KEYS=['lo','hi','median','mean','scale','coef','intercept','classes']

METRICS=['AUROC','AUPRC','Brier','OE','calibration_in_large','joint_intercept','calibration_slope']

QUOTAS=[.05,.10,.15,.20,.30]

B=1000; SEED=20261211

def need(x,msg):
    if not x: raise RuntimeError(msg)

def prob(X,a):
    X=np.asarray(X,float);need(X.ndim==2 and X.shape[1]==len(a['median']) and not np.isinf(X).any(),'bad input');need(list(a['classes'])==[0,1,3],'bad classes')
    z=np.clip(np.where(np.isnan(X),a['median'],X),a['lo'],a['hi']);z=np.column_stack(((z-a['mean'])/a['scale'],np.isnan(X).astype(float)))
    S=np.ones(len(X));D=np.zeros(len(X));C=np.zeros(len(X));d=[];c=[];s=[]
    for j in range(7):
        p=softmax(np.column_stack((z,np.tile(np.eye(7)[j,1:],(len(X),1))))@a['coef'].T+a['intercept'],axis=1)
        D+=S*p[:,1];C+=S*p[:,2];S*=p[:,0];d.append(D.copy());c.append(C.copy());s.append(S.copy())
    d,c,s=[np.stack(v,axis=1) for v in (d,c,s)]
    need(np.max(np.abs(d+c+s-1))<1e-10 and (np.diff(d,axis=1)>=-1e-12).all(),'competing-risk probability failure');return d,c,s

def cal(y,p,w):
    x=logit(np.clip(p,1e-10,1-1e-10)); ev=w@y; N=w.sum()
    if not 0<ev<N:return np.full(3,np.nan)
    try: a=brentq(lambda b: w@(expit(x+b)-y),-60,60)
    except ValueError:return np.full(3,np.nan)
    # Diagnostic joint logistic calibration: stable Newton with backtracking; no prediction updates.
    A=np.column_stack((np.ones(len(x)),x)); b=np.array([a,1.]);
    def loss(v):
        t=A@v; return float(w@(np.logaddexp(0,t)-y*t))
    for _ in range(60):
        f=expit(A@b); grad=A.T@(w*(f-y))
        if np.max(np.abs(grad))<1e-6:return np.array([a,b[0],b[1]])
        H=A.T@((w*f*(1-f))[:,None]*A)
        try:step=np.linalg.solve(H,grad)
        except np.linalg.LinAlgError:break
        old=loss(b);k=1.
        while k>1e-8 and loss(b-k*step)>old+1e-12:k*=.5
        if k<=1e-8:break
        b-=k*step
        if np.max(np.abs(b))>100:break
    return np.array([a,np.nan,np.nan])

def stat(y,p,w,thresholds):
    n=w.sum();e=w@y;den=w@p
    if not 0<e<n or den<=0:return np.full(len(METRICS)+len(thresholds),np.nan)
    z=[roc_auc_score(y,p,sample_weight=w),average_precision_score(y,p,sample_weight=w),w@((y-p)**2)/n,e/den,*cal(y,p,w)]
    z.extend(w@((p>=t)*(y-(1-y)*t/(1-t)))/n for t in thresholds)
    return np.array(z,float)

def ci(v,B):
    v=np.asarray(v,float);v=v[np.isfinite(v)];return (*map(float,np.quantile(v,[.025,.975])),len(v)) if len(v)>=.95*B else (None,None,len(v))

def small_cell(y,sel):
    y=np.asarray(y,bool);sel=np.asarray(sel,bool)
    return any(0<int(x)<10 for x in ((y&sel).sum(),(y&~sel).sum(),(~y&sel).sum(),(~y&~sel).sum()))

def evaluate(y,P,g,thresholds,B=B,seed=SEED):
    _,i=np.unique(g,return_inverse=True);G=i.max()+1;rng=np.random.default_rng(seed);W=rng.multinomial(G,np.full(G,1/G),B);L=len(METRICS)+len(thresholds)
    point=np.empty((2,7,L));boot=np.full((B,2,7,L),np.nan);base=np.ones(len(y));
    with threadpool_limits(limits=1):
        for k in range(2):
            for j in range(7):point[k,j]=stat(y[:,j],P[k,:,j],base,thresholds)
        for b,w in enumerate(W):
            for k in range(2):
                for j in range(7):boot[b,k,j]=stat(y[:,j],P[k,:,j],w[i],thresholds)
            if (b+1)%200==0:print('Paired external bootstrap',b+1,'/',B,flush=True)
    rows=[];dca=[]
    for j in range(7):
        for k,label in enumerate(('EN27','EN8','EN27 minus EN8')):
            est=point[k,j] if k<2 else point[0,j]-point[1,j]; draws=boot[:,k,j] if k<2 else boot[:,0,j]-boot[:,1,j]
            for l,name in enumerate(METRICS):
                lo,hi,n=ci(draws[:,l],B);rows.append(dict(model_or_comparison=label,day=j+1,metric=name,estimate=float(est[l]) if np.isfinite(est[l]) else None,lower=lo,upper=hi,valid_draws=n,status='OK' if lo is not None and np.isfinite(est[l]) else 'INSUFFICIENT_VALID_DRAWS'))
            for l,t in enumerate(thresholds,len(METRICS)):
                indices=(k,) if k<2 else (0,1);safe=not any(small_cell(y[:,j],P[v,:,j]>=t) for v in indices)
                lo,hi,n=ci(draws[:,l],B);prev=float(y[:,j].mean());dca.append(dict(model_or_comparison=label,day=j+1,threshold=t,estimate=float(est[l]) if safe else None,lower=lo if safe else None,upper=hi if safe else None,valid_draws=n,treat_all=prev-(1-prev)*t/(1-t),treat_none=0,status='OK' if safe and lo is not None else 'SUPPRESSED_OR_INSUFFICIENT'))
    return rows,dca

