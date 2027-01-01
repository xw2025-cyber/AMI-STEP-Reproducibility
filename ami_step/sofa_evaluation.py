import csv

import hashlib

import importlib.util

import json

import shutil

import sys

import zipfile

from datetime import datetime

from pathlib import Path

import numpy as np

import pandas as pd

from sklearn.metrics import roc_auc_score, average_precision_score

BOOTSTRAPS = 1000

BOOT_SEED = 20261211

def ensure(condition, message):
    if not condition:
        raise RuntimeError(message)

def as_boolean(series):
    raw = series.astype(str).str.strip().str.lower()
    ensure(raw.isin(['true','false','t','f','1','0','yes','no']).all(),
           'Unexpected patient-level uncertainty boolean')
    return raw.isin(['true','t','1','yes']).to_numpy()

def rank_weighted(y, v, W):
    """Exact sample-weighted AUROC/AP, tie-aware, 40 bootstrap chunks."""
    order = np.argsort(-v, kind='mergesort')
    vals = v[order]
    ys = y[order].astype(float)
    st = np.r_[0, np.flatnonzero(vals[1:] != vals[:-1]) + 1]
    result = []
    for i in range(0,len(W),40):
        w = W[i:i+40, order].astype(float)
        positives = np.add.reduceat(w*ys, st, axis=1)
        negatives = np.add.reduceat(w*(1-ys), st, axis=1)
        pp = np.cumsum(positives,axis=1)
        nn = np.cumsum(negatives,axis=1)
        P,N = pp[:,-1],nn[:,-1]
        den=pp+nn
        auc=np.divide((positives*(N[:,None]-nn+0.5*negatives)).sum(axis=1),
                      P*N, out=np.full(len(P),np.nan), where=(P*N)>0)
        ap=np.divide((positives*np.divide(pp,den,out=np.zeros_like(pp),where=den>0)).sum(axis=1),
                     P,out=np.full(len(P),np.nan),where=P>0)
        ap[N<=0]=np.nan
        result.append(np.column_stack([auc,ap]))
    return np.vstack(result)

def bootstrap_ci(v):
    a=np.asarray(v, float)
    a=a[np.isfinite(a)]
    ensure(len(a)>=950, 'Fewer than 950 valid cluster bootstrap samples; do not report CI')
    q=np.quantile(a,[.025,.975])
    return float(q[0]),float(q[1]),int(len(a))

def bootstrap_weights(groups):
    u, inv = np.unique(np.asarray(groups).astype(str),return_inverse=True)
    ensure(len(u)>=2,'Only one hospital in evaluation scope')
    rng=np.random.default_rng(BOOT_SEED)
    draws=rng.multinomial(len(u),np.repeat(1/len(u),len(u)),size=BOOTSTRAPS)
    return draws[:,inv].astype(np.int16),len(u),sha_bytes(draws.astype(np.int16).tobytes())

def sha_bytes(blob):
    return hashlib.sha256(blob).hexdigest()

