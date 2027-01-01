import os, sys, csv, json, hashlib, shutil, subprocess, traceback, platform, itertools, re

from pathlib import Path

from datetime import datetime

import importlib.util

OLD_ORDER=['K27_C5_L25','K27_C2_L25','K27_C15_L25','K27_C5_L75','RF_leaf20','RF_leaf50','HGB_leaf7','HGB_leaf15']

SEED=20261214

NEW={
 'XGB_depth2':dict(kind='XGB',max_depth=2,n_estimators=150,learning_rate=.05,min_child_weight=10,reg_lambda=10.,subsample=.85,colsample_bytree=.85),
 'XGB_depth3':dict(kind='XGB',max_depth=3,n_estimators=150,learning_rate=.05,min_child_weight=10,reg_lambda=5.,subsample=.85,colsample_bytree=.85),
 'LGB_leaf7':dict(kind='LGB',num_leaves=7,max_depth=3,n_estimators=150,learning_rate=.05,min_child_samples=60,reg_lambda=10.,colsample_bytree=.85),
 'LGB_leaf15':dict(kind='LGB',num_leaves=15,max_depth=4,n_estimators=150,learning_rate=.05,min_child_samples=40,reg_lambda=5.,colsample_bytree=.85),
 'CAT_depth3':dict(kind='CAT',depth=3,iterations=150,learning_rate=.05,l2_leaf_reg=10.),
 'CAT_depth4':dict(kind='CAT',depth=4,iterations=150,learning_rate=.05,l2_leaf_reg=5.),
 'MLP_16':dict(kind='MLP',hidden_layer_sizes=[16],alpha=.1,max_iter=100),
 'MLP_32_16':dict(kind='MLP',hidden_layer_sizes=[32,16],alpha=.1,max_iter=150)}

ORDER=OLD_ORDER+list(NEW)

FAMILIES={'MAIN27_EN':OLD_ORDER[:4],'RF':OLD_ORDER[4:6],'HGB':OLD_ORDER[6:8],**{f:[k for k in NEW if k.startswith(f+'_')] for f in ('XGB','LGB','CAT','MLP')}}

def need(v,msg):
    if not v: raise RuntimeError(msg)

def choose(sc,allowed):
    need(all(k in sc and __import__('math').isfinite(sc[k]) for k in allowed),'incomplete or invalid score grid')
    return min(allowed,key=lambda k:(sc[k],ORDER.index(k)))

def fit_new(X,t,s,c,preprocess,transform,period):
    import numpy as np
    from sklearn.neural_network import MLPClassifier
    import warnings
    from sklearn.exceptions import ConvergenceWarning
    p=preprocess(X);z,y=period(transform(X,p),t,s);need(set(y)=={0,1,3},'hazard training classes absent')
    y=np.where(y==3,2,y).astype(int);params=dict(NEW[c]);kind=params.pop('kind')
    if kind=='XGB':
        from xgboost import XGBClassifier
        m=XGBClassifier(**params,objective='multi:softprob',num_class=3,eval_metric='mlogloss',tree_method='hist',random_state=SEED,n_jobs=1,verbosity=0)
    elif kind=='LGB':
        from lightgbm import LGBMClassifier
        m=LGBMClassifier(**params,objective='multiclass',num_class=3,random_state=SEED,n_jobs=1,verbosity=-1,deterministic=True,force_col_wise=True)
    elif kind=='CAT':
        from catboost import CatBoostClassifier
        m=CatBoostClassifier(**params,loss_function='MultiClass',classes_count=3,random_seed=SEED,thread_count=1,allow_writing_files=False,verbose=False,task_type='CPU')
    elif kind=='MLP':
        params['hidden_layer_sizes']=tuple(params['hidden_layer_sizes'])
        m=MLPClassifier(**params,activation='relu',solver='adam',learning_rate_init=.001,batch_size=128,early_stopping=False,random_state=SEED,tol=0.,n_iter_no_change=1000)
    else:raise RuntimeError('unknown configuration')
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always',ConvergenceWarning);m.fit(z,y)
    need(list(m.classes_)==[0,1,2],'new estimator class order invalid')
    diag={'fixed_iteration_limit_warning':any(issubclass(a.category,ConvergenceWarning) for a in w),'n_iter':int(getattr(m,'n_iter_',0) or 0)}
    if kind=='MLP':need(np.isfinite(m.loss_) and all(np.isfinite(v).all() for v in m.coefs_),'MLP nonfinite parameters')
    return {'preprocess':p,'estimator':m,'configuration':c,'class_mapping':{'none':0,'death':1,'alive_discharge':2},'fit_diagnostic':diag}

