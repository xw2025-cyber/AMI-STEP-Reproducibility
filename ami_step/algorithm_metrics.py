from __future__ import annotations

import argparse,csv,datetime,hashlib,json,math,os,re,sys,zipfile,subprocess

from collections import defaultdict

from pathlib import Path

import numpy as np

import pandas as pd

from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss

from scipy.special import expit, logit

from scipy.optimize import minimize,brentq

THRESHOLD=0.05

def calibration(y,p):
 q=np.clip(p,1e-12,1-1e-12)
 x=logit(q)
 if np.unique(y).size<2 or np.std(x)<1e-10:return (math.nan,math.nan)
 # Calibration-in-the-large: logistic intercept with the original logit risk as offset (slope fixed at 1).
 ci=brentq(lambda a:np.sum(expit(a+x)-y),-50,50)
 def loss(b):
  z=b[0]+b[1]*x
  return np.logaddexp(0,z).sum()-np.dot(y,z)
 def grad(b):
  z=b[0]+b[1]*x
  d=expit(z)-y
  return np.array([d.sum(),np.dot(d,x)])
 r=minimize(loss,[0,1],jac=grad,method='BFGS',options={'gtol':1e-5,'maxiter':150})
 return float(ci),float(r.x[1]) if np.all(np.isfinite(r.x)) else math.nan

def metrics(y,p):
 if len(np.unique(y))!=2:return None
 ci,cs=calibration(y,p)
 return {'AUROC':roc_auc_score(y,p),'AP':average_precision_score(y,p),
   'Brier':brier_score_loss(y,p),'OE':y.sum()/p.sum() if p.sum()>0 else math.nan,
   'calibration_in_the_large':ci,'calibration_slope':cs,
   'net_benefit_5pct':np.mean((p>=THRESHOLD)*y)-THRESHOLD/(1-THRESHOLD)*np.mean((p>=THRESHOLD)*(1-y))}

