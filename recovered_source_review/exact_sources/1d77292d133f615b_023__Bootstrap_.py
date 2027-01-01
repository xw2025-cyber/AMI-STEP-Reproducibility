# -*- coding: utf-8 -*-
"""Run after stopping/finishing workers; inspect every finished batch; no imputation of missing runs."""
from pathlib import Path
import json,csv,hashlib,collections
import numpy as np
R=Path(__file__).resolve().parent; O=R/'正式结果';O.mkdir(exist_ok=True)
files=sorted((R/'Bootstrap_批次').glob('B_*.csv'))
allrows=[]
for f in files:
 with open(f,encoding='utf-8-sig',newline='') as fh:
  allrows.extend(list(csv.DictReader(fh)))
assert len({int(x['bootstrap_id']) for x in allrows})==len(allrows),'DUPLICATE bootstrap ids'
rows=sorted(allrows,key=lambda z:int(z['bootstrap_id']))
assert all(int(r['events_D7'])>0 for r in rows)
orig=json.loads((R/'04_开发集选参规则和表观拟合.json').read_text(encoding='utf-8'))
auc_opt=np.array([float(r['optimism_auc_D7']) for r in rows]);brier_opt=np.array([float(r['optimism_brier_D7']) for r in rows])
summary={'n_replicates_actually_completed':len(rows),'requested_replicates':1000,'completed_ids_first_last':[int(rows[0]['bootstrap_id']),int(rows[-1]['bootstrap_id'])], 'completed_ids_exact':[int(r['bootstrap_id']) for r in rows], 'success_final_fit':sum(int(r['final_converged']) for r in rows),'success_all_internal_cv':sum(int(r['all_cv_converged']) for r in rows),'selection_rule':'2fold MIN mean Brier D1-D7, four prespecified lambda/l1_ratio candidates, refitted in every resample','development_cohort_n':5696,'development_death7_n':175,'original_apparent_auc_D7':orig['apparent_D7_AUROC'],'mean_bootstrap_optimism_auc_D7':float(np.mean(auc_opt)),'optimism_corrected_auc_D7':float(orig['apparent_D7_AUROC']-auc_opt.mean()),'original_apparent_brier_D7':orig['apparent_D7_Brier'],'mean_bootstrap_optimism_brier_D7':float(np.mean(brier_opt)),'optimism_corrected_brier_D7':float(orig['apparent_D7_Brier']+brier_opt.mean()),'nonzero_features_median':float(np.median([int(r['selected_clinical_variables']) for r in rows])),'nonzero_features_IQR':np.percentile([int(r['selected_clinical_variables']) for r in rows],[25,75]).tolist(),'hyperparameter_counts':dict(collections.Counter((r['lambda'],r['l1_ratio']) for r in rows).__str__() if False else {f"lambda={l},L1={q}":int(v) for (l,q),v in collections.Counter((r['lambda'],r['l1_ratio']) for r in rows).items()}),'notes':['The original model is selected with the SAME 2-fold inner selection criterion as each bootstrap repetition.','Mean optimism for fixed hyperparameter *grid* includes re-selection and refit for each replicate.','Only final optimizer and all inner folds that converged are labeled valid; failures must be evaluated.','Bootstrap optimism corrected estimates are NOT out-of-fold metrics or external validation, and are not compared directly with AUROC of eICU to choose a model.','If repeats<1000, this is an interim result; never label 1000 completed.']}
(O/'09_全流程Bootstrap_已完成批次原始数据.csv').write_text('',encoding='utf-8')
with (O/'09_全流程Bootstrap_已完成批次原始数据.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
(O/'10_全流程Bootstrap_按实完成数报告.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in summary.items() if k!='completed_ids_exact'},ensure_ascii=False,indent=2))
