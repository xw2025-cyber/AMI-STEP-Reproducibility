import argparse,csv,hashlib,importlib.util,json,os,re,shutil,tempfile,traceback

from pathlib import Path

from datetime import datetime,timezone

import numpy as np

import pandas as pd

from sklearn.metrics import roc_auc_score,average_precision_score

from scipy.special import expit,logit

from scipy.optimize import brentq

def need(v,msg):
    if not v: raise RuntimeError(msg)

def assemble_y(t,s):return ((s[:,None]==1)&(t[:,None]<=24*np.arange(1,8)+1e-7)).astype(int)

def point(y,p):
    return dict(AUROC=float(roc_auc_score(y,p)),AUPRC=float(average_precision_score(y,p)),Brier=float(np.mean((y-p)**2)),OE=float(y.mean()/p.mean()),predicted=float(p.mean()),deaths=int(y.sum()),n=len(y))

from scipy.special import softmax

from scipy.optimize import brentq, minimize

from sklearn.model_selection import GroupKFold

QUOTAS=(.05,.10,.15,.20,.30)

SEED=20261211

B=1000

def verify_prob(p,n):
    need(p.shape==(n,7) and np.isfinite(p).all() and ((p>=0)&(p<=1)).all() and (np.diff(p,axis=1)>=-1e-10).all(),'bad cumulative probability')

def bootweights(g,B=B,seed=SEED):
    u,i=np.unique(g,return_inverse=True);rng=np.random.default_rng(seed);return i,rng.multinomial(len(u),np.ones(len(u))/len(u),size=B),u

def ratio_ci(num,den,W):
    a=W@num;b=W@den;v=np.divide(a,b,out=np.full(len(a),np.nan),where=b>0);v=v[np.isfinite(v)];return [float(x) for x in np.quantile(v,[.025,.975])] if len(v)>=.95*len(W) else [None,None]

def capacity(y,p,rid,g,cutoffs,cohort,B=B):
    i,W,u=bootweights(g,B);N=len(y);G=len(u);out=[];ids0=np.asarray(rid,str)
    for j in range(7):
        yy=y[:,j];rank=np.lexsort((ids0,-p[:,j]));ev=np.bincount(i,weights=yy,minlength=G);tot=np.bincount(i,minlength=G)
        for k,q in enumerate(QUOTAS):
            for policy in ['rank_quota','MIMIC_OOF_cutoff']:
                threshold=float(cutoffs[j,k]);sel=np.zeros(N,bool)
                if policy=='rank_quota':sel[rank[:int(np.ceil(q*N))]]=True
                else:sel=p[:,j]>=threshold
                a=np.bincount(i,weights=sel,minlength=G);b=np.bincount(i,weights=sel*yy,minlength=G);tp=int(b.sum());n=int(a.sum());e=int(ev.sum());cl,ch=ratio_ci(b,ev,W);pl,ph=ratio_ci(b,a,W);wl,wh=ratio_ci(a,tot,W)
                out.append(dict(cohort=cohort,day=j+1,policy=policy,nominal_quota=q,threshold=threshold if policy!='rank_quota' else None,n=N,events=e,review_n=n,review_fraction=n/N,captured=tp,missed=e-tp,capture=tp/e if e else None,capture_lo=cl,capture_hi=ch,PPV=tp/n if n else None,PPV_lo=pl,PPV_hi=ph,workload_lo=wl,workload_hi=wh,review_per_captured=n/tp if tp else None))
    return out

def phase_profiles(y,p,X,names):
    out=[];events=[('death_by48h',y[:,1]==1),('death_48h_to7d',(y[:,6]-y[:,1])==1),('no_death_by7d',y[:,6]==0)]
    for lab,mask in events:
        if not mask.any():continue
        for j,v in enumerate(names):
            z=X[mask,j];valid=z[np.isfinite(z)];out.append(dict(group=lab,n=int(mask.sum()),variable=v,nonmissing=len(valid),missing_fraction=float(np.isnan(z).mean()),median=float(np.median(valid)) if len(valid) else None,q25=float(np.quantile(valid,.25)) if len(valid) else None,q75=float(np.quantile(valid,.75)) if len(valid) else None,predicted_early_risk=float(p[mask,1].mean()),predicted_late_increment=float((p[mask,6]-p[mask,1]).mean())))
    return out

