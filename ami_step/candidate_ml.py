import os, sys, csv, json, hashlib, shutil, subprocess, traceback, platform, itertools, re

from pathlib import Path

from datetime import datetime

import importlib.util

EN=['K27_C5_L25','K27_C2_L25','K27_C15_L25','K27_C5_L75']

ML={'RF_leaf20':{'kind':'RF','n_estimators':120,'max_depth':8,'min_samples_leaf':20,'max_features':'sqrt'},'RF_leaf50':{'kind':'RF','n_estimators':120,'max_depth':6,'min_samples_leaf':50,'max_features':'sqrt'},'HGB_leaf7':{'kind':'HGB','max_iter':100,'learning_rate':.05,'max_leaf_nodes':7,'min_samples_leaf':40,'l2_regularization':5.},'HGB_leaf15':{'kind':'HGB','max_iter':100,'learning_rate':.05,'max_leaf_nodes':15,'min_samples_leaf':25,'l2_regularization':5.}}

ORDER=EN+list(ML); SEED=20261214

def need(v,msg):
    if not v: raise RuntimeError(msg)

def preprocess(X):
    import numpy as np
    # Same clinical inputs; robust train-only transform. Tree splitting does not require scaling but keep common form.
    a=np.asarray(X,float);need(not np.isinf(a).any(),'infinite value');need(np.isfinite(a).any(axis=0).all(),'all missing training feature')
    lo,hi=np.nanpercentile(a,[1,99],axis=0); med=np.nanmedian(a,axis=0)
    z=np.clip(np.where(np.isnan(a),med,a),lo,hi);mean=z.mean(0);scale=z.std(0);scale[scale<1e-10]=1
    return dict(lo=lo,hi=hi,median=med,mean=mean,scale=scale)

def transform(X,a):
    import numpy as np
    z=np.clip(np.where(np.isnan(X),a['median'],X),a['lo'],a['hi']);return np.column_stack(((z-a['mean'])/a['scale'],np.isnan(X).astype(float)))

def period(z,t,s):
    import numpy as np
    # Exact inherited expand() from the numerical source excerpts, including tolerance and row order.
    days=np.clip(np.ceil(np.asarray(t)/24-1e-9).astype(int),1,7)
    ids=np.repeat(np.arange(len(z)),days);d=np.concatenate([np.arange(n) for n in days])
    y=np.zeros(len(ids),dtype=int);y[np.cumsum(days)-1]=s
    return np.column_stack((z[ids],np.eye(7)[d][:,1:])),y

def fit_ml(X,t,s,c):
    from sklearn.ensemble import RandomForestClassifier,HistGradientBoostingClassifier
    p=preprocess(X); z,y=period(transform(X,p),t,s);params=dict(ML[c]);kind=params.pop('kind')
    model=RandomForestClassifier(**params,random_state=SEED,n_jobs=1) if kind=='RF' else HistGradientBoostingClassifier(**params,random_state=SEED,early_stopping=False)
    model.fit(z,y);need(model.classes_.tolist()==[0,1,3],'hazard class mismatch');return {'preprocess':p,'estimator':model,'configuration':c}

def predict(X,obj):
    import numpy as np
    z=transform(X,obj['preprocess']); m=obj['estimator'];need(m.classes_.tolist()==[0,1,3],'hazard classes');S=np.ones(len(z));F=np.zeros(len(z));out=[]
    for d in range(7):
        h=m.predict_proba(np.column_stack((z,np.tile(np.eye(7)[d,1:],(len(z),1)))));need(np.isfinite(h).all() and np.allclose(h.sum(1),1,atol=1e-8),'invalid hazard')
        F+=S*h[:,1];S*=h[:,0];out.append(F.copy())
    return np.column_stack(out)

def choose(sc,allowed):return min(allowed,key=lambda c:(sc[c],ORDER.index(c)))

