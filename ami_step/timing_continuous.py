import argparse, hashlib, json, importlib.util, shutil, subprocess

from pathlib import Path

from datetime import datetime

import numpy as np

import pandas as pd

from scipy.special import expit

from scipy.optimize import minimize

from sklearn.metrics import roc_auc_score

from threadpoolctl import threadpool_limits

B=1000; SEED=20261217; EPS=1e-12

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

def probs(p,y):
    p=np.asarray(p,float); y=np.asarray(y); n=len(y)
    need(p.shape==(n,7) and y.shape==(n,7) and np.isfinite(p).all() and ((p>=0)&(p<=1)).all() and (np.diff(p,axis=1)>=-1e-12).all(),'invalid CIF')
    need(np.isin(y,[0,1]).all() and (np.diff(y,axis=1)>=0).all(),'invalid outcome')
    r=p[:,6];need((r>0).all(),'zero D7: original plan defines Q48 as undefined; halt without exclusions')
    need((p[:,1]<=r+1e-12).all(),'D2>D7'); q=p[:,1]/r;need(np.isfinite(q).all() and (q>=0).all() and (q<=1+1e-10).all(),'invalid ratio');q=np.minimum(q,1.)
    death=y[:,6].astype(bool);early=y[:,1].astype(bool);need(early.any() and (death&~early).any(),'both timing outcomes required')
    return r,q,death,early,{'n':n,'zero_D7':0,'D7_below_1e_12':int((r<EPS).sum()),'min_D7':float(r.min()),'max_D7':float(r.max()),'monotone_CIF':True,'D2_D7_bounds':True,'max_D2_reconstruction_error':float(np.max(np.abs(r*q-p[:,1])))}

def logit_r(r):
    t=np.clip(r,EPS,1-EPS);return np.log(t)-np.log1p(-t)

def fit_ref(r,d,e):
    # Fixed ordinary logistic MLE on logit(D7), with intercept, among MIMIC D7 deaths only.
    X=np.column_stack((np.ones(d.sum()),logit_r(r[d])));y=e[d].astype(float)
    def obj(b):
        z=X@b;return float(np.sum(np.logaddexp(0,z)-y*z))
    def grad(b):return X.T@(expit(X@b)-y)
    def hess(b):
        p=expit(X@b);return X.T@((p*(1-p))[:,None]*X)
    need(np.linalg.matrix_rank(X)==2,'reference design degenerate');b0=np.array([np.log(y.mean()/(1-y.mean())),0.]);res=minimize(obj,b0,jac=grad,hess=hess,method='trust-exact',options={'gtol':1e-9,'maxiter':500});b=res.x
    g=float(np.max(np.abs(grad(b))));need(np.isfinite(b).all() and g<1e-6 and np.linalg.eigvalsh(hess(b)).min()>1e-8,'reference MLE not adequately identified/converged; no alternative fit')
    return {'intercept':float(b[0]),'slope_logit_D7':float(b[1]),'n_D7_deaths':int(d.sum()),'n_early_deaths':int(e.sum()),'max_abs_score':g,'iterations':int(res.nit)}

def refpred(r,f):return expit(f['intercept']+f['slope_logit_D7']*logit_r(r))

def losses(r,q,d,e):
    a=(e-q)**2;truth=np.column_stack((e,d&~e,~d)).astype(float);p=np.column_stack((r*q,r*(1-q),1-r));need(np.allclose(p.sum(1),1,atol=1e-12,rtol=0),'category probability sum');return a,((truth-p)**2).sum(1)

def evaluate(p,y,g,ref,strata,dataset,model):
    r,q,d,e,check=probs(p,y);v=refpred(r,ref);s=np.asarray(strata['conditional_early_ref'])[np.searchsorted(strata['cuts'],r,side='right')];a,A=losses(r,q,d,e);b,Bb=losses(r,v,d,e);c,C=losses(r,s,d,e)
    # Only new comparison uses bootstrap; retain old primary from original archive.
    names=['conditional_Brier_delta_vs_continuous_D7','multicategory_Brier_delta_vs_continuous_D7','conditional_Brier_continuous_D7','multicategory_Brier_continuous_D7','predicted_early_share_continuous_D7_among_D7_deaths','conditional_Brier_delta_continuous_minus_strata','multicategory_Brier_delta_continuous_minus_strata']
    G,gi=np.unique(g,return_inverse=True);weights=np.random.default_rng(SEED).multinomial(len(G),np.ones(len(G))/len(G),size=B)
    def agg(w):
        wd=w*d;den=wd.sum()
        if den==0:return np.full(len(names),np.nan)
        return np.array([wd@(a-b)/den,w@(A-Bb)/w.sum(),wd@b/den,w@Bb/w.sum(),wd@v/den,wd@(b-c)/den,w@(Bb-C)/w.sum()])
    est=agg(np.ones(len(y)));draw=np.array([agg(w[gi]) for w in weights]);rows=[]
    for j,n in enumerate(names):
        x=draw[:,j];x=x[np.isfinite(x)];need(len(x)>0,'no valid draw');lo,hi=np.quantile(x,[.025,.975]);rows.append(dict(dataset=dataset,model=model,metric=n,estimate=float(est[j]),lower=float(lo),upper=float(hi),valid_draws=len(x)))
    for n,x in [('conditional_AUROC_continuous_D7',roc_auc_score(e[d],v[d])),('conditional_Brier_original_Q48',a[d].mean()),('multicategory_Brier_original_Q48',A.mean()),('conditional_Brier_strata',c[d].mean()),('multicategory_Brier_strata',C.mean())]:rows.append(dict(dataset=dataset,model=model,metric=n,estimate=float(x),lower=np.nan,upper=np.nan,valid_draws=0))
    return rows,check

