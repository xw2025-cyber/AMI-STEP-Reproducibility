#!/usr/bin/env python3
"""MIMIC cardiac context increments, aggregate-only export. No DB, no original release change."""
import argparse,csv,hashlib,importlib.util,io,json,math,os,shutil,subprocess,sys,zipfile
from pathlib import Path
from datetime import datetime
import numpy as np
import joblib
from threadpoolctl import threadpool_limits
PARENT='AMI_STEP_CARDIAC_INCREMENTAL_20261210_204252_684330.zip'
PSHA='d1d24425205575b3901612d8d84531ce26dbedebf87940934b71c76cd73e2991'
PREV='V26_CARDIAC_INCREMENTAL_20261210_204252_684330'
END='V26_CARDIAC_ENDPOINT_20261210_202221_537658'
ENDZIP='AMI_STEP_CARDIAC_ENDPOINT_20261210_202221_537658.zip'
SUP='V26_SUPPORT_INTERVAL_V2_20261210_003319_046792'
SUPZIP='AMI_STEP_SUPPORT_INTERVAL_20261210_003319_046792.zip'
CORE='AMI_STEP_CORE_EVIDENCE_20261208_202542.zip'
HNAME='AMI_STEP_cardiac_incremental_handover.py'
HSHA='38666e88c6f1b123c30c7c8dc0350d04f7eb4348e801c0f0cd4d7f7a909d526a'
METHOD='''MIMIC单库探索性心血管背景增量。冻结V26队列及T0不变，D1–D7死亡与存活出院竞争风险。复用上轮同一患者分组5折、固定C=.05、L1=.25及训练折内预处理。比较32项、32+既往住院HF编码记录、32+既往HF/完整PCI日期证据、32+2项严格升压药已结束区间特征、32+HF及升压药、32+HF及升压药及PCI、上述组合+4项心肌损伤指标。PCI仅使用完整日期区间不晚于T0，不代表编码实时可用；故PCI组合属于回顾性扩展，不推荐直接部署。既往HF=本次入院之前已结束住院的编码记录，无记录不等同无疾病。升压药累计时长和距最近一次已结束区间的时间来自原始inputevents严格区间规则；无阳性记录保留缺失，不称为实际停药时刻；不纳入跨T0区间未来结束时间及派生通气/RRT。既有36项标志物预测作独立比较，所有模型同患者、同折、同结局。D2/D7固定折外概率的患者聚类配对bootstrap 1000次；未经多重比较校正。历史LVEF/尿量/PCI分析另列，不能跨建模框架直接相减；本轮不宣称重新拟合LVEF或心律失常模型。保留原正式32/8模型、64条历史生成链待签署及本地患者级数据。'''
def need(ok,msg):
 if not ok:raise ValueError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pin(p,h):
 need(p.is_file(),f'Missing {p}');actual=sha(p);need(actual==h,f'Hash mismatch {p}: expected {h}, actual {actual}');return p
def rows(b):return list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))
def cb(rr):
 need(bool(rr),'empty CSV');s=io.StringIO();w=csv.DictWriter(s,fieldnames=list(rr[0]));w.writeheader();w.writerows(rr);return ('\ufeff'+s.getvalue()).encode()
def readzip(p):
 with zipfile.ZipFile(p) as z:
  need(z.testzip() is None,'CRC');m=json.loads(z.read('MANIFEST.json'));need(len(z.namelist())==len(set(z.namelist())) and set(z.namelist())==set(m['files'])|{'MANIFEST.json'},'unexpected members');d={k:z.read(k) for k in m['files']};need(all(hashlib.sha256(v).hexdigest()==m['files'][k] for k,v in d.items()),'manifest mismatch '+p.name);return d
