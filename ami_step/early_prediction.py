import argparse, ast, hashlib, importlib.util, json, re, shutil, traceback

from datetime import datetime, timezone

from pathlib import Path

import numpy as np

import pandas as pd

from threadpoolctl import threadpool_limits

B=1000; SEED=20261215; QUOTAS=(.05,.10,.15,.20,.30)

def need(x,m):
 if not x: raise RuntimeError(m)

def evaluate(sm,cohort,model,y,P,g,rid,thresholds,B=B):
 """All anchor differences share weights; capacity fixed per anchor and horizon."""
 n=len(y);_,gi=np.unique(g,return_inverse=True);G=gi.max()+1;rng=np.random.default_rng(SEED);W=rng.multinomial(G,np.ones(G)/G,size=B);mnames=['AUROC','AUPRC','Brier','Scaled_Brier','OE','calibration_in_large','joint_intercept','calibration_slope']+[f'{k}_{t:g}' for k in ('DCA','treat_all','treat_none') for t in thresholds];anchors=[2,6,12];rows=[];diff=[];bins=[];caps=[];cdiff=[]
 def ci(v):
  v=np.asarray(v);v=v[np.isfinite(v)];return (*np.quantile(v,[.025,.975]),len(v)) if len(v)>=.95*B else (np.nan,np.nan,len(v))
 def rr(a,b):return np.divide(a,b,out=np.full(np.shape(a),np.nan,dtype=float),where=b>0)
 for j in range(7):
  yy=y[:,j];pt=np.stack([sm.measure(yy,p[:,j],np.ones(n),thresholds) for p in P]);a=np.empty((B,3,len(mnames)))
  for b,w in enumerate(W):
   for k,p in enumerate(P):a[b,k]=sm.measure(yy,p[:,j],w[gi].astype(float),thresholds)
  info=dict(cohort=cohort,model=model,day=j+1,n=n,events=int(yy.sum()))
  for k,h in enumerate(anchors):
   for t,met in enumerate(mnames):
    lo,hi,v=ci(a[:,k,t]);rows.append(dict(**info,anchor_h=h,metric=met,estimate=pt[k,t],lower=lo,upper=hi,valid_draws=v,observed=yy.mean(),predicted=P[k,:,j].mean()))
    if k and not met.startswith(('treat_all','treat_none')):
     lo,hi,v=ci(a[:,k,t]-a[:,0,t]);diff.append(dict(**info,contrast=f'T{h} minus T2',metric=met,estimate=pt[k,t]-pt[0,t],lower=lo,upper=hi,valid_draws=v))
   for b,ix in enumerate(np.array_split(np.argsort(P[k,:,j],kind='stable'),10),1):bins.append(dict(**info,anchor_h=h,bin=b,bin_n=len(ix),observed=yy[ix].mean(),predicted=P[k,ix,j].mean()))
  den=W@np.bincount(gi,weights=yy,minlength=G)
  for q in QUOTAS:
   ca=[]
   for k,h in enumerate(anchors):
    sel=np.zeros(n,bool);sel[np.lexsort((np.asarray(rid,str),-P[k,:,j]))[:int(np.ceil(q*n))]]=True;tp=int((sel*yy).sum());nn=int(sel.sum());num=W@np.bincount(gi,weights=sel*yy,minlength=G);rev=W@np.bincount(gi,weights=sel,minlength=G);v1=rr(num,den);v2=rr(num,rev);p1=tp/yy.sum();p2=tp/nn;ca.append((v1,v2,p1,p2))
    for met,arr,p0 in [('capture',v1,p1),('PPV',v2,p2)]:
     lo,hi,v=ci(arr);caps.append(dict(**info,anchor_h=h,quota=q,review_n=nn,captured=tp,missed=int(yy.sum())-tp,metric=met,estimate=p0,lower=lo,upper=hi,valid_draws=v))
    if k:
     for m,ix in [('capture',0),('PPV',1)]:
      lo,hi,v=ci(ca[k][ix]-ca[0][ix]);cdiff.append(dict(**info,contrast=f'T{h} minus T2',quota=q,metric=m,estimate=ca[k][ix+2]-ca[0][ix+2],lower=lo,upper=hi,valid_draws=v))
  print(cohort,model,'D'+str(j+1),'COMPLETE',flush=True)
 return rows,diff,bins,caps,cdiff

