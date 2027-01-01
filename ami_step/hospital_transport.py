import argparse,csv,hashlib,importlib.util,io,json,math,shutil,subprocess,sys,zipfile

from datetime import datetime

from pathlib import Path

import numpy as np

def need(ok,msg):
 if not ok:raise ValueError(msg)

def ci(x):
 x=np.asarray(x,float);x=x[np.isfinite(x)];return (float(np.quantile(x,.025)),float(np.quantile(x,.975)),len(x)) if len(x) else ('','',0)

class Ranked:
 def __init__(self,y,p):
  self.y=np.asarray(y,float);self.p=np.asarray(p,float);self.k=np.searchsorted(np.unique(p),p);self.K=int(self.k.max())+1
 def metrics(self,w):
  y,p=self.y,self.p;pos=np.bincount(self.k,w*y,minlength=self.K);neg=np.bincount(self.k,w*(1-y),minlength=self.K);P,N=pos.sum(),neg.sum();den=P+N;pred=np.dot(w,p)
  if not(P>0 and N>0 and pred>0):return np.full(4,np.nan)
  auc=np.dot(pos,np.cumsum(neg)-.5*neg)/(P*N);tp=np.cumsum(pos[::-1]);fp=np.cumsum(neg[::-1]);precision=np.divide(tp,tp+fp,out=np.zeros_like(tp),where=tp+fp>0);ap=np.dot(pos[::-1],precision)/P
  return np.array([auc,ap,np.dot(w,(p-y)**2)/den,P/pred])

NAMES=('auroc','auprc','brier','oe')

def decomposition(y,p,g):
 y=np.asarray(y);p=np.asarray(p);g=np.asarray(g);P=int(y.sum());N=len(y)-P;allpairs=P*N;allwin=Ranked(y,p).metrics(np.ones(len(y)))[0]*allpairs;within=win=0.;eligible=events=0
 for site in np.unique(g):
  mask=g==site;yy=y[mask];nn=int(yy.sum())*(len(yy)-int(yy.sum()))
  if nn:
   within+=nn;win+=Ranked(yy,p[mask]).metrics(np.ones(len(yy)))[0]*nn;eligible+=1;events+=int(yy.sum())
 return dict(centers_evaluable=eligible,events_in_evaluable=events,within_pair_fraction=within/allpairs if allpairs else '',within_auc=win/within if within else '',cross_auc=(allwin-win)/(allpairs-within) if allpairs>within else '',pooled_auc=allwin/allpairs if allpairs else '')