def predict_new(X,obj,transform):
    import numpy as np
    z=transform(X,obj['preprocess']);m=obj['estimator'];need(list(m.classes_)==[0,1,2],'predict classes');need(obj['class_mapping']=={'none':0,'death':1,'alive_discharge':2},'class mapping')
    S=np.ones(len(z));F=np.zeros(len(z));D=np.zeros(len(z));out=[]
    for d in range(7):
        a=np.column_stack((z,np.tile(np.eye(7)[d,1:],(len(z),1))))
        if obj['configuration'].startswith('LGB_'):h=m.booster_.predict(a,num_threads=1)
        else:h=m.predict_proba(a)
        h=np.asarray(h,dtype=float);need(h.shape==(len(z),3) and np.isfinite(h).all() and (h>=-1e-10).all() and np.allclose(h.sum(1),1,atol=2e-6),'invalid conditional probabilities')
        # Float32 probability summation roundoff only, not calibration or post-hoc correction.
        h=h/h.sum(1,keepdims=True);F+=S*h[:,1];D+=S*h[:,2];S*=h[:,0];need(np.allclose(F+D+S,1,atol=1e-9),'probability conservation');out.append(F.copy())
    return np.column_stack(out)

def metric_arrays(y,pred,groups,thresholds,B=1000):
    """Shared cluster resamples. Weighted rank AUC and noninterpolated AP with exact tie grouping."""
    import numpy as np
    names=list(pred);N=len(y);_,gi=np.unique(groups,return_inverse=True);G=int(gi.max()+1)
    cache=[];t=np.asarray(thresholds)
    for name in names:
        p=pred[name];ds=[]
        for d in range(7):
            q=p[:,d];a=y[:,d];ix=np.argsort(q,kind='stable');v=q[ix];start=np.r_[0,np.flatnonzero(np.diff(v)!=0)+1]
            ds.append((ix,start,a[ix],q,(q-a)**2,(q[:,None]>=t)*(a[:,None]-(1-a[:,None])*t/(1-t))))
        cache.append(ds)
    def calc(w):
        n=w.sum();events=w@y
        if np.any(events<=0) or np.any(events>=n):return None
        vals=np.empty((len(names),7,4));nb=np.empty((len(names),7,len(t)))
        for j,ds in enumerate(cache):
            for d,(ix,start,a,q,loss,net) in enumerate(ds):
                ww=w[ix];pos=np.add.reduceat(ww*a,start);neg=np.add.reduceat(ww*(1-a),start);P=events[d];Q=n-P
                auc=np.dot(pos,np.cumsum(neg)-.5*neg)/(P*Q)
                cp=np.cumsum(pos[::-1]);ct=np.cumsum((pos+neg)[::-1]);prec=np.divide(cp,ct,out=np.zeros_like(cp),where=ct>0);ap=np.dot(pos[::-1],prec)/P
                est=w@q;need(est>0,'zero mean predicted risk')
                vals[j,d]=[auc,ap,w@loss/n,P/est];nb[j,d]=w@net/n
        return vals,nb
    point,net=calc(np.ones(N));bv=[];bn=[];rng=np.random.default_rng(20261211)
    for i in range(B):
        w=np.bincount(rng.integers(G,size=G),minlength=G)[gi].astype(float);res=calc(w)
        if res is not None:bv.append(res[0]);bn.append(res[1])
        if (i+1)%200==0:print('Paired group bootstrap',i+1,'/',B,flush=True)
    need(len(bv)>=.95*B,'too many invalid draws');return names,point,net,np.asarray(bv),np.asarray(bn),G