def fixed_risk_groups(y,p):
    out=[]
    for j in range(7):
        for label,mask in [('low_lt1pct',p[:,j]<.01),('middle_1_to_lt5pct',(p[:,j]>=.01)&(p[:,j]<.05)),('high_ge5pct',p[:,j]>=.05)]:
            n=int(mask.sum());d=int(y[mask,j].sum());out.append(dict(day=j+1,group=label,n=n,deaths=d,observed=d/n if n else None,mean_prediction=float(p[mask,j].mean()) if n else None,cohort_fraction=n/len(y),event_capture=d/int(y[:,j].sum()) if y[:,j].sum() else None))
    return out

def hospital_rows(y,p,X,names,g,B=B):
    i,W,u=bootweights(g,B);out=[];summary=[];G=len(u);age=X[:,names.index('age')];sex=X[:,names.index('female')];cr=X[:,names.index('creatinine_last72h')];n=np.bincount(i,minlength=G)
    for j in range(7):
        aa=[];pairs=[]
        for k,h in enumerate(u):
            ix=i==k;yy=y[ix,j];pp=p[ix,j];e=int(yy.sum());nn=int(ix.sum());a=float(roc_auc_score(yy,pp)) if 0<e<nn else np.nan;aa.append(0 if not np.isfinite(a) else a);pairs.append(e*(nn-e));exp=float(pp.sum());var=float(np.sum(pp*(1-pp)));out.append(dict(hospital=str(h),day=j+1,n=nn,events=e,expected=exp,OE=e/exp if exp else None,AUROC=a if np.isfinite(a) else None,Brier=float(np.mean((yy-pp)**2)),standardized_residual=(e-exp)/np.sqrt(var) if var>0 else None,age_mean=float(np.nanmean(age[ix])) if np.isfinite(age[ix]).any() else None,female_fraction=float(np.nanmean(sex[ix])) if np.isfinite(sex[ix]).any() else None,creatinine_median=float(np.nanmedian(cr[ix])) if np.isfinite(cr[ix]).any() else None,mean_missing=float(np.isnan(X[ix]).mean())))
        pairs=np.asarray(pairs);aa=np.asarray(aa);cl,ch=ratio_ci(aa*pairs,pairs,W);summary.append(dict(day=j+1,group='within_hospital_pair_weighted',hospitals=int((pairs>0).sum()),n=len(y),events=int(y[:,j].sum()),AUROC=float(aa@pairs/pairs.sum()) if pairs.sum() else None,AUROC_lo=cl,AUROC_hi=ch))
        for label,mask in [('<20',n<20),('20-49',(n>=20)&(n<50)),('>=50',n>=50)]:
            ix=mask[i];yy=y[ix,j];pp=p[ix,j];e=int(yy.sum());nn=len(yy)
            if not nn:continue
            exp=float(pp.sum());summary.append(dict(day=j+1,group=label,hospitals=int(mask.sum()),n=nn,events=e,AUROC=float(roc_auc_score(yy,pp)) if 0<e<nn else None,OE=e/exp if exp else None,Brier=float(np.mean((yy-pp)**2)),age_mean=float(np.nanmean(age[ix])) if np.isfinite(age[ix]).any() else None,female_fraction=float(np.nanmean(sex[ix])) if np.isfinite(sex[ix]).any() else None,creatinine_median=float(np.nanmedian(cr[ix])) if np.isfinite(cr[ix]).any() else None,mean_missing=float(np.isnan(X[ix]).mean())))
    return out,summary

