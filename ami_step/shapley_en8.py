from pathlib import Path

from datetime import datetime, timezone

import argparse, csv, hashlib, importlib.util, json, shutil, subprocess, sys, traceback, zipfile, threading, urllib.request

import numpy as np,pandas as pd

from sklearn.metrics import roc_curve,precision_recall_curve,roc_auc_score,average_precision_score

def shap_paths(fn,bg,row,rng,pairs):
 # Each raw feature and its missingness indicator enter together through fn.
 d=len(row);per=[];paths=[];starts=[];groups=[]
 for j,b in enumerate(bg):
  for k in range(pairs):
   order=rng.permutation(d)
   for o in (order,order[::-1]):
    z=np.repeat(b[None,:],d+1,axis=0)
    for l,f in enumerate(o):z[l+1:,f]=row[f]
    paths.append(z);per.append(o);groups.append(k>=pairs//2)
 pred=fn(np.concatenate(paths)).reshape(len(paths),d+1,-1);v=np.diff(pred,axis=1);ret=np.zeros_like(v)
 for j,o in enumerate(per):ret[j,o]=v[j]
 group=np.asarray(groups,bool);return ret.mean(0),ret[~group].mean(0)-ret[group].mean(0)