def helper(root):
 for p in sorted((root/'05_ANALYSIS_CODE').rglob(HNAME))+[Path.home()/'Downloads'/HNAME,Path(__file__).parent/HNAME]:
  if p.is_file() and sha(p)==HSHA:
   s=importlib.util.spec_from_file_location(p.stem,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m,p
 raise FileNotFoundError('No SHA-matched '+HNAME)
def context(ep,support,ids):
 need(len(ep)==len(support)==len(ids)==len(set(ids)) and set(ep)==set(support)==set(ids),'context identity')
 A=[]
 for i in ids:
  r=ep[i];need(r['matched']=='t' and abs(float(r['anchor_diff_h']))<=1/3600+1e-9,'anchor');need(r['hf_prior'] in ('t','f'),'HF coding');days=[float(x) for x in json.loads(r['pci_day_starts'])];need(all(math.isfinite(x) for x in days),'PCI time');p=support[i];v=[]
  for key in ('any_vaso_closed_interval_hours','hours_since_last_documented_vaso_interval_end'):
   x=p[key];v.append(float(x) if x not in ('','None','NA','nan') else np.nan)
  need(all(np.isnan(x) or math.isfinite(x) and x>=0 for x in v),'support values');need(np.isnan(v[0])==np.isnan(v[1]),'support missingness');A.append([float(r['hf_prior']=='t'),float(any(d+24<=-2 for d in days)),*v])
 return np.asarray(A,float)
def matrices(Z,A,B):
 need(Z.shape==(len(A),32) and A.shape==(len(Z),4) and B.shape==(len(Z),4),'matrix shapes')
 return {'HF33':np.column_stack((Z,A[:,0])), 'HF_PCI34':np.column_stack((Z,A[:,:2])), 'vaso34':np.column_stack((Z,A[:,2:])), 'HF_vaso35':np.column_stack((Z,A[:,0],A[:,2:])), 'context36':np.column_stack((Z,A)), 'context_biomarker40':np.column_stack((Z,A,B))}
def atomic(p,b):
 q=p.with_name(p.name+'.tmp');q.write_bytes(b);os.replace(q,p)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',type=Path,required=True);ap.add_argument('--preflight-only',action='store_true');a=ap.parse_args();root=a.root.expanduser().resolve();folder=root/'98_EXPORT';ctrl=root/'00_PROJECT_CONTROL';qdir=root/'07_QC';rdir=root/'06_ANALYSIS_RESULTS'
 parent=readzip(pin(folder/PARENT,PSHA));index=rows(parent['KNOWN_AGGREGATE_ARCHIVES.csv']);index.append(dict(archive=PARENT,expected_sha256=PSHA,actual_sha256='',status=''));need(len(index)==len({r['archive'] for r in index}),'duplicate archives');hashes={r['archive']:r['expected_sha256'] for r in index}
 for r in index:r['actual_sha256']=sha(folder/r['archive']) if (folder/r['archive']).is_file() else '';r['status']='MATCH' if r['actual_sha256']==r['expected_sha256'] else 'MISSING' if not r['actual_sha256'] else 'MISMATCH'
 need(all(r['status']=='MATCH' for r in index),'historical archive mismatch');print('Archives verified',len(index),flush=True)
 h,hp=helper(root);names=['AMI_STEP_predictor_lineage_binding.py','AMI_STEP_secondary_first_models.py','AMI_STEP_secondary_nested_tuning.py','AMI_STEP_dynamic_incremental_models.py','AMI_STEP_cardiac_biomarkers_handover.py','AMI_STEP_full_endpoint_audit_V2.py'];loaded=[h.load(root,x) for x in names];b,m,n,dy,bio,f=[x[0] for x in loaded];sources={str(hp):sha(hp),**{str(p):sha(p) for _,p in loaded}}
 if a.preflight_only:return
 # Validate the exact existing cohort and archived folds/probabilities.
 prev=rdir/h.FIRST;prov=json.loads((qdir/h.FIRST/'SOURCE_PROVENANCE_LOCAL_ONLY.json').read_text());ip=pin(prev/'MIMIC_INPUT_LOCAL_ONLY.csv',prov['hashes']['MIMIC']);need(sha(ip)==n.HASHES['MIMIC'],'frozen input');lp=pin(rdir/b.LABEL/'MIMIC_SECONDARY_LABELS_LOCAL_ONLY.csv',prov['label_hashes']['MIMIC']);rr=b.read(ip);base=b.index(rr,next(c for c in b.ID['rid'] if c in rr[0]));labels=b.index(b.read(lp),'study_row_id');ls=[labels[i] for i in sorted(labels,key=int) if labels[i]['evaluable']=='1'];ids=[b.ident(r['study_row_id']) for r in ls];hc=next(c for c in b.ID['hid'] if c in rr[0]);need(len(ids)==len(base)==len(labels)==5696 and set(ids)==set(base)==set(labels) and all(b.ident(base[i][hc])==b.ident(labels[i]['hospital_stay_id']) for i in ids),'frozen identity');order=b.read(prev/'MIMIC_MODEL_ROW_ORDER_LOCAL_ONLY.csv');need([(r['study_row_id'],r['patient_group_id']) for r in order]==[(r['study_row_id'],r['patient_group_id']) for r in ls],'fold row order')
 t,s=dy.death_labels(ls);Y=n.outcomes(t,s);g=np.array([r['patient_group_id'] for r in ls]);fold=np.load(prev/'MIMIC_OOF_FOLD_LOCAL_ONLY.npy',allow_pickle=False);need(fold.shape==(len(ids),) and set(fold)==set(range(1,6)) and all(not set(g[fold==j])&set(g[fold!=j]) for j in range(1,6)),'fold grouping')
 rp=rdir/PREV/'MIMIC_MIMIC_trained_PREDICTIONS_LOCAL_ONLY.npz';fp=rdir/PREV/'MIMIC_ROWS_LOCAL_ONLY.npz';
 with np.load(fp,allow_pickle=False) as z:need(np.array_equal(z['rid'].astype(str),ids) and np.array_equal(z['fold'],fold) and np.array_equal(z['time'],t) and np.array_equal(z['status'],s),'prior row/fold mismatch')
 with np.load(rp,allow_pickle=False) as z:
  need(np.array_equal(z['rid'].astype(str),ids) and np.array_equal(z['time'],t) and np.array_equal(z['status'],s),'prior prediction identity');pred={k:z[k] for k in ('base32','cardiac36')}
 refs={(r['model'],int(r['day'])):r for r in rows(parent['METRICS.csv']) if r['database']=='MIMIC' and r['scope']=='MIMIC_trained'};checks=0
 for k,p in pred.items():
  need(p.shape==Y.shape and np.isfinite(p).all() and ((p>=0)&(p<=1)).all() and (np.diff(p,axis=1)>=-1e-10).all(),'probability integrity')
  for j in range(7):
   met=n.metrics(Y[:,j],p[:,j]);need(all(abs(float(refs[k,j+1][x])-v)<1e-9 for x,v in met.items()),'prior metric mismatch');checks+=1
 Z=np.array([[b.num(base[i][x]) for x in b.P] for i in ids],float);need(Z.shape==(5696,32),'32 shape')
 # Re-use verified raw biomarker features and strict support evidence.
 bp=json.loads((qdir/h.BIO/'PROVENANCE_LOCAL_ONLY.json').read_text());br=rdir/h.BIO/'MIMIC_LOCAL_ONLY.csv';bf=rdir/h.BIO/'MIMIC_FEATURES_LOCAL_ONLY.csv';pin(br,bp[str(br)]);pin(bf,bp[str(bf)]);fr,_=f.frozen(f.locate(root),'MIMIC');_,_,ft=bio.summarize(rows(br.read_bytes()),fr,'MIMIC');need(bio.csvbytes(ft)==bf.read_bytes(),'biomarker regeneration');B=h.features(rows(bf.read_bytes()),ids,'MIMIC')
 sp=rdir/SUP/'MIMIC_SUPPORT_FEATURES_LOCAL_ONLY.csv';support=readzip(folder/SUPZIP);pin(sp,json.loads(support['QC.json'])['checks']['MIMIC']['wide_sha256']);sr=b.index(b.read(sp),'study_row_id')
 ep=rdir/END/'MIMIC_LOCAL_ONLY.csv';epv=json.loads((qdir/END/'PROVENANCE_LOCAL_ONLY.json').read_text());pin(ep,epv[str(ep)]);er=b.index(b.read(ep),'rid');A=context(er,sr,ids);ev=rows(readzip(folder/ENDZIP)['CARDIAC_EVIDENCE.csv']);ref={r['metric']:r for r in ev if r['database']=='MIMIC' and r['horizon_hours']=='48'};need(int(A[:,0].sum())==int(ref['hf_prior_discharge_code']['count']) and int(A[:,1].sum())==int(ref['pci_pre_t0_date']['count']),'historical context coverage')
 need(np.all(np.isnan(A[:,2])|(A[:,2]<=Z[:,2]+.02)) and np.all(np.isnan(A[:,3])|(A[:,3]<=Z[:,2]+.02)),'support exceeds T0 stay duration');X=matrices(Z,A,B);sources.update({str(p):sha(p) for p in (ip,lp,rp,fp,br,bf,sp,ep,prev/'MIMIC_OOF_FOLD_LOCAL_ONLY.npy')})
 stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f');run='V26_CARDIAC_CONTEXT_'+stamp;qc,res,code,back=[root/x/run for x in ('07_QC','06_ANALYSIS_RESULTS','05_ANALYSIS_CODE','99_ARCHIVE/CONTROL_SNAPSHOTS')];controls=['CHANGELOG.md','PROJECT_STATE.md','NEXT_ACTIONS.md','RESEARCH_DECISIONS.md','EVIDENCE_REGISTER.csv'];reg=rows((ctrl/controls[-1]).read_bytes());need(reg and list(reg[0])==f.FIELDS and all((ctrl/x).is_file() for x in controls),'control schema')
 for d in (qc,res,code,back):d.mkdir(parents=True,exist_ok=False)
 shutil.copy2(__file__,code/Path(__file__).name);fits=[]
 for name,V in X.items():
  p=np.full(Y.shape,np.nan)
  for j in range(1,6):
   tr=fold!=j;va=~tr;print(name,'fold',j,flush=True)
   with threadpool_limits(limits=2):fn,pars,ok,it=m.train_model(V[tr],t[tr],s[tr]);p[va]=fn(V[va])
   need(ok,'nonconvergence '+name);joblib.dump(pars,res/f'{name}_fold{j}_LOCAL_ONLY.joblib');fits.append(dict(model=name,fold=j,iterations=it))
  need(np.isfinite(p).all(),'missing prediction');pred[name]=p
 np.savez_compressed(res/'MIMIC_CONTEXT_PREDICTIONS_LOCAL_ONLY.npz',rid=np.array(ids),fold=fold,time=t,status=s,**pred);np.savez_compressed(res/'MIMIC_CONTEXT_FEATURES_LOCAL_ONLY.npz',rid=np.array(ids),base=Z,context=A,biomarkers=B)
 perf=[];ci=[];pairs=[(k,'base32') for k in X]+[('context36','HF_vaso35'),('context_biomarker40','context36'),('context_biomarker40','cardiac36')]
 for j in range(7):
  pv={k:p[:,j] for k,p in pred.items()};y=Y[:,j]
  for k,p in pv.items():perf.append(dict(day=j+1,model=k,**n.metrics(y,p)))
  if j in (1,6):ci.extend(dict(day=j+1,**v) for v in n.paired(y,pv,g,pairs,1000))
 cover=[]
 for j,k in enumerate(('prior_HF_code','PCI_date_before_T0','closed_vaso_hours','hours_since_closed_vaso_end')):
  v=A[:,j];cover.append(dict(feature=k,n=len(v),available=int(np.isfinite(v).sum()),positive_record=int(np.sum(v==1)) if j<2 else '',coverage=float(np.isfinite(v).mean())))
 # Preserve original specialty evidence separately, without pretending comparable folds or definitions.
 with zipfile.ZipFile(folder/CORE) as z:old=z.read('Manuscript/Cardiac_extension_metrics.csv');oldci=z.read('Manuscript/Cardiac_extension_paired_CI.csv')
 oldrows=[r for r in rows(old) if r['day'] in ('2','7')];need(bool(oldrows),'historical cardiac result missing');historical=cb(oldrows)
 summary=dict(run_id=run,archives_matched=len(index),prior_metric_rows_checked=checks,fit_count=len(fits),performance_rows=len(perf),paired_rows=len(ci),bootstrap=1000,formal_release_changed=False,temporal_signoff_pending=64,lvef_refit=False,rhythm_refit=False)
 note=f'\n\n## {run}\n- MIMIC同折心血管背景扩展：既往HF编码、PCI完整日期证据、严格已结束升压药区间及标志物；{len(fits)}次拟合，{len(perf)}组性能，{len(ci)}组配对区间。PCI回顾性日期证据非实时可用性证明；LVEF/心律失常既有结果保留，未重新拟合。原正式死亡模型不变。结果：{qc.relative_to(root)}。\n- 下一步：有针对性绑定原LVEF、心律失常、PCI和尿量输入；比较专科块的增量价值，随后集中推进跨医院泛化、论文及最终证据裁决。64条历史生成链待签署。\n'
 hand=parent['HANDOVER_CHECKPOINT.md'].decode()+note+'\n'+'\n'.join(f'- D{r["day"]} {r["model"]}: AUROC={r["auroc"]:.5f}, Brier={r["brier"]:.5f}' for r in perf if r['day'] in (2,7))+'\n'
 files={'FEATURE_COVERAGE.csv':cb(cover),'METRICS.csv':cb(perf),'PAIRED_CI.csv':cb(ci),'FIT_QC.csv':cb(fits),'HISTORICAL_CARDIAC_METRICS_SEPARATE.csv':historical,'KNOWN_AGGREGATE_ARCHIVES.csv':cb(index),'QC.json':json.dumps(summary,indent=2).encode(),'METHODS.md':METHOD.encode(),'HANDOVER_CHECKPOINT.md':hand.encode()}
 for k,v in files.items():(qc/k).write_bytes(v)
 (qc/'PROVENANCE_LOCAL_ONLY.json').write_text(json.dumps(sources,indent=2));(qc/'HISTORICAL_CARDIAC_PAIRED_SEPARATE.csv').write_bytes(oldci)
 target=folder/f'AMI_STEP_CARDIAC_CONTEXT_{stamp}.zip'
 with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
  for k,v in files.items():z.writestr(k,v)
  z.writestr('MANIFEST.json',json.dumps(dict(run_id=run,files={k:hashlib.sha256(v).hexdigest() for k,v in files.items()}),indent=2))
 readzip(target)
 for k in controls:shutil.copy2(ctrl/k,back/k)
 for k in controls[:4]:atomic(ctrl/k,(ctrl/k).read_bytes()+note.encode())
 reg.append(dict(zip(f.FIELDS,[run,'MIMIC心血管背景增量预测','MIMIC','5696','同折32项与专科背景扩展',str((qc/'QC.json').relative_to(root)),str((code/Path(__file__).name).relative_to(root)),'MIMIC-IV v3.1',datetime.now().date().isoformat(),'EXECUTED','冻结队列、来源及历史指标核验；探索性','V26','PCI日期回顾性；LVEF及心律失常未重拟合'])))
 atomic(ctrl/controls[-1],cb(reg));hd=root/'90_HANDOVER'/f'RESEARCH_HANDOVER_{stamp}.md';hd.parent.mkdir(exist_ok=True);hd.write_text(hand);subprocess.run([sys.executable,str(ctrl/'scripts'/'ami_manage.py'),'manifest','--root',str(root)],check=True);print('检查披露后上传：',target,flush=True)
 if sys.platform=='darwin':subprocess.run(['open','-R',str(target)],check=False)
if __name__=='__main__':main()
