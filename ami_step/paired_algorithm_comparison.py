from __future__ import annotations

import argparse,csv,hashlib,json,os,re,sys,traceback,zipfile,subprocess

from pathlib import Path

from datetime import datetime

import numpy as np

import pandas as pd

from sklearn.metrics import roc_auc_score,average_precision_score

FAMILIES=('EN27','HGB','LGB','XGB','MLP','CAT','RF')

SEED_EXTERNAL=20261222

SEED_INTERNAL=20261223

B=1000

METRICS=('AUROC','AP','Brier','net_benefit_5pct')

def need(x,msg):
 if not x:raise RuntimeError(msg)

def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for a in iter(lambda:f.read(2**20),b''):h.update(a)
 return h.hexdigest()

def js(p,x):Path(p).write_text(json.dumps(x,indent=2,allow_nan=False,ensure_ascii=False)+'\n')

def cs(p,rows):
 need(len(rows)>0,'No result rows for '+str(p))
 with Path(p).open('w',newline='') as f:
  w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)

def risk(p,n,label):
 need(p.shape==(n,7) and np.isfinite(p).all() and ((p>=0)&(p<=1)).all() and (np.diff(p,axis=1)>=-1e-10).all(),label+' must be an unchanged D1-D7 cumulative probability vector')

def y_from(t,s):return ((s[:,None]==1)&(t[:,None]<=24*np.arange(1,8)+1e-7)).astype(np.uint8)

def base_point(y,p):
 return {'AUROC':float(roc_auc_score(y,p)),'AP':float(average_precision_score(y,p)),
  'Brier':float(np.mean((p-y)**2)),'net_benefit_5pct':float(np.mean((p>=.05)*y)-.05/.95*np.mean((p>=.05)*(1-y)))}

class MetricCache:
 def __init__(self,y,p):
  self.y=np.asarray(y,float);self.p=np.asarray(p,float);self.err=(self.y-self.p)**2;self.sel=self.p>=.05
  self.up=np.argsort(self.p,kind='mergesort');self.down=self.up[::-1]
  self.ast=np.r_[0,1+np.flatnonzero(np.diff(self.p[self.up]))]
  self.dst=np.r_[0,1+np.flatnonzero(np.diff(self.p[self.down]))]
 def calc(self,w):
  n=float(w.sum());pos=float(w@self.y);neg=n-pos
  b=float(w@self.err)/n;nb=float((w@np.asarray(self.sel*self.y,float))-.05/.95*(w@np.asarray(self.sel*(1-self.y),float)))/n
  if pos==0 or neg==0:return np.array([np.nan,np.nan,b,nb])
  wp=np.add.reduceat(w[self.up]*self.y[self.up],self.ast)
  wn=np.add.reduceat(w[self.up]*(1-self.y[self.up]),self.ast)
  auc=float(np.dot(wp,np.cumsum(wn)-wn+.5*wn)/(pos*neg))
  dp=np.add.reduceat(w[self.down]*self.y[self.down],self.dst)
  dw=np.add.reduceat(w[self.down],self.dst)
  cp=np.cumsum(dp);cw=np.cumsum(dw)
  precision=np.divide(cp,cw,out=np.zeros_like(cp),where=cw>0)
  ap=float(np.dot(dp/pos,precision))
  return np.array([auc,ap,b,nb])

def weights(groups,B,seed):
 u,gi=np.unique(groups.astype(str),return_inverse=True);rng=np.random.default_rng(seed)
 counts=np.empty((B,len(u)),dtype=np.uint16)
 for j in range(B):counts[j]=np.bincount(rng.choice(len(u),len(u),replace=True),minlength=len(u))
 return counts,gi,len(u)

def interval(v,adjust=1):
 good=v[np.isfinite(v)]
 return (float(np.quantile(good,.025/adjust,method='linear')),float(np.quantile(good,1-.025/adjust,method='linear')),len(good)) if len(good)>=950 else (np.nan,np.nan,len(good))

