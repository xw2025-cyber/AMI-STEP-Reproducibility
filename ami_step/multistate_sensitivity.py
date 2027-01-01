import argparse, hashlib, json, math, shutil, sys, threading, traceback, urllib.request

from pathlib import Path

from datetime import datetime, timezone

import numpy as np

import pandas as pd

import importlib.util

UNKNOWN='UNKNOWN_OR_CONFLICT'; ICU='RECORDED_ICU'; WARD='RECORDED_NON_ICU'; OTHER='OTHER_RECORDED_LOCATION'

EXPLICIT={'Coronary Care Unit (CCU)':ICU,'PACU':OTHER,'Medicine/Cardiology Intermediate':OTHER,'Surgery/Vascular/Intermediate':OTHER}

BROAD={**EXPLICIT,'Medicine':WARD,'Med/Surg':WARD,'Neurology':WARD,'Surgery/Trauma':WARD}

def need(x,m):
 if not x: raise RuntimeError(m)

def recode(raw,iv,mapping,old):
 raw=raw.copy();raw[['start_h','stop_h']]=raw[['start_h','stop_h']].apply(pd.to_numeric,errors='coerce');groups={r:list(g.itertuples(index=False)) for r,g in raw.groupby('rid')}; out=[]; changes=[]
 for r in iv.itertuples(index=False):
  a,b=float(r.start_h),float(r.end_h);parts=[(a,b,r.state)]
  if r.state==UNKNOWN and b>a:
   rows=groups[r.rid];edges=sorted({a,b,*[v for q in rows for v in (q.start_h,q.stop_h) if np.isfinite(v) and a<v<b]});parts=[]
   for x,y in zip(edges[:-1],edges[1:]):
    reason,c=old.reason(rows,(x+y)/2);s=mapping.get(c,UNKNOWN) if reason=='ICU_NAME_WITHOUT_ICUSTAY' else UNKNOWN;parts.append((x,y,s))
    if s!=UNKNOWN:changes.append((r.rid,c,s,y-x))
  for x,y,s in parts:
   if out and out[-1][0]==r.rid and out[-1][3]==s and abs(out[-1][2]-x)<1e-8:out[-1]=(r.rid,out[-1][1],y,s)
   else:out.append((r.rid,x,y,s))
 return pd.DataFrame(out,columns=['rid','start_h','end_h','state']),pd.DataFrame(changes,columns=['rid','careunit','state','hours'])

def overlap_audit(raw):
 """Existing transfer intervals vs actual icustays intervals; empirical not a cost-center map."""
 a=raw.copy();a[['start_h','stop_h']]=a[['start_h','stop_h']].apply(pd.to_numeric,errors='coerce');out=[]
 for rid,g in a.groupby('rid'):
  t=g[g.source=='TRANSFER'];ii=g[g.source=='ICU'];ranges=sorted((max(0,x),min(168,y)) for x,y in zip(ii.start_h,ii.stop_h) if np.isfinite(x) and np.isfinite(y) and min(168,y)>max(0,x));merged=[]
  for x,y in ranges:
   if merged and x<=merged[-1][1]:merged[-1][1]=max(y,merged[-1][1])
   else:merged.append([x,y])
  for r in t.itertuples(index=False):
   if not np.isfinite(r.start_h) or not np.isfinite(r.stop_h):continue
   x,y=max(0,r.start_h),min(168,r.stop_h)
   if y<=x:continue
   overlap=sum(max(0,min(y,b)-max(x,a)) for a,b in merged);out.append((rid,r.careunit,y-x,overlap))
 v=pd.DataFrame(out,columns=['rid','careunit','transfer_h','overlap_h']);s=v.groupby('careunit').agg(n=('rid','nunique'),records=('rid','size'),transfer_h=('transfer_h','sum'),overlap_h=('overlap_h','sum')).reset_index();s['overlap_fraction']=s.overlap_h/s.transfer_h;return s

def design(n,e,p,r,s=.9):
 # Criterion B3: approximate binary D7 endpoint, not a multistate/multinomial sample size formula.
 return math.ceil(p/((s-1)*math.log1p(-r/s)))