def subgroups(y,p,X,names,g,B=B):
    out=[];age=X[:,names.index('age')];sex=X[:,names.index('female')];cr=X[:,names.index('creatinine_last72h')];i,W,u=bootweights(g,B);G=len(u)
    for lab,mask in [('age_lt65',age<65),('age_ge65',age>=65),('female',sex==1),('male',sex==0),('creatinine_lt1.5',cr<1.5),('creatinine_ge1.5',cr>=1.5),('creatinine_missing',~np.isfinite(cr))]:
        if not mask.any():continue
        for j in (0,2,6):
            yy=y[mask,j];pp=p[mask,j];ii=i[mask];e=int(yy.sum());n=len(yy);row=dict(group=lab,day=j+1,n=n,events=e,observed=e/n,predicted=float(pp.mean()),OE=e/pp.sum() if pp.sum()>0 else None,Brier=float(np.mean((yy-pp)**2)),AUROC=float(roc_auc_score(yy,pp)) if 0<e<n else None,AUPRC=float(average_precision_score(yy,pp)) if 0<e<n else None,CI_status='small_event_count')
            if min(e,n-e)>=10:
                num=np.bincount(ii,weights=yy,minlength=G);den=np.bincount(ii,weights=pp,minlength=G);row['OE_lo'],row['OE_hi']=ratio_ci(num,den,W);a=[]
                for w in W:
                    ww=w[ii];v=ww@yy
                    if 0<v<ww.sum():a.append(roc_auc_score(yy,pp,sample_weight=ww))
                if len(a)>=.95*B:row['AUROC_lo'],row['AUROC_hi']=map(float,np.quantile(a,[.025,.975]));row['CI_status']='fixed_prediction_cluster_CI'
            out.append(row)
    return out

def adaptation(y,p,g,B=B):
    x=logit(np.clip(p,1e-12,1-1e-12));q=np.full_like(p,np.nan);folds=[]
    for k,(tr,te) in enumerate(GroupKFold(n_splits=5).split(x,groups=g),1):
        need(not set(g[tr])&set(g[te]),'hospital leakage');b=brentq(lambda z:float((expit(x[tr]+z)-y[tr]).sum()),-50,50);q[te]=expit(x[te]+b);folds.append(dict(fold=k,training_hospitals=len(set(g[tr])),held_hospitals=len(set(g[te])),training_n=len(tr),held_n=len(te),common_logit_intercept=float(b)))
    verify_prob(q,len(y));i,W,u=bootweights(g,B);G=len(u);n=np.bincount(i,minlength=G);rr=[]
    for j in range(7):
        for lab,pp in [('direct',p),('hospital_held_out_update',q)]:rr.append(dict(day=j+1,model=lab,**point(y[:,j],pp[:,j])))
    delta=np.mean((y-q)**2-(y-p)**2,axis=1);lo,hi=ratio_ci(np.bincount(i,weights=delta,minlength=G),n,W);return q,folds,rr,dict(delta_mean_Brier=float(delta.mean()),lower=lo,upper=hi,uncertainty='conditional on fold-out predictions; not full updating-process CI')

def smooth_cal(y,p,g,B=B):
    # Fixed 3-knot restricted cubic spline on logit(p), fit diagnostic only.
    i,W,u=bootweights(g,B);out=[]
    for j in range(7):
        x=logit(np.clip(p[:,j],1e-10,1-1e-10));kn=np.quantile(x,[.1,.5,.9]);grid=np.quantile(x,np.linspace(.02,.98,30));a,b,c=kn
        if min(b-a,c-b)<1e-6:continue
        def basis(x):
            z=(np.maximum(x-a,0)**3-np.maximum(x-b,0)**3*(c-a)/(c-b)+np.maximum(x-c,0)**3*(b-a)/(c-b))/(c-a)**2
            return np.column_stack([np.ones(len(x)),x,z])
        A=basis(x);T=basis(grid);yy=y[:,j]
        def fit(w):
            if not 0<w@yy<w.sum():return None
            beta=np.array([0.,1.,0.]);
            for _ in range(35):
                f=expit(A@beta);grad=A.T@(w*(f-yy));H=A.T@((w*f*(1-f))[:,None]*A)
                try:step=np.linalg.solve(H+1e-9*np.eye(3),grad)
                except np.linalg.LinAlgError:return None
                beta-=step/max(1,np.max(np.abs(step))/3)
                if np.max(np.abs(grad))<1e-6:return expit(T@beta)
                if np.max(np.abs(beta))>100:return None
            return None
        v=fit(np.ones(len(x)));draw=[z for w in W if (z:=fit(w[i])) is not None];lo,hi=np.quantile(draw,[.025,.975],axis=0) if len(draw)>=.95*B else (np.full(len(grid),np.nan),np.full(len(grid),np.nan))
        for k,z in enumerate(grid):out.append(dict(day=j+1,predicted=float(expit(z)),observed_smooth=float(v[k]) if v is not None else None,lower=float(lo[k]) if np.isfinite(lo[k]) else None,upper=float(hi[k]) if np.isfinite(hi[k]) else None,valid_draws=len(draw)))
    return out

