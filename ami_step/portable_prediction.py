import os, sys, json, hashlib, itertools, csv, warnings, platform

from pathlib import Path

import numpy as np

from sklearn.metrics import roc_auc_score, average_precision_score

from scipy.special import softmax, expit

import sklearn, scipy

from threadpoolctl import threadpool_limits

PAIR='creatinine_pair_status'; FIXED={(27,.05,.25):'prior27',(28,.05,.25):'prior28'}

def need(ok,msg):
    if not ok: raise RuntimeError(msg)

def verify(p,n):
    need(p.shape==(n,7) and np.isfinite(p).all() and (p>=-1e-9).all() and (p<=1+1e-9).all() and (np.diff(p,axis=1)>=-1e-10).all(),'invalid cumulative incidence')

def score(y,p):return float(np.mean((y-p)**2))

def portable_predict(X,a):
    X=np.asarray(X,float);need(X.ndim==2 and X.shape[1]==len(a['median']) and not np.isinf(X).any(),'invalid locked input');z=np.clip(np.where(np.isnan(X),a['median'],X),a['lo'],a['hi']);z=np.column_stack(((z-a['mean'])/a['scale'],np.isnan(X).astype(float)))
    classes=a['classes'].tolist();need(classes==[0,1,3],'unexpected competing risk classes');S=np.ones(len(X));F=np.zeros(len(X));out=[]
    for d in range(7):
        q=np.column_stack((z,np.tile(np.eye(7)[d,1:],(len(X),1))))@a['coef'].T+a['intercept'];p=softmax(q,axis=1);F+=S*p[:,classes.index(1)];S*=p[:,classes.index(0)];out.append(F.copy())
    p=np.column_stack(out);verify(p,len(X));return p

