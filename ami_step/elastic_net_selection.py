import csv, hashlib, importlib.util, json, os, shutil, subprocess, sys, traceback, platform

from pathlib import Path

from datetime import datetime

GRID=['K27_C5_L25','K27_C2_L25','K27_C15_L25','K27_C5_L75']

PARAMS=dict(zip(GRID,[(.05,.25),(.02,.25),(.15,.25),(.05,.75)]))

KEYS=('lo','hi','median','mean','scale','coef','intercept','classes')

def need(x,m):
    if not x: raise RuntimeError(m)

def selection(rr):
    sel=[];keep=[r for r in rr if int(r['clinical_n'])==27]
    need(len(keep)==24,'expected 24 fixed-panel score rows')
    for o in range(6):
        z=[r for r in keep if int(r['outer'])==o];need(len(z)==4 and set(r['configuration'] for r in z)==set(GRID),'grid mismatch')
        for r in z:
            c=r['configuration'];need((float(r['C']),float(r['l1_ratio']))==PARAMS[c] and r['scope']==('full_development_cv' if o==0 else 'outer_inner'),'configuration mismatch')
            v=float(r['mean_Brier']);need(0<=v<=1,'invalid score')
        a=min(z,key=lambda r:(float(r['mean_Brier']),GRID.index(r['configuration'])))
        sel.append(dict(outer=o,configuration=a['configuration'],C=float(a['C']),l1_ratio=float(a['l1_ratio']),mean_Brier=float(a['mean_Brier'])))
    return keep,sel

def evaluate(y,p,group,thresholds,calibration,B=1000):
    import numpy as np
    from sklearn.metrics import roc_auc_score,average_precision_score
    N=len(y);_,g=np.unique(group,return_inverse=True);G=int(g.max()+1);rng=np.random.default_rng(20261211)
    def measures(w):
        out=np.empty((7,4));nb=np.empty((7,len(thresholds)));n=w.sum()
        for d in range(7):
            yy=y[:,d];pp=p[:,d];obs=w@yy;est=w@pp
            if not 0<obs<n or est<=0:return None,None
            out[d]=[roc_auc_score(yy,pp,sample_weight=w),average_precision_score(yy,pp,sample_weight=w),w@((yy-pp)**2)/n,obs/est]
            for k,t in enumerate(thresholds):nb[d,k]=w@((pp>=t)*(yy-(1-yy)*t/(1-t)))/n
        return out,nb
    point,nb=measures(np.ones(N));need(point is not None,'invalid endpoint')
    bo=[];bn=[]
    for i in range(B):
        w=np.bincount(rng.integers(G,size=G),minlength=G)[g].astype(float);a,b=measures(w)
        if a is not None:bo.append(a);bn.append(b)
        if (i+1)%200==0:print('Bootstrap',i+1,'/',B,flush=True)
    need(len(bo)>=.95*B,'too many invalid bootstrap draws');bo=np.asarray(bo);bn=np.asarray(bn)
    def interval(v):return tuple(float(x) for x in np.quantile(v,[.025,.975]))
    met=[];ci=[];dca=[];cal=[];bins=[]
    for d in range(7):
        yy=y[:,d];pp=p[:,d];a,j,s=calibration(yy,pp)
        met.append(dict(model='MAIN27_EN',day=d+1,n=N,events=int(yy.sum()),AUROC=point[d,0],AUPRC=point[d,1],Brier=point[d,2],OE=point[d,3],mean_risk=float(pp.mean())))
        cal.append(dict(model='MAIN27_EN',day=d+1,calibration_in_large=a,joint_intercept=j,calibration_slope=s,OE=point[d,3]))
        for k,name in enumerate(('AUROC','AUPRC','Brier','OE')):
            lo,hi=interval(bo[:,d,k]);ci.append(dict(model='MAIN27_EN',day=d+1,metric=name,estimate=point[d,k],lower=lo,upper=hi,valid_draws=len(bo)))
        for k,t in enumerate(thresholds):
            lo,hi=interval(bn[:,d,k]);prev=float(yy.mean());dca.append(dict(model='MAIN27_EN',day=d+1,threshold=t,net_benefit=nb[d,k],lower=lo,upper=hi,treat_all=prev-(1-prev)*t/(1-t),treat_none=0,valid_draws=len(bo)))
        for j,ix in enumerate(np.array_split(np.argsort(pp,kind='stable'),10),1):bins.append(dict(model='MAIN27_EN',day=d+1,bin=j,n=len(ix),predicted=float(pp[ix].mean()),observed=float(yy[ix].mean())))
    lo,hi=interval(bo[:,:,2].mean(1));ci.append(dict(model='MAIN27_EN',day='mean_D1_D7',metric='Brier',estimate=float(point[:,2].mean()),lower=lo,upper=hi,valid_draws=len(bo)))
    return met,ci,dca,cal,bins,len(bo),G

