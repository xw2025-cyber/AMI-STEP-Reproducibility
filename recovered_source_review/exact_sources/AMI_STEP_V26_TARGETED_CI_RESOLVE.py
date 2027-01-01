#!/usr/bin/env python3
"""AMI-STEP V26. Fixed-prediction, narrowly scoped CI source adjudication.

- No model fitting or parameter loading; uses frozen patient OOF predictions only.
- Never rewrites existing project files.
- Stops before resampling if original point metrics do not match frozen estimates.
- Prespecified fixed-prediction cluster percentile bootstrap: B=1000, seed=20261211,
  quantiles 0.025 / 0.975 (NumPy linear interpolation).
- Intended for user's Mac local project only, with protected patient-level arrays.
"""
from __future__ import annotations
import argparse,csv,hashlib,importlib.util,json,os,re,sys,traceback,zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from io import StringIO

HERE=Path(__file__).resolve().parent
SEED=20261211
B=1000
METRICS=('AUPRC','AUROC','Brier','OE','calibration_in_large','calibration_slope')
MAIN='Table2_primary_performance_CI_PROVENANCE_HOLD.csv'


def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def writecsv(path, rows, fields=None):
    rows=list(rows)
    if fields is None: fields=list(rows[0]) if rows else ['status']
    with open(path,'w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fields,extrasaction='ignore');w.writeheader();w.writerows(rows)

def readcsv(path):
    with open(path,encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def die(msg): raise RuntimeError(msg)

def need(b,msg):
    if not b: die(msg)

def npz(path, np):
    with np.load(path,allow_pickle=False) as d:return {k:d[k] for k in d.files}

def importfile(path,name):
    spec=importlib.util.spec_from_file_location(name,str(path))
    need(spec and spec.loader,'module not found '+str(path))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def calibrations(y,p,w,sp,op):
    import numpy as np
    from scipy.special import expit,logit
    from scipy.optimize import brentq,minimize
    z=logit(np.clip(np.asarray(p,float),1e-12,1-1e-12))
    y=np.asarray(y,float);w=np.asarray(w,float)
    if w.dot(y)<=0 or w.dot(1-y)<=0:return float('nan'),float('nan')
    a=brentq(lambda q: float(np.dot(w,expit(z+q)-y)),-40,40,xtol=1e-12)
    # Unpenalized calibration logistic regression: intercept + slope*logit(prediction).
    def fun(x):
        t=x[0]+x[1]*z
        return float(np.dot(w,np.logaddexp(0,t)-y*t))
    def jac(x):
        v=w*(expit(x[0]+x[1]*z)-y)
        return np.array([v.sum(),np.dot(v,z)])
    opt=minimize(fun,np.array([float(a),1.0]),jac=jac,method='BFGS',options={'gtol':1e-7,'maxiter':400})
    beta=np.asarray(opt.x,float)
    residual=np.max(np.abs(jac(beta)))/max(float(w.sum()),1.0)
    if not np.all(np.isfinite(beta)) or residual>1e-7: return float(a),float('nan')
    return float(a),float(beta[1])

def metrics(y,p,w,sk,sp,op,wanted=METRICS):
    import numpy as np
    y=np.asarray(y,int);p=np.asarray(p,float);w=np.asarray(w,float)
    if not np.all(np.isfinite(p)) or not np.all((p>=0)&(p<=1)):die('Prediction is nonfinite or outside [0,1]')
    if np.sum(w*y)<=0 or np.sum(w*(1-y))<=0:return {k:float('nan') for k in METRICS}
    oe=float(np.dot(w,y)/np.dot(w,p)) if np.dot(w,p)>0 else float('nan')
    calint,calslope=calibrations(y,p,w,sp,op) if any(x.startswith('calibration') for x in wanted) else (float('nan'),float('nan'))
    return {'AUPRC':float(sk.average_precision_score(y,p,sample_weight=w)),
            'AUROC':float(sk.roc_auc_score(y,p,sample_weight=w)),
            'Brier':float(np.average((y-p)**2,weights=w)),
            'OE':oe,'calibration_in_large':calint,'calibration_slope':calslope}

def refget(rows,cohort,model,day,metric):
    a=[r for r in rows if r.get('cohort')==cohort and r.get('model')==model
       and int(float(r.get('day','-1')))==day and r.get('metric')==metric]
    need(len(a)==1,f'Reference not unique: {cohort}/{model}/D{day}/{metric}')
    return a[0]

def point_gate(records, cohorts, sk,sp,op):
    import numpy as np
    output=[]; allok=True
    for cohort,models,y,groups in cohorts:
        for model,pred in models.items():
            for j in ([0,6] if cohort=='MIMIC_OOF' else [0]):
                calc=metrics(y[:,j],pred[:,j],np.ones(len(groups)),sk,sp,op)
                for metric,value in calc.items():
                    if cohort!='MIMIC_OOF' and metric!='OE':continue
                    ref=refget(records,cohort,model,j+1,metric)
                    want=float(ref['estimate']); delta=abs(value-want)
                    tol=5e-7 if metric in ('calibration_in_large','calibration_slope') else 2e-9
                    ok=np.isfinite(value) and delta<=tol
                    output.append(dict(cohort=cohort,model=model,day=j+1,metric=metric,
                                frozen_estimate=f'{want:.16g}',reproduced_estimate=f'{value:.16g}',
                                absolute_delta=f'{delta:.12g}',tolerance=tol,pass_point_gate=int(ok)))
                    allok &=bool(ok)
    return allok,output

def draw_bootstrap(y, models, groups, days, metric_filter, tag, sk,sp,op):
    import numpy as np
    groups=np.asarray(groups).astype(str)
    _, inv=np.unique(groups,return_inverse=True);ng=int(np.max(inv))+1
    rng=np.random.default_rng(SEED)
    outcome={}; vals=defaultdict(list)
    common_hash=hashlib.sha256()
    for b in range(B):
        sampling=rng.integers(0,ng,ng,endpoint=False)
        cnt=np.bincount(sampling,minlength=ng)
        common_hash.update(cnt.astype('<u4',copy=False).tobytes())
        w=cnt[inv].astype(float)
        for model,pred in models.items():
            for day in days:
                if tag=='MIMIC_SOFA' and list(metric_filter)==['AUROC']:
                    from numpy import isfinite
                    if (w*y[:,day-1]).sum()>0 and (w*(1-y[:,day-1])).sum()>0:
                        v={'AUROC':float(sk.roc_auc_score(y[:,day-1],pred[:,day-1],sample_weight=w))}
                    else: v={'AUROC':float('nan')}
                else:
                    v=metrics(y[:,day-1],pred[:,day-1],w,sk,sp,op,wanted=metric_filter)
                for k in metric_filter:
                    vals[(model,day,k)].append(v[k])
    for (model,day,k),a in vals.items():
        a=np.asarray(a,float);a=a[np.isfinite(a)]
        if len(a)<B:
            output={'cohort':tag,'model':model,'day':day,'metric':k,'valid_draws':len(a),'status':'DRAW_FAILURE_STOP'}
        else:
            try:low,up=np.quantile(a,[0.025,0.975],method='linear')
            except TypeError:low,up=np.quantile(a,[0.025,0.975],interpolation='linear')
            output={'cohort':tag,'model':model,'day':day,'metric':k,'lower':f'{low:.16g}',
                    'upper':f'{up:.16g}','valid_draws':len(a),'status':'RECOMPUTED_FIXED_PREDICTION'}
        outcome[(model,day,k)]=output
    return outcome,common_hash.hexdigest(),vals

def safe_source_digest(root,out):
    needles=['INTERNAL_PAIRED_INHERITED','FIGURE2_FROZEN_455_INPUT','SOFA_raw_score',
             'TABLE_S12','TIME_SPECIFIC','calibration_in_large','interval_source','new protocol draw','features32.csv']
    paths=[];base=root/'05_ANALYSIS_CODE'
    for p in base.rglob('*.py') if base.exists() else []:
        try:
            if p.stat().st_size>4000000:continue
            s=p.read_text(encoding='utf8',errors='replace')
            hits=[a for a in needles if a.lower() in s.lower()]
            if not hits:continue
            excerpts=[]
            for i,line in enumerate(s.splitlines(),start=1):
                if any(k.lower() in line.lower() for k in needles+['default_rng','quantile(','percentile(','bootstrap','resample']):
                    if re.search(r'(?i)(password|token|secret|password=|credential|apikey|api_key)',line):continue
                    excerpts.append(f'L{i}: '+line.strip()[:220])
                    if len(excerpts)>=14:break
            paths.append({'relative_path':str(p.relative_to(root)),'sha256':sha(p),'bytes':p.stat().st_size,
                          'matching_topics':';'.join(hits),'safe_excerpt':' | '.join(excerpts)})
        except (OSError,UnicodeError):continue
    writecsv(out/'TARGETED_SOURCE_CODE_CANDIDATES.csv',paths,['relative_path','sha256','bytes','matching_topics','safe_excerpt'])
    return len(paths)

def maybe_sofa(root,m,yy,groups,sk,np,out,sp,op):
    # A source match is accepted only with 5691 eligible rows, 174 D7 events, 5360 groups,
    # and EXACT historical point AUROC. Never substitute eICU operational SOFA.
    ids=np.asarray(m['rid']).astype(str)
    try:
        from scipy.stats import rankdata
    except ImportError: rankdata=None
    candidates=[];store={}
    # Avoid searching general patient tables; only filenames indicating archived SOFA.
    dirs=[root/'06_ANALYSIS_RESULTS',root/'07_QC']
    names=[]
    for d in dirs:
        if d.exists():
            names.extend(x for x in d.rglob('*.npz') if 'sofa' in x.name.lower() and x.stat().st_size<200000000)
            names.extend(x for x in d.rglob('*.csv') if 'sofa' in x.name.lower() and x.stat().st_size<100000000)
    for p in sorted(set(names))[:240]:
        try:
            if p.suffix.lower()=='.npz':
                v=npz(p,np); k=next((a for a in v if 'sofa' in a.lower() and np.asarray(v[a]).ndim==1),None)
                if k is None:continue
                score=np.asarray(v[k],float)
                if len(score)==len(ids):aligned=score
                elif 'rid' in v and len(score)==len(v['rid']):
                    mapped=dict(zip(np.asarray(v['rid']).astype(str),score));aligned=np.array([mapped.get(i,np.nan) for i in ids])
                else:continue
            else:
                # Metadata-only header check before reading entire CSV.
                with p.open(encoding='utf-8-sig',errors='replace') as f:header=next(csv.reader(f),[])
                k=next((a for a in header if ('sofa' in a.lower() and not any(s in a.lower() for s in ('ci_','lower','upper','auc','auroc','diff','event')))),None)
                rid=next((a for a in header if a.lower() in ('rid','stay_id','icustay_id','index_stay_id','index_icu_id')),None)
                if k is None or rid is None:continue
                x=readcsv(p);mapped={str(r[rid]):float(r[k]) for r in x if r.get(rid) and r.get(k) and r[k] not in ('NA','nan','None')}
                aligned=np.array([mapped.get(i,np.nan) for i in ids])
            valid=np.isfinite(aligned)
            n=int(valid.sum()); ev=int(yy[valid,6].sum()); ng=len(np.unique(np.asarray(groups)[valid]))
            if n==5691 and ev==174 and ng==5360:
                auc=sk.roc_auc_score(yy[valid,6],aligned[valid])
                if abs(auc-0.6732518506017972)<2e-9:
                    store[sha(p)]=dict(score=aligned,path=p)
                candidates.append(dict(source=str(p.relative_to(root)),sha256=sha(p),n=n,events=ev,groups=ng,AUROC=f'{auc:.12g}',point_match=int(abs(auc-0.6732518506017972)<2e-9)))
        except (OSError,ValueError,KeyError,TypeError,StopIteration):continue
    writecsv(out/'SOFA_SOURCE_MATCHES.csv',candidates,['source','sha256','n','events','groups','AUROC','point_match'])
    if len(store)==1:
        one=next(iter(store.values()));z=one['score'];mask=np.isfinite(z)
        return (yy[mask,:],{'SOFA':np.column_stack([z[mask]]*7)},np.asarray(groups)[mask],str(one['path'].relative_to(root)))
    return None

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--root',default=str(Path.home()/'Desktop'/'AMI_STEP_MASTER_20261206'))
    args=ap.parse_args();root=Path(args.root).expanduser().resolve()
    need(root.is_dir() and root.name=='AMI_STEP_MASTER_20261206','Mac master project directory missing')
    now=datetime.now().strftime('%Y%m%d_%H%M%S');dest=root/'07_QC'/('V26_TARGETED_CI_RESOLUTION_'+now)
    need(not dest.exists(),'Target folder already exists');dest.mkdir(parents=True)
    state={'run_id':now,'root':str(root),'seed':SEED,'bootstrap_draws':B,'percentile':[0.025,0.975],
           'percentile_method':'numpy.linear','model_fits':0,'variable_reselection':0,
           'cluster_units':{'MIMIC_OOF':'patient','eICU':'hospital'},'status':'STARTED'}
    ref=HERE/'REFERENCE';inputs={}
    for f in sorted(ref.glob('*.csv')):inputs[f.name]=sha(f)
    (dest/'REFERENCE_INPUT_HASHES.json').write_text(json.dumps(inputs,indent=2),encoding='utf8')
    notes=[]; source_paths=[]; results=[];stages={}
    try:
        import numpy as np
        import sklearn.metrics as sk
        import scipy.special as sp
        import scipy.optimize as op
        state['versions']={'numpy':np.__version__}
        # Program discovery is targeted and does not copy full source or data.
        stages['source_candidates']=safe_source_digest(root,dest)
        # Locked identity from historical audited code (Dec 16 unified EN8).
        mf=readcsv(root/'00_PROJECT_CONTROL'/'FILE_MANIFEST.csv'); index={x['relative_path']:x['sha256'] for x in mf}
        def pinned(rel,expected=None):
            p=root/rel
            need(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root),'missing frozen source: '+str(rel))
            s=sha(p); need(index.get(str(rel))==s,'manifest SHA mismatch '+str(rel))
            if expected is not None:need(s==expected,'lock SHA mismatch '+str(rel))
            source_paths.append(dict(relative_path=str(rel),sha256=s))
            return p
        u=importfile(pinned('05_ANALYSIS_CODE/V26_UNIFIED_EN8_20261216/ami27_unified_en8.py'),'ami_en8_frozen')
        h=importfile(pinned(u.CODE_EXT,u.PINS[u.CODE_EXT]),'ami_external_frozen')
        lock=json.loads(pinned('07_QC/V26_UNIFIED_EN8_20261216/DEVELOPMENT_LOCK.json').read_text())
        def hp(k):return pinned(*h.PINS[k])
        dev=npz(hp('dev'),np);oof=npz(hp('oof'),np)
        oo8=npz(pinned('06_ANALYSIS_RESULTS/'+u.TRANS+'/MATCHED8_OOF_LOCAL_ONLY.npz',lock['plan']['OOF_sha256']),np)
        need(np.array_equal(dev['rid'],oof['rid']) and np.array_equal(dev['rid'],oo8['rid']),'OOF row identity mismatch')
        need(np.array_equal(dev['fold'],oo8['fold']),'OOF fold identity mismatch')
        y=h.assemble_y(dev['time'],dev['status']);group=np.asarray(dev['group'])
        en27=np.asarray(oof['pred'],float);en8=np.asarray(oo8['pred'],float)
        need(y.shape==(5696,7) and int(y[:,0].sum())==40 and int(y[:,6].sum())==175,'MIMIC event/time mismatch')
        need(len(np.unique(group))==5365 and en27.shape==en8.shape==(5696,7),'Frozen OOF or group count mismatch')
        records=readcsv(ref/'Table_S01_from_S1.csv')
        cohorts=[('MIMIC_OOF',{'EN27':en27,'EN8':en8},y,group)]
        # Verify MIMIC 24 source points (including separately coded calibration function).
        passpoint,checks=point_gate(records,cohorts,sk,sp,op)
        writecsv(dest/'POINT_ESTIMATE_BINDING_GATE.csv',checks)
        need(passpoint,'STOP: frozen MIMIC metric point estimates not reproduced by fixed metric implementation')
        stages['MIMIC_POINT_GATE']='PASS'
        output, drawsha, drawvalues=draw_bootstrap(y,{'EN27':en27,'EN8':en8},group,[1,7],METRICS,'MIMIC_OOF',sk,sp,op)
        need(len(output)==24 and all(v['status']=='RECOMPUTED_FIXED_PREDICTION' for v in output.values()),'STOP: invalid MIMIC draw(s)')
        state['MIMIC_draw_weight_sha256']=drawsha
        writecsv(dest/'MIMIC_24_NEW_CI.csv',list(output.values()))
        stages['MIMIC_24_FIXED_CI']='RECOMPUTED_WITH_POINT_GATE'
        # SECOND CONFLICT: eICU same-model direct O/E, hospital clustered.
        external=npz(hp('external'),np)
        r=h.ids(external['rid']).to_numpy(str)
        ye=h.assemble_y(external['time'],external['status']);hospital=np.asarray(external['hospital']).astype(str)
        pred=npz(pinned(u.PRED,u.PINS[u.PRED]),np)
        pe=np.asarray(pred['pred'])[h.align_array(pred,r)]
        need(len(r)==4918 and len(np.unique(hospital))==168 and int(ye[:,0].sum())==80 and ye.shape==(4918,7),'eICU endpoint/hospital mismatch')
        eo=metrics(ye[:,0],pe[:,0],np.ones(4918),sk,sp,op,wanted=['OE'])['OE']
        s9=readcsv(ref/'Table_S09_from_S12.csv');ref9=next(v for v in s9 if v['model_or_comparison']=='EN27_direct' and v['day']=='1' and v['metric']=='OE')
        ref1=refget(records,'eICU','EN27',1,'OE')
        need(abs(eo-float(ref1['estimate']))<2e-9 and abs(eo-float(ref9['estimate']))<2e-9,
             'STOP: eICU direct O/E does not reproduce both source point estimates')
        extout, extsha,_=draw_bootstrap(ye,{'EN27':pe},hospital,[1],['OE'],'eICU',sk,sp,op)
        val=list(extout.values())[0];need(val['status']=='RECOMPUTED_FIXED_PREDICTION','Invalid external O/E bootstrap')
        writecsv(dest/'EICU_EN27_D1_OE_RECONCILIATION.csv',[val]);state['eICU_draw_weight_sha256']=extsha
        stages['S09_EICU_D1_OE']='RECOMPUTED_WITH_POINT_GATE'
        # THIRD CONFLICT: local SOFA source must match score vector, cohort and original AUROC.
        sofa=maybe_sofa(root,dev,y,group,sk,np,dest,sp,op)
        if sofa:
            ys,pm,gs,source=sofa
            sout,ssha,_=draw_bootstrap(ys,pm,gs,[7],['AUROC'],'MIMIC_SOFA',sk,sp,op)
            writecsv(dest/'MIMIC_SOFA_D7_AUROC_RECONCILIATION.csv',list(sout.values()))
            state['SOFA_draw_weight_sha256']=ssha
            stages['S18_VS_S30_SOFA']='RECOMPUTED_WITH_SOURCE_AND_POINT_GATE'
            notes.append('MIMIC SOFA frozen source: '+source)
        else:
            stages['S18_VS_S30_SOFA']='NEEDS_EXACT_PATIENT_SCORE_VECTOR'
            notes.append('No unique MIMIC SOFA source vector matched 5691 stays/174 D7 deaths/5360 groups and AUROC=0.6732518506017972.')
        # Deliver candidate CI patches; do not silently overwrite local archived publication images.
        old2=readcsv(ref/MAIN)
        new2=[dict(x) for x in old2]
        new_s1=[dict(x) for x in records]
        new_s9=[dict(x) for x in s9]
        def fmt(metric,a,b,c):
            d=5 if metric=='Brier' else 3
            return f'{a:.{d}f} ({b:.{d}f}–{c:.{d}f})'
        for row in new2:
            if row['cohort']=='MIMIC_OOF':
                model=row['model'];day=int(row['day'])
                for metric in METRICS:
                    q=output[(model,day,metric)]; r=refget(records,'MIMIC_OOF',model,day,metric)
                    row[metric]=fmt(metric,float(r['estimate']),float(q['lower']),float(q['upper']))
            if row['cohort']=='eICU' and row['model']=='EN27' and row['day']=='1':
                row['OE']=fmt('OE',float(ref1['estimate']),float(val['lower']),float(val['upper']))
        for row in new_s1:
            if row['cohort']=='MIMIC_OOF' and int(row['day']) in (1,7):
                q=output[(row['model'],int(row['day']),row['metric'])]
                row.update({'lower':q['lower'],'upper':q['upper'],'valid_draws':str(B),'status':'TARGETED_FIXED_PREDICTION_CI_RECONCILIATION'})
            elif row['cohort']=='eICU' and row['model']=='EN27' and row['day']=='1' and row['metric']=='OE':
                row.update({'lower':val['lower'],'upper':val['upper'],'valid_draws':str(B),'status':'TARGETED_FIXED_PREDICTION_CI_RECONCILIATION'})
        for row in new_s9:
            if row['model_or_comparison']=='EN27_direct' and row['day']=='1' and row['metric']=='OE':
                row.update({'lower':val['lower'],'upper':val['upper'],'valid_draws':str(B),'status':'TARGETED_DIRECT_CI_RECONCILIATION'})
        writecsv(dest/'Table2_TARGETED_CI_CORRECTED_CANDIDATE.csv',new2,list(old2[0]))
        writecsv(dest/'Table_S01_TARGETED_CI_CORRECTED_CANDIDATE.csv',new_s1,list(records[0]))
        writecsv(dest/'Table_S09_TARGETED_CI_CORRECTED_CANDIDATE.csv',new_s9,list(s9[0]))
        fig2_original=readcsv(ref/'FIGURE2_FROZEN_455_INPUT.csv')
        fig2_candidate=[dict(a) for a in fig2_original]
        fig2_changed=[]
        for a in fig2_candidate:
            if a.get('cohort')=='MIMIC' and a.get('scope')=='full' and a.get('model') in ('EN27','EN8') and a.get('day') in ('1','7') and a.get('metric') in METRICS:
                q=output[(a['model'],int(a['day']),a['metric'])]
                a['lower']=q['lower'];a['upper']=q['upper'];a['bootstrap_sha256']=drawsha
                a['status']='TARGETED_FIXED_PREDICTION_CI_CANDIDATE';fig2_changed.append((a['cohort'],a['model'],a['day'],a['metric']))
            elif a.get('cohort')=='eICU' and a.get('scope')=='full' and a.get('model')=='EN27' and a.get('day')=='1' and a.get('metric')=='OE':
                a['lower']=val['lower'];a['upper']=val['upper'];a['bootstrap_sha256']=extsha
                a['status']='TARGETED_FIXED_PREDICTION_CI_CANDIDATE';fig2_changed.append((a['cohort'],a['model'],a['day'],a['metric']))
        need(len(fig2_changed)==25,'Figure2 figure-input row match expected 25, found '+str(len(fig2_changed)))
        writecsv(dest/'FIGURE2_455_TARGETED_CI_INPUT_CANDIDATE.csv',fig2_candidate,list(fig2_original[0]))
        stages['FIGURE2_TARGETED_DATA_PATCH']='25_ROWS_CANDIDATE_PENDING_PLOT_REGENERATION_AND_FIGURE_QC'
        if sofa:
            sv=list(sout.values())[0]; s18=readcsv(ref/'Table_S18_from_S23.csv');s30=readcsv(ref/'Table_S30_from_S43.csv')
            for row in s18:
                if row.get('task')=='death' and row.get('day')=='7' and row.get('model')=='SOFA_raw_score' and row.get('metric')=='auroc':
                    row['ci_low']=sv['lower'];row['ci_high']=sv['upper']
            for row in s30:
                if row.get('cohort')=='MIMIC_OOF' and row.get('day')=='7' and row.get('comparison')=='historical_SOFA' and row.get('model')=='historical_SOFA' and row.get('metric')=='AUROC':
                    row['lower']=sv['lower'];row['upper']=sv['upper']
            writecsv(dest/'Table_S18_TARGETED_CI_CORRECTED_CANDIDATE.csv',s18,list(s18[0]))
            writecsv(dest/'Table_S30_TARGETED_CI_CORRECTED_CANDIDATE.csv',s30,list(s30[0]))
        # Original-versus-reconstructed CIs; never overwrite archive or artwork in place.
        contrasts=[]
        for co,mo,dd,me,oldlow,oldupp,newlo,newhi in [
            ('MIMIC_OOF',m,d,metric,refget(records,'MIMIC_OOF',m,d,metric)['lower'],
             refget(records,'MIMIC_OOF',m,d,metric)['upper'],q['lower'],q['upper'])
            for (m,d,metric),q in output.items()
        ]:
            contrasts.append({'cohort':co,'model':mo,'day':dd,'metric':me,
              'previous_CI_low':oldlow,'previous_CI_high':oldupp,'new_CI_low':newlo,'new_CI_high':newhi,
              'note':'Predictions unchanged; new resampling uses prespecified fixed predictions, grouped percentile bootstrap.'})
        contrasts.append({'cohort':'eICU','model':'EN27','day':1,'metric':'OE',
              'previous_CI_low':ref1['lower'],'previous_CI_high':ref1['upper'],
              'new_CI_low':val['lower'],'new_CI_high':val['upper'],
              'note':'S09 has a second historical interval. Common direct O/E estimator is used for this candidate only.'})
        writecsv(dest/'SOURCE_CI_BEFORE_AFTER.csv',contrasts)
        # Source-only 32-feature crosscheck, no variable selection.
        hist=readcsv(ref/'Table_S02_from_S2.csv')
        candidates=sorted(str(x['Field']) for x in hist)
        c32=[]
        for f in root.rglob('features32.csv'):
            try:
                raw=readcsv(f)
                feat=sorted(x['variable'] for x in raw if 'variable' in x)
                c32.append({'relative_path':str(f.relative_to(root)),'sha256':sha(f),
                       'n_variables':len(feat),'exact_match_S02_fields':int(len(feat)==32 and feat==candidates),
                       'difference_from_S02':';'.join(sorted(set(candidates)^set(feat)))})
            except Exception:continue
        writecsv(dest/'S02_FEATURES32_LINEAGE_CANDIDATES.csv',c32,
              ['relative_path','sha256','n_variables','exact_match_S02_fields','difference_from_S02'])
        stages['S02_CANDIDATE_SOURCE']='EXACT_LINEAGE_FOUND' if any(x['exact_match_S02_fields'] for x in c32) else 'ORIGINAL_FEATURES32_SOURCE_STILL_NEEDED'
        # Do not claim S43 EN8 patient-level binding based only on matching aggregate means.
        z43=readcsv(ref/'Table_S43_from_S57.csv')
        inherited=[r for r in z43 if r.get('model')=='EN8' and 'inherited' in r.get('interval_source','')]
        stages['S43_EN8_HISTORY']='SOURCE_PREDICTION_SHA_BINDING_NOT_YET_VERIFIED'
        state['S43_inherited_EN8_rows']=len(inherited)
        stages['NUMERIC_PATCHES']='CREATED_STANDALONE_CANDIDATES_NOT_APPLIED_TO_FROZEN_ARCHIVE'
        state['status']='TARGETED_CI_CANDIDATES_COMPLETED'
    except Exception as ex:
        state['status']='STOP_NO_UNVERIFIED_RESAMPLING_OR_ARCHIVE_OVERWRITE'
        state['error']=type(ex).__name__+': '+str(ex)
        (dest/'STOP_REASON.txt').write_text(state['error']+'\n'+traceback.format_exc()[-6000:],encoding='utf8')
    finally:
        state['stages']=stages;state['notes']=notes
        (dest/'RUN_RECEIPT.json').write_text(json.dumps(state,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        if source_paths:writecsv(dest/'FROZEN_INPUT_AND_CODE_SHA256.csv',source_paths)
        manifest=[]
        for p in sorted(dest.rglob('*')):
            if p.is_file():manifest.append(dict(relative_path=str(p.relative_to(dest)),sha256=sha(p),size=p.stat().st_size))
        writecsv(dest/'AUDIT_FILES_SHA256.csv',manifest)
        downloads=Path.home()/'Downloads';downloads.mkdir(exist_ok=True)
        out=downloads/('AMI_STEP_V26_TARGETED_CI_LOCAL_'+now+'.zip')
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=7) as z:
            for p in sorted(dest.rglob('*')):
                if p.is_file():z.write(p,p.relative_to(dest))
        with zipfile.ZipFile(out) as z:need(z.testzip() is None,'Output archive CRC failed')
        print('RESULT_STATUS:',state['status']);print('RESULT_ZIP:',out)
        if sys.platform=='darwin':os.system('/usr/bin/open -R '+__import__('shlex').quote(str(out)))

if __name__=='__main__':main()
