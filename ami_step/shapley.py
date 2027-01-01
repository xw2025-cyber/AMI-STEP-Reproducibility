import os, sys, csv, json, hashlib, shutil, subprocess, traceback, platform, importlib.util

from pathlib import Path

from datetime import datetime

SEED=20261215

def need(x,m):
    if not x: raise RuntimeError(m)

def shapley(X,B,predict,reps=8,seed=SEED):
    import numpy as np
    rng=np.random.default_rng(seed);n,k=X.shape;out=np.zeros((2,n,k,2));base=predict(B)[:,[0,6]].mean(0);target=predict(X)[:,[0,6]]
    # Batch all paths for one row; each half has identical background weights.
    for i,x in enumerate(X):
        for half in range(2):
            paths=[];orders=[]
            for b in B:
                for _ in range(reps//2):
                    o=rng.permutation(k)
                    for order in (o,o[::-1]):
                        a=np.tile(b,(k+1,1));
                        for j,col in enumerate(order):a[j+1:,col]=x[col]
                        paths.append(a);orders.append(order)
            p=predict(np.concatenate(paths))[:,[0,6]].reshape(len(paths),k+1,2);delta=np.diff(p,axis=1)
            for j,o in enumerate(orders):out[half,i,o]+=delta[j]/len(paths)
        if (i+1)%32==0:print('SHAP rows',i+1,'/',n,flush=True)
    val=out.mean(0);err=float(np.max(np.abs(base+val.sum(1)-target)));need(err<1e-9,'Shapley additivity failed')
    return base,target,val,out,err

