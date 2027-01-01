#!/usr/bin/env python3
"""V26 blood gas mapping correction, pre-T0 oxygen pairing feasibility, local only."""
import argparse, bisect, collections, csv, hashlib, importlib.util, io, json, math, pathlib, re, shutil, subprocess, sys, zipfile
from datetime import datetime
P=pathlib.Path
PREV='V26_CLINICAL_BENCHMARK_20261210_010615_335356'
END='V26_ENDPOINT_20261209_202111_848551'
EXPECTED='5e5a7f9adfa19113692954bb8f2e0fd792b10a6532825d3da79a369521ab0f2e'
METHOD='''保持V26及T0不变。纠正MIMIC-IV标本类型映射：官方bg.sql使用52033，动脉标本ART.（同时识别明确arterial/arterial blood/ART拼写）；50800只作历史编码审计，不独立确认动脉标本。按非空specimen_id分组，要求气体和标本类型记录时间一致、采样与入库均不晚于T0，排除同标本冲突。eICU沿用labtypeid=7、同offset候选分组，不能保证动脉标本或同标本。PaO2、PaCO2仅接受mmHg和0至800范围；FiO2只接受21–100%或0.21–1。优先同标本/同offset明确FiO2；若缺少有效值且无冲突，使用血气前最近一次有效呼吸监测FiO2（同一时点冲突不使用），分别考察0、1、2小时，绝不使用血气采样后的FiO2；不同时间窗独立汇报。仅有匹配不证明真实吸入氧浓度恒定，不默认21%，不将SpO2当PaO2。计算各组件及GCS候选联合覆盖率，最新血气/匹配值保留本地。未计算正式SWIFT/SOFA，GCS来源时序、ICU入科来源和呼吸支持状态仍需核验。复核APACHE IV/IVa实际同病例一致性，不新拟合。上一轮血气零覆盖率为待纠正的提取结果；APACHE结果保持不变。参考 https://github.com/MIT-LCP/mimic-code/blob/main/mimic-iv/concepts_postgres/measurement/bg.sql ; https://github.com/MIT-LCP/mimic-code/blob/main/mimic-iv/concepts_postgres/firstday/first_day_bg_art.sql 。'''
def load(p):
 s=importlib.util.spec_from_file_location(p.stem,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def num(x):
 try:
  v=float(x);return v if math.isfinite(v) else None
 except (TypeError,ValueError):return None
def fio(v):
 v=num(v)
 if v is None:return None
 if .21<=v<=1:return v
 if 21<=v<=100:return v/100
 return None
def gas(v,unit):
 v=num(v);return v if v is not None and 0<v<=800 and re.sub(r'\s+','',str(unit).lower())=='mmhg' else None
def hkey(x):return round(x,8)
def arterial(x):return re.sub(r'\s+',' ',x.strip().lower()).rstrip('.') in ('art','arterial','arterial blood')
def collect(k,raw,eligible):
 groups=collections.defaultdict(list);cat=collections.Counter();reject=collections.Counter()
 for r in raw:
  rid=int(r['rid']);h=num(r['hours_before_t0'])
  if rid not in eligible or h is None or h<0:continue
  if k=='MIMIC':
   item=int(r['itemid']);spec=r['specimen_id'].strip()
   if item in (50800,52033):cat[(str(item),r['value'].strip())]+=1
   if not spec:reject['missing_specimen_id']+=1;continue
   groups[rid,spec].append((h,r))
  else:
   if r['labtypeid']!='7':continue
   if r['label'] not in ('pao2','po2','paco2','pco2','fio2'):continue
   if not r['labresultoffset'].strip():reject['missing_offset']+=1;continue
   groups[rid,r['labresultoffset']].append((h,r))
 out=collections.defaultdict(list)
 for (rid,_),rows in groups.items():
  hs={hkey(h) for h,r in rows}
  if len(hs)!=1:reject['inconsistent_sampling_time']+=1;continue
  h=next(iter(hs));vals=collections.defaultdict(set)
  if k=='MIMIC':
   types={r['value'].strip() for _,r in rows if int(r['itemid'])==52033 and r['value'].strip()}
   if not types or not all(arterial(x) for x in types):reject['no_unambiguous_52033_arterial_type']+=1;continue
  for _,r in rows:
   if k=='MIMIC':
    name={50816:'fio2',50818:'paco2',50821:'pao2'}.get(int(r['itemid']));v=r['valuenum'];unit=r['valueuom']
   else:
    name={'pao2':'pao2','po2':'pao2','paco2':'paco2','pco2':'paco2','fio2':'fio2'}.get(r['label']);v=r['val'];unit=r['unit']
   if not name:continue
   value=fio(v) if name=='fio2' else gas(v,unit)
   if value is not None:vals[name].add(value)
  if any(len(vals[x])>1 for x in ('pao2','paco2','fio2')):reject['conflicting_valid_measurement']+=1;continue
  v={x:next(iter(vals[x])) if len(vals[x])==1 else None for x in ('pao2','paco2','fio2')}
  if v['pao2'] is not None or v['paco2'] is not None:out[rid].append((h,v))
 return out,cat,reject
def charts(raw,eligible):
 d=collections.defaultdict(lambda:collections.defaultdict(set))
 for r in raw:
  rid=int(r['rid']);h=num(r['hours_before_t0']);v=fio(r['val'])
  if rid in eligible and h is not None and h>=0 and v is not None:d[rid][hkey(h)].add(v)
 return {rid:(sorted(x),x) for rid,x in d.items()}
def matched(h,v,chart,maxlag):
 if v['fio2'] is not None:return v['fio2'],'same_sample_or_offset'
 if maxlag is None or chart is None:return None,''
 ts,vs=chart;j=bisect.bisect_left(ts,h-1e-8)
 if j>=len(ts) or ts[j]-h>maxlag+1e-8 or len(vs[ts[j]])!=1:return None,''
 return next(iter(vs[ts[j]])),'prior_chart'
def summarize(k,eligible,base,gs,cs):
 results=[];local=[]
 for window in (24,None):
  for lag in (None,0,1,2):
   counts=collections.Counter();label='same_only' if lag is None else f'prior_{lag}h';w='24h' if window else 'icu'
   for rid in sorted(eligible):
    g=[(h,v) for h,v in gs.get(rid,[]) if window is None or h<=window+1e-8]
    pf=[];co=[];same=[]
    for h,v in g:
     if v['paco2'] is not None:co.append((h,v['paco2']))
     f,source=matched(h,v,cs.get(rid),lag)
     if v['pao2'] is not None and f is not None:
      pf.append((h,v['pao2']/f,source))
      if v['paco2'] is not None:same.append(h)
    if any(v['pao2'] is not None for _,v in g):counts['pao2']+=1
    if co:counts['paco2']+=1
    # Ties at most recent time with contradictory values are not resolved arbitrarily.
    def last(x):
     if not x:return None
     first=min(v[0] for v in x);same=[v for v in x if v[0]==first]
     return same[0] if len({v[1:] for v in same})==1 else None
    lp=last(pf);lc=last(co);gcs=num(base[rid]['gcs_last24h']);gvalid=gcs is not None and 3<=gcs<=15
    if lp:counts['pf']+=1;counts['pf_'+lp[2]]+=1
    if lp and lc:counts['pf_and_paco2']+=1
    if same:counts['same_gas_pf_and_paco2']+=1
    if lp and lc and gvalid:counts['pf_paco2_gcs_candidate']+=1
    if lp or lc:local.append(dict(database=k,rid=rid,window=w,rule=label,pf=lp[1] if lp else '',pf_hours_before_t0=lp[0] if lp else '',pf_source=lp[2] if lp else '',paco2=lc[1] if lc else '',paco2_hours_before_t0=lc[0] if lc else '',gcs_candidate=gcs if gvalid else ''))
   for f in ('pao2','paco2','pf','pf_same_sample_or_offset','pf_prior_chart','pf_and_paco2','same_gas_pf_and_paco2','pf_paco2_gcs_candidate'):
    results.append(dict(database=k,window=w,rule=label,feature=f,n=len(eligible),covered=counts[f],fraction=counts[f]/len(eligible)))
 return results,local

def main():
 a=argparse.ArgumentParser();a.add_argument('--root',type=P,default=P.home()/'Desktop/AMI_STEP_MASTER_20261206');a.add_argument('--mimic-db',default='mimiciv');a.add_argument('--host',default='localhost');a.add_argument('--port',default='5432');a.add_argument('--user',default='postgres');a=a.parse_args();root=a.root.expanduser().resolve();ctrl=root/'00_PROJECT_CONTROL';prev=root/'07_QC'/PREV;rawdir=root/'06_ANALYSIS_RESULTS'/PREV
 c=load(root/'05_ANALYSIS_CODE'/PREV/'AMI_STEP_clinical_benchmark_next.py');m=load(root/'05_ANALYSIS_CODE'/END/'AMI_STEP_full_endpoint_audit_V2.py');b=load(root/'05_ANALYSIS_CODE'/c.PREV/'AMI_STEP_benchmark_source_audit.py');assert c.sha(prev/'QC.json')==EXPECTED
 for x in json.loads((prev/'PROGRESS.json').read_text()):
  assert c.sha(rawdir/f"{x['database']}_{x['source']}_LOCAL_ONLY.csv")==x['raw_sha256']
 prov=json.loads((root/'07_QC'/c.FIRST/'SOURCE_PROVENANCE_LOCAL_ONLY.json').read_text());src=m.locate(root);stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f');run='V26_BLOODGAS_CORRECTION_'+stamp
 sql,code,res,qc=[root/x/run for x in ('04_SQL','05_ANALYSIS_CODE','06_ANALYSIS_RESULTS','07_QC')]
 for p in (sql,code,res,qc):p.mkdir(parents=True,exist_ok=False)
 shutil.copy2(__file__,code/P(__file__).name);(qc/'METHODS.md').write_text(METHOD+'\n',encoding='utf-8');allrows=[];rejections=[];apache=[];progress=[]
 try:
  for k in ('MIMIC','eICU'):
   f,v=m.frozen(src,k);ip=root/'06_ANALYSIS_RESULTS'/c.FIRST/f'{k}_INPUT_LOCAL_ONLY.csv';lp=root/'06_ANALYSIS_RESULTS'/c.LABEL/f'{k}_SECONDARY_LABELS_LOCAL_ONLY.csv';assert c.sha(ip)==prov['hashes'][k] and c.sha(lp)==prov['label_hashes'][k]
   br=c.read(ip);keys={x.lower().strip():x for x in br[0]};rk=next(keys[x] for x in ('study_row_id','rid','row_id') if x in keys);base={int(float(r[rk])):{key:r[col] for key,col in keys.items()} for r in br};ls=c.read(lp);eligible={int(r['study_row_id']) for r in ls if r['evaluable']=='1'};assert len(base)==len(ls)==m.N[k] and set(base)=={r['rid'] for r in f} and len(eligible)==(5696 if k=='MIMIC' else 4918)
   anchors={int(r['rid']):r for r in c.read(rawdir/f'{k}_ANCHORS_LOCAL_ONLY.csv')};assert set(anchors)==set(base) and all(abs(float(anchors[i]['duration'])-float(base[i]['icu_hours_at_t0']))<=.017 for i in anchors)
   if k=='MIMIC':
    q=dict(c.queries(k,v))['ABG'].replace('50800,50816,50818,50821','50800,52033,50816,50818,50821');assert '52033' in q
    psql=[m.psql_path(),'-X','-w','-q','--csv','-v','ON_ERROR_STOP=1','-h',a.host,'-p',a.port,'-U',a.user];print('MIMIC 修正标本编码，只读查询',flush=True);sp=sql/'MIMIC_ABG_CORRECTED.sql';op=res/'MIMIC_ABG_CORRECTED_LOCAL_ONLY.csv';raw=c.query(psql,a.mimic_db,sp,op,q);progress.append(dict(source='MIMIC_ABG_CORRECTED',rows=len(raw),sql_sha256=c.sha(sp),raw_sha256=c.sha(op)));c.js(qc/'PROGRESS.json',progress)
    assert all('specimen' in r['label'].lower() for r in raw if int(r['itemid'])==52033)
   else:
    raw=c.read(rawdir/'eICU_LAB_LOCAL_ONLY.csv');scores,_=c.apache_rows(c.read(rawdir/'eICU_APACHE_LOCAL_ONLY.csv'),{i for i in eligible if float(base[i]['icu_hours_at_t0'])>=24})
    for field in ('apachescore','acutephysiologyscore','predictedhospitalmortality'):
     x=scores['iv',field];y=scores['iva',field];common=set(x)&set(y);apache.append(dict(field=field,iv_valid=len(x),iva_valid=len(y),both=len(common),same_value=sum(x[i]==y[i] for i in common),iv_only=len(set(x)-set(y)),iva_only=len(set(y)-set(x))))
   assert all(int(r['rid']) in base for r in raw);gs,cat,reject=collect(k,raw,eligible);cs=charts(c.read(rawdir/f'{k}_FIO2_LOCAL_ONLY.csv'),eligible);rows,local=summarize(k,eligible,base,gs,cs);allrows+=rows;rejections.extend(dict(database=k,reason=key,groups_or_rows=n) for key,n in sorted(reject.items()));c.write(res/f'{k}_GAS_MATCH_LOCAL_ONLY.csv',local,['database','rid','window','rule','pf','pf_hours_before_t0','pf_source','paco2','paco2_hours_before_t0','gcs_candidate']);c.write(res/f'{k}_SPECIMEN_CODES_LOCAL_ONLY.csv',[dict(itemid=i,value=s,records=n) for (i,s),n in sorted(cat.items())],['itemid','value','records']);print(k,'覆盖率计算完成',flush=True)
 except BaseException as e:
  c.js(qc/'FAILED.json',{'status':'INCOMPLETE','error_type':type(e).__name__});print('保留已完成文件：',qc,flush=True);raise
 c.write(qc/'GAS_COVERAGE.csv',allrows);c.write(qc/'GAS_REJECTIONS.csv',rejections,['database','reason','groups_or_rows']);c.write(qc/'APACHE_VERSION_AGREEMENT.csv',apache);c.js(qc/'QC.json',dict(run_id=run,parent=PREV,coverage_rows=len(allrows),frozen={'MIMIC':5696,'eICU':4923},evaluable={'MIMIC':5696,'eICU':4918},swift_reconstructed=False,sofa_reconstructed=False,manual_review_pending=64))
 files=['CHANGELOG.md','PROJECT_STATE.md','NEXT_ACTIONS.md','RESEARCH_DECISIONS.md','EVIDENCE_REGISTER.csv'];back=root/'99_ARCHIVE'/'CONTROL_SNAPSHOTS'/run;back.mkdir(parents=True,exist_ok=False)
 for fn in files:shutil.copy2(ctrl/fn,back/fn)
 note=f'\n\n## {datetime.now().isoformat(timespec="seconds")} {run}\n- 纠正MIMIC标本类型52033及ART.编码，完成双库血气与前序FiO2配对覆盖率及APACHE版本一致性核查。结果 {qc.relative_to(root)}。旧零覆盖率不作临床结论。\n- 下一步：原32项来源与时序审查、评分完整组件核验；未重建完整评分或改变正式模型与发布指针。\n'
 for fn in files[:4]:p=ctrl/fn;b.atomic(p,p.read_text(encoding='utf-8-sig').rstrip()+note)
 reg=ctrl/files[-1];rows=c.read(reg);assert list(rows[0])==b.FIELDS;rows.append(dict(zip(b.FIELDS,[run,'血气标本映射纠正及FiO2配对覆盖','MIMIC/eICU','5696/4918',f'{len(allrows)}组组件覆盖；APACHE版本核验',str((qc/'QC.json').relative_to(root)),str((code/P(__file__).name).relative_to(root)),'MIMIC-IV v3.1/eICU-CRD v2.0',datetime.now().date().isoformat(),'EXECUTED','冻结队列及来源校验；候选配对，完整评分未重建','V26','旧MIMIC血气零覆盖率待纠正；正式发布不变'])));buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=b.FIELDS);w.writeheader();w.writerows(rows);b.atomic(reg,'\ufeff'+buf.getvalue())
 names=['METHODS.md','QC.json','GAS_COVERAGE.csv','GAS_REJECTIONS.csv','APACHE_VERSION_AGREEMENT.csv'];target=root/'98_EXPORT'/f'AMI_STEP_BLOODGAS_CORRECTION_{stamp}.zip'
 with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
  for fn in names:z.write(qc/fn,fn)
  z.writestr('MANIFEST.json',json.dumps({'run_id':run,'files':{fn:c.sha(qc/fn) for fn in names}},indent=2))
 with zipfile.ZipFile(target) as z:assert z.testzip() is None
 subprocess.run([sys.executable,str(ctrl/'scripts'/'ami_manage.py'),'manifest','--root',str(root)],check=True);print('完成，检查后上传：',target,flush=True)
 if sys.platform=='darwin':subprocess.run(['open','-R',str(target)],check=False)
if __name__=='__main__':main()
