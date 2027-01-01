from pathlib import Path
import sys,json,csv,zipfile,io,openpyxl,math
from plot_s03 import read,FULL
B=Path('r74_build/AMI_STEP_R7_4_SWIFT_INTEGRATED_20261223')
receipt=next(Path('upload').glob('*FIXED*'))
rows,q=read(receipt)
wbpath=next((B/'SUBMISSION/SUPPLEMENTARY_TABLES').glob('*.xlsx'))
s=openpyxl.load_workbook(wbpath,read_only=True)['Table_S05']
old=list(s.values)
key={(p['model'],int(p['day']),FULL[p['feature']]):p for p in rows};assert len(key)==245
for i in list(range(4,58))+list(range(62,78)):
 r=old[i]
 if i<58:m='EN27';d=int(r[0]);f=r[1];a,signed,rank=r[2:5]
 else:m='EN8';d=int(r[1]);f=r[2];a,signed,half,n=r[3:7]
 v=key[(m,d,f)]
 assert math.isclose(float(a),float(v['mean_abs_shap']),rel_tol=5.1e-6,abs_tol=1e-12),(i,a,v)
 assert math.isclose(float(signed),float(v['mean_shap']),rel_tol=5.1e-6,abs_tol=1e-12),(i,signed,v)
 if i<58: assert int(rank)==int(v['rank'])
 else:assert math.isclose(float(half),float(v['mean_absolute_half_difference']),rel_tol=5.1e-6,abs_tol=1e-12) and int(n)==int(v['n_explained'])
print('Original workbook display: 70/70 endpoint rows verified')
TITLE='Supplementary Table S5. Global probability-scale SHAP attribution from day 1 through day 7'
NOTE='Mean absolute SHAP denotes average contribution magnitude; mean signed SHAP retains direction. Values are on the probability scale (multiply by 100 for percentage points). Rank is within model and horizon. Mean absolute half difference summarizes the difference between two halves of the permutation approximation; it is not a confidence interval. Each global estimate is based on 256 MIMIC-IV development stays and 32 model-specific background stays.'
HEAD=['Day','Predictor','Mean absolute SHAP','Mean signed SHAP','Rank','Mean absolute half difference','N explained']
out=[dict(kind='title',values=[TITLE]),dict(kind='blank',values=[])]
for m,k,part in [('EN27',27,'A'),('EN8',8,'B')]:
 out += [dict(kind='section',values=[f'Part {part}. {m} ({k} predictors)']),dict(kind='header',values=HEAD)]
 for r in sorted((p for p in rows if p['model']==m),key=lambda p:(int(p['day']),int(p['rank']))):
  out.append(dict(kind='body',values=[int(r['day']),FULL[r['feature']],float(r['mean_abs_shap']),float(r['mean_shap']),int(r['rank']),float(r['mean_absolute_half_difference']),int(r['n_explained'])]))
 if m=='EN27':out.append(dict(kind='blank',values=[]))
out.append(dict(kind='note',values=[NOTE]))
Path('r75_shap/rows.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
Path('r75_shap/actual_rows.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
print('New table',len(out),'rows; 245 records')
