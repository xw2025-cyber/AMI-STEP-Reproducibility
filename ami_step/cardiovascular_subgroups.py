import argparse, ast, hashlib, importlib.util, json, re, shutil, traceback

from pathlib import Path

from datetime import datetime, timezone

import numpy as np

import pandas as pd

from threadpoolctl import threadpool_limits

DAYS=(1,3,7); B=1000

CORE=[('age_lt65','Age <65 years'),('age_ge65','Age ≥65 years'),('female','Female'),('male','Male'),('creatinine_lt1.5','Creatinine <1.5 mg/dL'),('creatinine_ge1.5','Creatinine ≥1.5 mg/dL'),('renal_RISE_DETECTED','Paired creatinine rise detected'),('renal_PAIRED_NO_RISE_DETECTED','Paired, no rise detected'),('renal_INSUFFICIENT_PAIRED_RECORD','Insufficient paired monitoring'),('MAP_lt70','Minimum MAP <70 mmHg'),('MAP_ge70','Minimum MAP ≥70 mmHg'),('GCS_lt15','GCS <15'),('GCS_eq15','GCS =15')]

def need(v,msg):
 if not v:raise RuntimeError(msg)

def flag(x):
 v=x.astype(str).str.lower().str.strip();need(v.isin(['true','false','1','0','1.0','0.0','t','f']).all(),'invalid boolean '+str(x.name));return v.isin(['true','1','1.0','t']).to_numpy()

def partition(d,field):
 pos=flag(d[field]); obs=flag(d.has_source_record);need(not np.any(pos&~obs),'positive without source');return np.where(pos,'POSITIVE_RECORD',np.where(obs,'RECORDED_NO_POSITIVE','UNAVAILABLE'))

def history(h,field):
 obs=flag(h.any_history_record);gn=flag(h.GLOBAL_NO_HEALTH_PROBLEMS);un=flag(h.HISTORY_NOT_OBTAINABLE)|flag(h.HISTORY_NOT_PERFORMED);perf=flag(h.HISTORY_PERFORMED);anypos=np.any(np.column_stack([flag(h[c]) for c in h if c.endswith('_positive_evidence')]),axis=1);conflict=(gn&anypos)|(un&(perf|gn|anypos));pos=flag(h[field]);need(not np.any(pos&~obs),'history positive without source');return np.where(conflict|un|~obs,'UNAVAILABLE_OR_CONFLICT',np.where(pos,'POSITIVE_RECORD','RECORDED_NO_POSITIVE'))

def mi_states(raw,dx,parser):
 row=pd.to_numeric(raw.row_no,errors='raise').to_numpy();need(np.isfinite(row).all() and (row==row.astype(int)).all() and (row>=0).all() and (row<len(dx)).all(),'raw row mapping');row=row.astype(int)
 def grouped(use_code,use_text):
  a=np.asarray([parser(c if use_code else '',t if use_text else '') for c,t in zip(raw.code,raw.diagnosis_text)],bool);out=np.zeros((len(dx),3),bool);np.logical_or.at(out,row,a);return out
 c=grouped(True,False);t=grouped(False,True);both=grouped(True,True);expected=np.column_stack([flag(dx[k]) for k in ['STEMI','NSTEMI','type2']]);need(np.array_equal(both,expected),'historical MI flag replay mismatch');need(np.array_equal(np.isin(np.arange(len(dx)),row),flag(dx.has_source_record)),'source coverage mismatch');v=np.full(len(dx),'UNRESOLVED',object);v[c[:,0]&~c[:,1]&~c[:,2]&~t[:,1]&~t[:,2]]='STEMI_CODE_CANDIDATE';v[c[:,1]&~c[:,0]&~c[:,2]&~t[:,0]&~t[:,2]]='NSTEMI_CODE_CANDIDATE';return v

