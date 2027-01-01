import argparse, ast, csv, hashlib, importlib.util, json, os, shutil, sys, zipfile, subprocess

from pathlib import Path

from datetime import datetime

import traceback

import numpy as np

from threadpoolctl import threadpool_limits

EP=[0,6]; SEED=20261215; NG=256; NB=32; PAIRS=8; TOL=1e-10

def need(ok,msg):
    if not ok: raise RuntimeError(msg)

def same(a,b):
    return np.array_equal(a,b,equal_nan=True) if np.issubdtype(np.asarray(a).dtype,np.number) and np.issubdtype(np.asarray(b).dtype,np.number) else np.array_equal(a,b)

def err(a,b):
    need(np.shape(a)==np.shape(b),'Array dimensions differ')
    need(np.isfinite(a).all() and np.isfinite(b).all(),'Nonfinite attribution or risk')
    return float(np.max(np.abs(a-b)))

def check(a,b,label,tol=TOL):
    e=err(a,b);need(e<=tol,f'{label} mismatch: {e:.12g}');return e

def risk(p,n):
    p=np.asarray(p,float)
    need(p.shape==(n,7) and np.isfinite(p).all() and (p>=-1e-12).all() and (p<=1+1e-12).all() and (np.diff(p,axis=1)>=-1e-12).all(),'Invalid cumulative risk')
    return p

def aggregate(model,features,phi,half_diff,ref):
    # Exactly 256 original randomly selected rows, excluding 3 illustrative examples.
    by={(int(r['day']),r.get('variable') or r.get('feature')):r for r in ref}
    need(len(by)==2*len(features),'Original global endpoint table not complete')
    out=[];max_abs=0.;max_signed=0.
    for d in range(7):
        a=np.abs(phi[:NG,:,d]).mean(0);s=phi[:NG,:,d].mean(0);h=np.abs(half_diff[:NG,:,d]).mean(0)
        order=np.argsort(-a);rank=np.argsort(order)+1
        for j in order:
            f=features[j];ma=float(a[j]);ms=float(s[j]);half=float(h[j]);r=int(rank[j])
            if d in EP:
                refrow=by[(d+1,f)]
                max_abs=max(max_abs,abs(ma-float(refrow['mean_abs_shap'])))
                max_signed=max(max_signed,abs(ms-float(refrow['mean_shap'])))
                need(abs(ma-float(refrow['mean_abs_shap']))<=TOL and abs(ms-float(refrow['mean_shap']))<=TOL,'Original global SHAP mismatch '+model+' '+f)
                if refrow.get('rank'):need(r==int(refrow['rank']),'Original rank mismatch')
                if refrow.get('mean_absolute_half_difference'):
                    need(abs(half-float(refrow['mean_absolute_half_difference']))<=TOL,'Original half difference mismatch')
                    half=float(refrow['mean_absolute_half_difference'])
                # Store exactly the original CSV's numeric text, not the re-evaluated endpoint.
                ma=refrow['mean_abs_shap'];ms=refrow['mean_shap']
            out.append(dict(model=model,day=d+1,feature=f,mean_abs_shap=ma,mean_shap=ms,rank=r,n_explained=NG,mean_absolute_half_difference=half))
    return out,dict(endpoint_global_rows=len(by),max_global_mean_abs_error=max_abs,max_global_mean_signed_error=max_signed)

