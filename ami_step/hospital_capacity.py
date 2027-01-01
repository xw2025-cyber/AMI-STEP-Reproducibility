import argparse, json, math, shutil, sys, traceback

from pathlib import Path

from datetime import datetime, timezone

import numpy as np

import pandas as pd

def need(x,msg):
    if not x: raise ValueError(msg)

def masks(rid,h,p,k):
    rid=np.asarray(rid,str); h=np.asarray(h,str); p=np.asarray(p,float)
    sites,ix=np.unique(h,return_inverse=True); n=np.bincount(ix); N=len(rid)
    need(0<=k<=N and len(set(rid))==N and len(h)==len(p)==N,'identity or quota invalid')
    # Integer Hamilton apportionment; ties resolved by site string, never risk/outcome.
    base,rem=np.divmod(k*n,N); slots=k-int(base.sum())
    q=base.copy(); q[np.lexsort((sites,-rem))[:slots]]+=1
    need(q.sum()==k and (q<=n).all(),'allocation failure')
    pooled=np.zeros(N,bool); pooled[np.lexsort((rid,-p))[:k]]=True
    local=np.zeros(N,bool)
    for j in range(len(sites)):
        sel=np.flatnonzero(ix==j); local[sel[np.lexsort((rid[sel],-p[sel]))[:q[j]]]]=True
    need(local.sum()==pooled.sum()==k and np.array_equal(np.bincount(ix,weights=local,minlength=len(q)),q),'mask allocation failure')
    return sites,ix,n,q,pooled,local

def summarize(y,ix,n,q,pooled,local,W):
    G=len(n); y=np.asarray(y,bool)
    def cnt(a):return np.bincount(ix,weights=np.asarray(a,int),minlength=G)
    E=cnt(y); P=cnt(pooled); L=cnt(local); A=cnt(pooled&y); B=cnt(local&y)
    def ratio(a,b):return np.divide(a,b,out=np.full(np.shape(a),np.nan,dtype=float),where=b>0)
    def ci(a):
        a=a[np.isfinite(a)];return (float(np.quantile(a,.025)),float(np.quantile(a,.975))) if len(a)>=950 else (None,None)
    def row(metric,v,arr):
        lo,hi=ci(arr);return dict(metric=metric,estimate=float(v),lower=lo,upper=hi,valid_draws=int(np.isfinite(arr).sum()))
    rows=[]
    for label,S,C in [('pooled',P,A),('site_proportional',L,B)]:
        e=int(E.sum()); s=int(S.sum()); c=int(C.sum());
        # Withhold an entire pair if any new aggregate event/non-event margin is small.
        need(e>0 and s>0,'empty endpoint or review set')
        if any(0<x<10 for x in (c,e-c,s-c,int(n.sum())-s-e+c)):
            return None,None,None
        for met,point,draw in [('capture',c/e,ratio(W@C,W@E)),('PPV',c/s,ratio(W@C,W@S)),('workload',s/n.sum(),ratio(W@S,W@n))]:
            rows.append(dict(policy=label,n=int(n.sum()),events=e,review_n=s,captured=c,**row(met,point,draw)))
    # Fixed selection masks; common hospital bootstrap weights throughout.
    dif=[row('capture_local_minus_pooled',(B-A).sum()/E.sum(),ratio(W@(B-A),W@E)),row('PPV_local_minus_pooled',B.sum()/L.sum()-A.sum()/P.sum(),ratio(W@B,W@L)-ratio(W@A,W@P))]
    # No site-level public data. Distribution summaries over 168 sites, no identifiers or extrema.
    work=[]
    for label,S in [('pooled',P),('site_proportional',L)]:
        rate=S/n
        work.append(dict(policy=label,site_count=G,median=float(np.median(rate)),q25=float(np.quantile(rate,.25)),q75=float(np.quantile(rate,.75)),zero_slot_sites=int((S==0).sum()) if (S==0).sum()>=10 or (S==0).sum()==0 else None))
    return rows,dif,work

