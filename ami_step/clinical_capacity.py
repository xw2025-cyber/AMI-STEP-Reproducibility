import argparse,csv,hashlib,importlib.util,io,json,math,shutil,subprocess,sys,zipfile

from datetime import datetime

from pathlib import Path

from collections import Counter

def need(ok,msg):
 if not ok:raise ValueError(msg)

def capflag(p,q):
 import numpy as np
 k=max(1,math.ceil(len(p)*q));return p>=np.sort(p)[-k]

def policies(dev,p,groups,q):
 import numpy as np
 fixed=float(np.sort(dev)[-max(1,math.ceil(len(dev)*q))]);site=np.zeros(len(p),bool)
 for g in np.unique(groups):
  ix=np.flatnonzero(groups==g);site[ix]=capflag(p[ix],q)
 return fixed,{'development_threshold':p>=fixed,'external_pooled_quota':capflag(p,q),'external_within_hospital_quota':site}

def stat(a):
 # n, deaths, flagged, true positive
 n,e,f,t=map(float,a);return (f/n,t/e if e else float('nan'),t/f if f else float('nan'),f/t if t else float('nan'))

def finite(x):return float(x) if math.isfinite(x) else ''

def suppress(v):return '1-9' if 0<int(v)<10 else int(v)

def capacity(dev,external,y,groups,seed=20261210,B=1000):
 import numpy as np
 g,gi=np.unique(groups,return_inverse=True);G=len(g);need(G>=10,'too few hospitals');rng=np.random.default_rng(seed);draw=rng.multinomial(G,np.repeat(1/G,G),size=B);counts=np.bincount(gi,minlength=G);events=np.bincount(gi,weights=y,minlength=G);out=[];diff=[];contrib={}
 for m in ('32','8'):
  for q in (.10,.20,.30):
   threshold,flags=policies(dev[m],external[m],groups,q)
   for rule,f in flags.items():
    flagged=np.bincount(gi,weights=f,minlength=G);tp=np.bincount(gi,weights=f*y,minlength=G);a=np.stack([counts,events,flagged,tp],axis=1);contrib[m,q,rule]=a;est=stat(a.sum(axis=0));boot=draw@a;bs=np.array([stat(v) for v in boot]);work=flagged/counts;row=dict(model=m,target_capacity=q,policy=rule,development_threshold=threshold if rule=='development_threshold' else '',n=int(counts.sum()),deaths=int(events.sum()),flagged=suppress(flagged.sum()),captured_deaths=suppress(tp.sum()),hospitals=G,zero_flag_hospitals=suppress(sum(flagged==0)),hospital_workload_p10=float(np.quantile(work,.1)),hospital_workload_median=float(np.median(work)),hospital_workload_p90=float(np.quantile(work,.9)))
    for j,name in enumerate(('workload','capture','ppv','reviews_per_death')):
     z=bs[:,j];z=z[np.isfinite(z)];row[name]=finite(est[j]);row[name+'_ci_low']=float(np.quantile(z,.025)) if len(z) else '';row[name+'_ci_high']=float(np.quantile(z,.975)) if len(z) else '';row[name+'_valid_bootstrap']=len(z)
    out.append(row)
 for q in (.10,.20,.30):
  for rule in ('development_threshold','external_pooled_quota','external_within_hospital_quota'):
   a=contrib['8',q,rule];b=contrib['32',q,rule];x=np.array([stat(v) for v in draw@a]);z=np.array([stat(v) for v in draw@b]);obs=np.array(stat(a.sum(axis=0)))-np.array(stat(b.sum(axis=0)))
   for j,name in enumerate(('workload','capture','ppv')):
    vals=x[:,j]-z[:,j];vals=vals[np.isfinite(vals)];diff.append(dict(target_capacity=q,policy=rule,comparison='8_minus_32',metric=name,difference=finite(obs[j]),ci_low=float(np.quantile(vals,.025)) if len(vals) else '',ci_high=float(np.quantile(vals,.975)) if len(vals) else '',valid_bootstrap=len(vals)))
 return out,diff

