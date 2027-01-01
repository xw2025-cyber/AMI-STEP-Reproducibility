import argparse, csv, hashlib, json, math, os, re, shutil, sys, traceback, zipfile

from datetime import datetime

from pathlib import Path

import numpy as np

import pandas as pd

from sklearn.metrics import roc_auc_score, average_precision_score

B=1000; SEED_E=20261222; SEED_I=20261223

MODELS=['EN27','EN8']

def require(ok,msg):
    if not ok: raise ValueError(msg)

def risk(p,n):
    p=np.asarray(p,float)
    require(p.shape==(n,7) and np.isfinite(p).all() and ((p>=0)&(p<=1)).all() and (np.diff(p,axis=1)>=-1e-10).all(),'Invalid frozen cumulative predictions')
    return p

def y_from(time,status):
    return ((status[:,None]==1)&(time[:,None]<=24*np.arange(1,8)+1e-7)).astype(np.uint8)

def fingerprint(y,p): return dict(AUROC=float(roc_auc_score(y,p)),AP=float(average_precision_score(y,p)),Brier=float(np.mean((y-p)**2)))

def close(a,b,tol=1.1e-6): return abs(a-b)<=tol

def boot_counts(g,seed):
    u,idx=np.unique(g,return_inverse=True);rng=np.random.default_rng(seed)
    counts=np.empty((B,len(u)),dtype=np.uint16)
    for j in range(B): counts[j]=np.bincount(rng.choice(len(u),len(u),replace=True),minlength=len(u))
    return counts,idx

def interval(a,adjust=1):
    v=np.asarray(a,float);v=v[np.isfinite(v)]
    if len(v)<950:return (None,None,int(len(v)))
    return (float(np.quantile(v,.025/adjust)),float(np.quantile(v,1-.025/adjust)),int(len(v)))

def div(a,b):
    return float(a/b) if b>0 else np.nan

def confusion(y,sel,w):
    n=float(w.sum());e=float(w@y);k=float(w@sel);c=float(w@(sel*y));fp=k-c;fn=e-c;tn=n-e-fp
    return np.array([n,e,k,c,div(c,e),div(tn,n-e),div(c,k),div(tn,n-k),div(div(c,e),div(k,n)),div(k,c),div(c,n)-div(fp,n)*(.05/.95)])

MET=['n','events','selected','captured','sensitivity','specificity','PPV','NPV','enrichment','reviews_per_event','net_benefit_at_5pct']

RANK_MET=['n','events','selected','captured','capture','specificity','PPV','NPV','enrichment','reviews_per_event']

class Rank:
    def __init__(self,p):
        self.order=np.argsort(-np.asarray(p),kind='stable')
        q=np.asarray(p)[self.order]
        self.starts=np.r_[0,np.flatnonzero(q[1:]!=q[:-1])+1]
        self.ends=np.r_[self.starts[1:],len(q)]
    def select(self,w):
        ww=w[self.order];z=np.add.reduceat(ww,self.starts);before=np.r_[0,np.cumsum(z)[:-1]]
        k=int(math.ceil(float(ww.sum())/10))
        f=np.divide(np.clip(k-before,0,z),z,out=np.zeros(len(z),float),where=z>0)
        s=np.empty(len(w));s[self.order]=np.repeat(f,self.ends-self.starts)
        # every tie at the capacity boundary receives the same selection probability.
        return s
    def value(self,y,w):
        s=self.select(w);return confusion(y,s,w)[:-1]

def outstats(vals,draws,metrics,base):
    row=dict(base)
    for j,k in enumerate(metrics):
        point=float(vals[j]);row[k]=point if np.isfinite(point) else None
        if j>=4:
            lo,hi,v=interval(draws[:,j]);row[k+'_lower95']=lo;row[k+'_upper95']=hi;row[k+'_valid']=v
    return row

RANK_CACHE={}

def rank_compare(label,y,g,ps,cohort='eICU',history=None):
    count,idx=boot_counts(g,SEED_E if cohort=='eICU' else SEED_I)
    one=np.ones(len(y));ranks={k:Rank(v) for k,v in ps.items()}
    vals={k:r.value(y,one) for k,r in ranks.items()}
    # Full-cohort EN rows are published; the new contrast still needs paired draw statistics.
    arr={}
    digest=hashlib.sha256(np.asarray(y).tobytes()+'|'.join(map(str,g)).encode()).hexdigest()
    for k,r in ranks.items():
        cachekey=(cohort,digest,k,hashlib.sha256(np.asarray(ps[k],dtype=float).tobytes()).hexdigest())
        if cachekey not in RANK_CACHE:RANK_CACHE[cachekey]=np.array([r.value(y,c[idx].astype(float)) for c in count])
        arr[k]=RANK_CACHE[cachekey]
    rows=[]
    for k,v in vals.items():
        row=outstats(v,arr[k],RANK_MET,dict(cohort=cohort,comparison=label,model=k,cluster_count=len(set(g)),quota_nominal=.10,policy='pooled; tied boundary averaged',source='new fixed prediction rank assessment'))
        if history and k in MODELS and len(y)==4918:
            # Preserve published full cohort counts and CIs; do not replace them with a new marginal CI.
            rs=[r for r in history if r['day']==7 and r['model']==k and r['policy']=='pooled']
            if rs:
                for key,metric in [('capture','capture'),('PPV','PPV')]:
                    ref=next(r for r in rs if r['metric']==metric)
                    require(close(row[key],ref['estimate'],1e-6),label+' historical top-10% '+k+' mismatch')
                    row[key+'_lower95']=ref['lower'];row[key+'_upper95']=ref['upper'];row[key+'_valid']=1000
                row['source']='historical S9 capture and PPV intervals; additional metrics derived/paired draws only'
        rows.append(row)
    dif=[]
    for k in MODELS:
        if k not in vals or label not in vals:continue
        for metric in ['capture','PPV','enrichment','reviews_per_event']:
            j=RANK_MET.index(metric);dd=arr[k][:,j]-arr[label][:,j]
            lo,hi,valid=interval(dd);alo,ahi,_=interval(dd,12) if metric=='capture' else (None,None,0)
            dif.append(dict(cohort=cohort,comparison=label,contrast=k+' minus '+label,metric=metric,n=len(y),events=int(y.sum()),clusters=len(set(g)),selected=math.ceil(len(y)/10),estimate=vals[k][j]-vals[label][j],lower95=lo,upper95=hi,bonferroni_12_lower=alo,bonferroni_12_upper=ahi,valid=valid))
    return rows,dif

def threshold_eval(co,y,g,ps):
    one=np.ones(len(y))
    rows=[]
    for m,p in ps.items():
        sel=(p>=.05).astype(float)
        v=confusion(y,sel,one)
        row=dict(cohort=co,model=m,day=7,threshold=.05,cluster_count=len(set(g)),source='descriptive fixed D7 cumulative death prediction; no threshold optimization; DCA uncertainty retained in S19')
        row.update({k: (float(x) if np.isfinite(x) else None) for k,x in zip(MET,v)})
        rows.append(row)
    return rows

