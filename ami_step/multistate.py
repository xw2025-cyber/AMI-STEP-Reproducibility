import argparse, hashlib, importlib.util, json, re, shutil, traceback

from datetime import datetime, timezone

from pathlib import Path

import numpy as np

import pandas as pd

STATES=['RECORDED_ICU','RECORDED_NON_ICU','OTHER_RECORDED_LOCATION','UNKNOWN_OR_CONFLICT','DEATH','ALIVE_DISCHARGE']

def need(x,msg):
 if not x: raise RuntimeError(msg)

def chain(rows,end,terminal):
 stop=min(168.,end); valid=[]; invalid=[]
 for row in rows:
  if row.source=='INDEX':continue
  a,b=row.start_h,row.stop_h
  if np.isfinite(a) and np.isfinite(b) and b==a:continue
  if not np.isfinite(a) or not np.isfinite(b) or b<a:
   # Unknown extent: missing start/end makes the relevant recorded interval ambiguous, not imputed occupancy.
   lo=max(0.,min(a,b)) if np.isfinite(a) and np.isfinite(b) else (max(0.,a) if np.isfinite(a) else 0.);hi=min(stop,max(a,b)) if np.isfinite(a) and np.isfinite(b) else (min(stop,b) if np.isfinite(b) else stop)
   if hi>lo:invalid.append((lo,hi))
   continue
  a=max(0.,a);b=min(stop,b)
  if b>a:valid.append((a,b,row.source,str(row.careunit).strip(),str(row.icu_unit).lower() in ('t','true','1')))
 edges=sorted({0.,stop,*[x for a,b,*_ in valid for x in (a,b)],*[x for a,b in invalid for x in (a,b)]});out=[]
 for a,b in zip(edges[:-1],edges[1:]):
  if b<=a:continue
  mid=(a+b)/2;active=[x for x in valid if x[0]<=mid<x[1]];icu=[x for x in active if x[2]=='ICU'];tr=[x for x in active if x[2]=='TRANSFER'];bad=any(x<=mid<y for x,y in invalid)
  if len(icu)==1 and not bad:state=STATES[0]
  elif bad or len(icu)>1 or len(tr)!=1 or not tr[0][3] or tr[0][4] or re.search(r'\bicu\b|intensive care|critical care',tr[0][3],re.I):state=STATES[3]
  elif re.search(r'emergency|\bed\b|observation|procedur|recovery|\bpacu\b|operating|discharge|admission|unknown',tr[0][3],re.I):state=STATES[2]
  else:state=STATES[1]
  if out and out[-1][2]==state:out[-1]=(out[-1][0],b,state)
  else:out.append((a,b,state))
 if end<=168:out.append((end,168.,terminal))
 need(abs(sum(b-a for a,b,s in out)-168)<1e-6,'interval partition')
 return out,len(invalid)

def state_at(c,t):
 for a,b,s in reversed(c):
  if a<=t and (t<b or t==168 and b==168):return s
 raise RuntimeError('no state at horizon')

def public_table(d,p,col='n'):
 d.loc[~d[col].between(1,9)].to_csv(p,index=False)