def evaluate(out,ids_i,ids_e,yi,ye,groups_i,groups_e,pi,pe,src):
 ci,gi,nci=weights(groups_i,B,SEED_INTERNAL);ce,ge,nce=weights(groups_e,B,SEED_EXTERNAL)
 np.savez_compressed(out/'BOOTSTRAP_COUNTS_LOCAL_ONLY.npz',MIMIC=ci,eICU=ce)
 cache_i={(m,d):MetricCache(yi[:,d],pi[m][:,d]) for m in pi for d in range(7)}
 cache_e={(m,d):MetricCache(ye[:,d],pe[m][:,d]) for m in pe for d in range(7)}
 point_i={(m,d):base_point(yi[:,d],pi[m][:,d]) for m in pi for d in range(7)}
 point_e={(m,d):base_point(ye[:,d],pe[m][:,d]) for m in pe for d in range(7)}
 # Validate exact weighted formulation against sklearn, including ties and duplicated patients.
 for cohort,cache,y,p,counts,gi0 in [('MIMIC',cache_i,yi,pi,ci,gi),('eICU',cache_e,ye,pe,ce,ge)]:
  w=counts[0][gi0];m='EN27';d=6;q=cache[m,d].calc(w)
  assert abs(q[0]-roc_auc_score(y[:,d],p[m][:,d],sample_weight=w))<1e-12
  assert abs(q[1]-average_precision_score(y[:,d],p[m][:,d],sample_weight=w))<1e-12
  print(cohort,'weighted metrics and sklearn match',flush=True)
 ex={m:np.empty((B,7,len(METRICS))) for m in pe};it={m:np.empty((B,7,len(METRICS))) for m in pi}
 for j in range(B):
  we=ce[j][ge];wi=ci[j][gi]
  for m in pe:
   for d in range(7):ex[m][j,d]=cache_e[m,d].calc(we)
  for m in pi:
   for d in range(7):it[m][j,d]=cache_i[m,d].calc(wi)
  if j%100==99:print('Paired bootstrap',j+1,'/',B,flush=True)
 pair=[];adjust=[]
 for other in FAMILIES:
  for d in range(7):
   for k,metric in enumerate(METRICS):
    values=ex['EN8'][:,d,k]-ex[other][:,d,k]
    pt=point_e['EN8',d][metric]-point_e[other,d][metric]
    lo,hi,n=interval(values)
    row=dict(cohort='eICU-CRD',contrast='EN8_minus_'+other,day=d+1,metric=metric,n=4918,events=int(ye[:,d].sum()),estimate=pt,ci_lower=lo,ci_upper=hi,valid_repeats=n,direction='positive favors EN8 for AUROC/AP/net benefit; negative favors EN8 for Brier')
    pair.append(row)
    if d==6 and metric=='AUROC':
     al,ah,an=interval(values,adjust=7)
     adjust.append(dict(contrast=row['contrast'],day=7,metric=metric,estimate=pt,ordinary_lower=lo,ordinary_upper=hi,bonferroni_7_lower=al,bonferroni_7_upper=ah,valid_repeats=an,method='percentile 0.025/7 and 1-0.025/7'))
  values=np.mean(ex['EN8'][:,:,2]-ex[other][:,:,2],axis=1)
  pt=np.mean([point_e['EN8',d]['Brier']-point_e[other,d]['Brier'] for d in range(7)])
  lo,hi,n=interval(values);al,ah,an=interval(values,adjust=7)
  pair.append(dict(cohort='eICU-CRD',contrast='EN8_minus_'+other,day='mean_D1_D7',metric='mean_daily_Brier',n=4918,events=int(ye[:,-1].sum()),estimate=pt,ci_lower=lo,ci_upper=hi,valid_repeats=n,direction='negative favors EN8 for Brier'))
  adjust.append(dict(contrast='EN8_minus_'+other,day='mean_D1_D7',metric='mean_daily_Brier',estimate=pt,ordinary_lower=lo,ordinary_upper=hi,bonferroni_7_lower=al,bonferroni_7_upper=ah,valid_repeats=an,method='percentile 0.025/7 and 1-0.025/7'))
 cs(out/'EN8_VS_7ALG_PAIRED_EXTERNAL.csv',pair)
 cs(out/'EN8_VS_7ALG_MULTIPLICITY_ADJUSTED.csv',adjust)
 across=[]
 for k,metric in enumerate(('AUROC','AP','Brier')):
  di=point_i['EN27',6][metric]-point_i['EN8',6][metric]
  de=point_e['EN27',6][metric]-point_e['EN8',6][metric]
  draws=(ex['EN27'][:,6,k]-ex['EN8'][:,6,k])-(it['EN27'][:,6,k]-it['EN8'][:,6,k])
  lo,hi,n=interval(draws);al,ah,an=interval(draws,adjust=3)
  across.append(dict(day=7,metric=metric,internal_EN27_minus_EN8=di,external_EN27_minus_EN8=de,
   external_minus_internal=de-di,ci_lower=lo,ci_upper=hi,bonferroni_3_lower=al,bonferroni_3_upper=ah,valid_repeats=n,
   internal_groups=nci,external_hospitals=nce,interpretation='fixed-prediction between-cohort difference of paired performance differences'))
 cs(out/'EN27_EN8_CROSS_COHORT_CONTRASTS.csv',across)
 optional=[]
 for other in FAMILIES[1:]:
  for k,metric in enumerate(('AUROC','AP','Brier')):
   di=point_i['EN27',6][metric]-point_i[other,6][metric]
   de=point_e['EN27',6][metric]-point_e[other,6][metric]
   draws=(ex['EN27'][:,6,k]-ex[other][:,6,k])-(it['EN27'][:,6,k]-it[other][:,6,k])
   lo,hi,n=interval(draws);al,ah,an=interval(draws,adjust=6)
   optional.append(dict(comparator=other,day=7,metric=metric,MIMIC_EN27_minus_comparator=di,eICU_EN27_minus_comparator=de,
    external_minus_internal=de-di,ci_lower=lo,ci_upper=hi,bonferroni_6_lower=al,bonferroni_6_upper=ah,valid_repeats=n))
 cs(out/'EXPLORATORY_27ALG_CROSS_COHORT.csv',optional)
 js(out/'SOURCE_AND_MATCH_QC.json',{'frozen_sources':src,'MIMIC_stays':len(ids_i),'MIMIC_patient_groups':nci,'MIMIC_D7_deaths':int(yi[:,-1].sum()),
  'eICU_stays':len(ids_e),'eICU_hospitals':nce,'eICU_D7_deaths':int(ye[:,-1].sum()),'models':list(pe),
  'comparison_direction':'EN8 minus comparator; cross-cohort is external minus internal',
  'EN8_D7_MIMIC':point_i['EN8',6],'EN8_D7_eICU':point_e['EN8',6],
  'EN27_D7_MIMIC':point_i['EN27',6],'EN27_D7_eICU':point_e['EN27',6],
  'bootstrap_counts_sha256':sha(out/'BOOTSTRAP_COUNTS_LOCAL_ONLY.npz'),
  'all_primary_valid_min':min(x['valid_repeats'] for x in adjust+across),
  'MLP_original_fixed_iteration_limit_warning':True})

