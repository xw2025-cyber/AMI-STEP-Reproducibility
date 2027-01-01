from pathlib import Path
from datetime import datetime, timezone
import ast, csv, hashlib, io, json, shutil, subprocess, zipfile

ROOT_NAME = 'AMI_STEP_MASTER_20261206'
PREFIX = 'V26_CLINICAL_BASELINE_REUSE_'
MANAGER = '05_ANALYSIS_CODE/V26_URINE_EXTERNAL_CANDIDATE_20261211_013023_327108/AMI_STEP_urine_external_candidate.py'
MANAGER_SHA = '2740c0560d727bd75192be79a6eb3d73dfbc3902287c6983443a1e73c050830f'
SOURCES = {'formal': ('09_TABLES/V26_MANUSCRIPT_FIGURE_TABLE_20261211_024526_893953/Table1_full32_WORKING.csv', '724ad0ba0f58175b1c67c5e24afc528b562134b515089649e606c818405ab58d'), 'cat': ('09_TABLES/V26_DEMOGRAPHIC_INCREMENT_20261211_032500_856353/EXTENDED_BASELINE_CATEGORICAL.csv', 'e6e0785fa246fb48a8235f3870879ab45f14753e4d05aca1cc90f4143adcb82e'), 'num': ('09_TABLES/V26_DEMOGRAPHIC_INCREMENT_20261211_032500_856353/EXTENDED_BASELINE_CONTINUOUS.csv', '0306645f8213d02abe0886c00a136b926085bf4d9bab91ee555828e47433f20c'), 'race': ('09_TABLES/V26_DEMOGRAPHIC_INCREMENT_20261211_032500_856353/RACE_SUBGROUP_METRICS.csv', 'a0565822225d22ac8f36a6536a09ac8cab746990d381da58b44f6966d3d4a4ed'), 'race_ci': ('09_TABLES/V26_DEMOGRAPHIC_INCREMENT_20261211_032500_856353/RACE_SUBGROUP_D7_CI.csv', 'a09d543cbe86ac335aa1f48af3b49eebebafe724c6f5d16e93bd5897a4c23b82'), 'anth': ('09_TABLES/V26_ANTHROPOMETRY_DICTIONARY_INCREMENT_20261211_100032_073826/ANTHROPOMETRY_NEW_COVERAGE.csv', '3c84ac1187f98ac6c311f550821bd3679443b32e0902457ea298fd68b2e5503c'), 'cardiac': ('07_QC/V26_CARDIAC_ANCHOR_REPAIR_20261211_011854_251284/FEATURE_COVERAGE.csv', '0818df46e44f919860df455210aa0ebdb955d8818f2cbd57e616f9a0c145ed1e'), 'protocol': ('07_QC/V26_ANTHROPOMETRY_DICTIONARY_INCREMENT_20261211_100032_073826/CROSS_WINDOW_REUSE_PROTOCOL.md', '8db06037e0581e95029d339cfd1653325849b565a76dd750d0a745633feb9c25'), 'support': ('07_QC/V26_SUPPORT_INTERVAL_V2_20261210_003319_046792/SUPPORT_EVIDENCE.csv', '063a537bf578ce20562796228ed93b0d8285fb3a660ec5d6082ac7d5477505cc'), 'support_methods': ('07_QC/V26_SUPPORT_INTERVAL_V2_20261210_003319_046792/METHODS.md', 'f144894863d81e853c09bc21e46cefc6f9bd3fbc888646acde2379ec002d023c'), 'reconciliation': ('07_QC/V26_SUPPORT_HARMONIZATION_20261210_004643_750391/SOURCE_RECONCILIATION.csv', '1e85c6bbfde90ef88355cccabac852637273549214aee3d5d6077820fb7ab0d6'), 'harmonization_methods': ('07_QC/V26_SUPPORT_HARMONIZATION_20261210_004643_750391/METHODS.md', 'e2d226ea45cc756e582bff3ceb935fda470e71153a54cb4f38f341c9ccac2545'), 'sofa': ('07_QC/V26_SUPPORT_HARMONIZATION_20261210_004643_750391/MIMIC_SOFA_BENCHMARK.csv', '3eca2909894f859f159e78d0fbce082f7c7db079c0ae3882b67627368ad3895f')}

def read_csv(b):
    return list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))

def write_csv(p, rows):
    assert rows
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def prepare(data):
    out=[]
    def row(section,variable,field,a,b,ma='',mb='',smd='',note='',source=''):
        out.append(dict(section=section,characteristic=variable,field=field,MIMIC_n5696=a,eICU_n4923=b,MIMIC_missing_pct=ma,eICU_missing_pct=mb,SMD_eICU_minus_MIMIC=smd,definition_note=note,source=source))
    def val(d): return f"{float(d['median']):.2f} [{float(d['q1']):.2f}, {float(d['q3']):.2f}]"
    def pct(n,N): return f'{100*int(float(n))/int(float(N)):.2f}'
    f=read_csv(data['formal']); assert len(f)==32
    def formal(x,section):
        row(section,x['Predictor']+' ('+x['Candidate reporting unit']+')',x['Field'],x['MIMIC (n=5696)'],x['eICU (n=4923)'],x['MIMIC missing (%)'],x['eICU missing (%)'],x['SMD'],x['Unit status'],SOURCES['formal'][0])
    for x in f[:2]: formal(x,'01 Demographics')
    cats=read_csv(data['cat']); rc=[x for x in cats if x['variable']=='race_group']; assert len(rc)==12
    for db,N in [('MIMIC',5696),('eICU',4923)]: assert sum(int(x['n']) for x in rc if x['database']==db)==N
    for k in ['White recorded','Black recorded','Asian recorded','Hispanic/Latino recorded','Other/mixed recorded','Unknown/not recorded']:
        a,b=[next(x for x in rc if x['database']==db and x['category']==k) for db in ['MIMIC','eICU']]
        fmt=lambda x:f"{x['n']} ({float(x['pct']):.2f}%)"
        row('01 Demographics','Race/ethnicity: '+k,'race_group',fmt(a),fmt(b),note='Recorded categories; unknown explicitly included; not genetic ancestry.',source=SOURCES['cat'][0])
    anth={x['variable']:x for x in read_csv(data['anth'])}; num={x['variable']:x for x in read_csv(data['num']) if x['database']=='eICU'}
    for name,ak,bk in [('Height (cm)','height_cm_dictionary_increment','height_cm'),('Weight (kg)','weight_kg_dictionary_increment','weight_kg'),('BMI (kg/m2)','BMI_icu_dictionary_increment','BMI')]:
        a,b=anth[ak],num[bk]; assert int(a['denominator'])==5696 and int(b['n'])==4923
        row('02 Anthropometry',name,ak,val(a),val(b),pct(a['missing_n'],5696),pct(b['missing_n'],4923),note='MIMIC pre-T0 same-stay measures including 6h pre-ICU; eICU admission field. Timing not identical; no new SMD.',source=SOURCES['anth'][0]+'; '+SOURCES['num'][0])
    formal(f[2],'03 ICU course')
    for x in f[3:]: formal(x,'04 Frozen model predictors')
    cardiac=read_csv(data['cardiac'])
    for k,label in [('urine_6h_ml','Documented urine volume, 6h (mL)'),('urine_12h_ml','Documented urine volume, 12h (mL)'),('urine_24h_ml','Documented urine volume, 24h (mL)'),('LVEF_admission_preT0','LVEF during admission before T0 (%)')]:
        a=next(x for x in cardiac if x['feature']==k and x['database']=='MIMIC'); b=next((x for x in cardiac if x['feature']==k and x['database']=='eICU'),None)
        assert int(a['cohort_n'])==5696 and (b is None or int(b['cohort_n'])==4923)
        missing=lambda x: f"{100-float(x['coverage_pct']):.2f}"
        row('05 Specialty candidates',label,k,val(a),val(b) if b else 'Not established',missing(a),missing(b) if b else '',note='Candidate documentation; source-specific timing/entry limitations; not fully harmonized; no new SMD.',source=SOURCES['cardiac'][0])
    return out

def canonical_cardiac(blob):
    from decimal import Decimal
    rows=read_csv(blob)
    numeric={'cohort_n','valid_n','coverage_pct','median','q1','q3'}
    result={}
    for r in rows:
        k=(r['database'],r['feature'])
        assert k not in result, '重复专科汇总行'
        result[k]={c:(Decimal(v) if c in numeric and v.strip() else v) for c,v in r.items()}
    assert len(result)==10
    return result

def reconcile_sources(root,data):
    rel=SOURCES['cardiac'][0]
    manifest=root/'00_PROJECT_CONTROL/FILE_MANIFEST.csv'
    with manifest.open(encoding='utf-8-sig',newline='') as f:
        records=list(csv.reader(f))
    hits=[r for r in records if r and r[0]==rel]
    assert any(SOURCES['cardiac'][1] in r for r in hits), '心血管来源未匹配中央索引'
    archive=root/'98_EXPORT/AMI_STEP_V26_CARDIAC_ANCHOR_REPAIR_20261211_011854_251284.zip'
    with zipfile.ZipFile(archive) as z:
        names=[n for n in z.namelist() if n.rsplit('/',1)[-1]=='FEATURE_COVERAGE.csv']
        assert len(names)==1
        original=z.read(names[0])
    assert hashlib.sha256(original).hexdigest()=='65adcf7e5c61ca98e1501e48c95d17bc0b5d9278f2657c703588495190d267e9'
    assert canonical_cardiac(original)==canonical_cardiac(data['cardiac']), '专科归档数值确有差异，停止整合，不覆盖原件'
    method_rel=SOURCES['support_methods'][0]
    method_hits=[r for r in records if r and r[0]==method_rel]
    method_manifest_match=any(SOURCES['support_methods'][1] in r for r in method_hits)
    return [
        dict(module='cardiac',prior_expected='65adcf7e5c61ca98e1501e48c95d17bc0b5d9278f2657c703588495190d267e9',accepted_local=SOURCES['cardiac'][1],basis='central manifest exact hash; archived export exact hash; all 10 rows and all fields semantically equal',status='PASS'),
        dict(module='support_methods',prior_expected='f144894863d81e853c09bc21e46cefc6f9bd3bfc888646acde2379ec002d023c',accepted_local=SOURCES['support_methods'][1],basis='exact local fingerprint from 20261211_102137 diagnostic; central manifest match='+str(method_manifest_match)+'; diagnostic script expected hash transcription differs; original integration script already correct; no independent original methods byte comparison',status='LOCAL_DIAGNOSTIC_HASH_VERIFIED')
    ]

CLEANING_PLAN = """# V26 新增变量数据清洗方案（计划，未执行患者级清洗）

继承原冻结32/8项模型、T0及既有数据清洗；旧课题的3SD或1/99缩尾方法不自动移植。
新增变量保留原始值、统一单位值、清洗值、来源及规则编号；患者级数据仅本地保存。
1. 定义、来源、时间：事件和可获得时间均检查T0；不把诊断全住院编码当成T0已知预测变量。
2. 单位和合理范围：参考数据字典和临床依据，先纠正可证实的单位错误；不可能值置缺失，生理可能极端值保留并标记。按变量单独制定范围，不统一3SD剔除。
3. 去重：保留患者/住院/ICU唯一键；同时间不同测量不盲目平均，依据来源、设备和记录规则处理。
4. 跨库一致性：器官支持记录证据与真实暴露区分，尿量记录与完整时间窗区分，ICU BMI与历史OMR BMI分开；未知族裔不猜测。
5. 描述性表格基于清洗后未插补值，报告有效分母及缺失；模型插补和标准化仅在开发折内拟合，冻结参数用于独立验证。新增模型可比较中位数、缺失指示及适当多重插补。
6. 每项输出原始/清洗有效数、单位纠正数、异常置缺失数、保留极端值数、缺失比例、分位数及规则依据；患者行不因单个变量异常自动删除。
7. 不以提高AUROC或显著性为清洗标准；冻结主模型不变；如发现实质错误，独立记录并评估影响。
参考：BMJ 2024 doi:10.1136/bmj-2023-078276；BMJ TRIPOD-Cluster doi:10.1136/bmj-2022-071058；BMJ TRIPOD+AI doi:10.1136/bmj-2023-078378；eClinicalMedicine 2025 doi:10.1016/j.eclinm.2025.103112；BMJ 2009 doi:10.1136/bmj.b2393。
本轮仅继承汇总表，未运行患者级清洗。下一阶段定向复用已有患者级清洗来源和合并症数据。
"""

def main():
    global root,control
    root=Path.cwd(); control=root/'00_PROJECT_CONTROL'
    assert root.name==ROOT_NAME and control.is_dir(), '请在正式研究总库执行'
    for p in sorted((root/'07_QC').glob(PREFIX+'*/QC.json'),reverse=True):
        q=json.loads(p.read_text()); out=root/'98_EXPORT'/f"AMI_STEP_{q['run_id']}.zip"
        if q.get('completed') and out.is_file() and q['run_id'] in (control/'PROJECT_STATE.md').read_text(encoding='utf-8-sig'):
            with zipfile.ZipFile(out) as z: assert z.testzip() is None
            print('本轮已经完成，直接复用',out); subprocess.run(['open','-R',str(out)],check=False); return
    data={}
    for k,(rel,expected) in SOURCES.items():
        p=root/rel
        assert p.is_file(),f'已有来源未找到: {rel}'
        b=p.read_bytes(); assert hashlib.sha256(b).hexdigest()==expected,f'来源版本不同: {rel}'
        data[k]=b
    reconciliation_log=reconcile_sources(root,data)
    rows=prepare(data)
    manager=root/MANAGER; assert sha(manager)==MANAGER_SHA
    tree=ast.parse(manager.read_text(encoding='utf-8').replace('心血管专科尿量增量研究','临床基线现有结果整合').replace('本地运行汇总；探索性证据','基线工作稿；继承历史汇总').replace('不修改正式模型；专科时间定义仍待签署','不修改正式模型；合并症及支持跨库定义待整合'))
    wanted={'sha','atomic','append_once','sync_progress'}; nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in wanted]; assert {n.name for n in nodes}==wanted
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(manager),'exec'),globals())
    run=PREFIX+datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    qc=root/'07_QC'/run; tab=root/'09_TABLES'/run; code=root/'05_ANALYSIS_CODE'/run
    for d in [qc,tab,code]: d.mkdir(parents=True,exist_ok=False)
    script=code/Path(__file__).name; shutil.copy2(__file__,script)
    write_csv(tab/'Table1_extended_WORKING.csv',rows)
    for k,n in [('formal','TableS_original32_unchanged.csv'),('cat','TableS_admission_demographic_source_specific.csv'),('anth','TableS_anthropometry_sources.csv'),('cardiac','TableS_cardiac_candidate_coverage.csv'),('race','TableS_race_subgroup_metrics.csv'),('race_ci','TableS_race_subgroup_CI.csv'),('support','TableS_support_evidence_LOCAL_ONLY.csv'),('reconciliation','TableS_support_reconciliation_LOCAL_ONLY.csv'),('sofa','TableS_SOFA_comparison_LOCAL_ONLY.csv'),('support_methods','Support_methods_LOCAL_ONLY.md'),('harmonization_methods','Support_harmonization_LOCAL_ONLY.md')]:
        (tab/n).write_bytes(data[k])
    (qc/'CROSS_WINDOW_REUSE_PROTOCOL.md').write_text(data['protocol'].decode('utf-8-sig').rstrip()+'\n\n'+CLEANING_PLAN,encoding='utf-8')
    (qc/'NEW_VARIABLE_CLEANING_PLAN.md').write_text(CLEANING_PLAN,encoding='utf-8')
    write_csv(qc/'SOURCE_VERSION_RECONCILIATION.csv',reconciliation_log)
    write_csv(qc/'REUSED_SOURCE_INDEX.csv',[dict(module=k,source=v[0],sha256=v[1],action='REUSE_EXISTING_NO_RECALCULATION') for k,v in SOURCES.items()])
    support_shapes={k:dict(rows=len(read_csv(data[k])),columns=list(read_csv(data[k])[0]) if read_csv(data[k]) else []) for k in ['support','reconciliation','sofa']}
    (qc/'SUPPORT_AGGREGATE_SCHEMA.json').write_text(json.dumps(support_shapes,ensure_ascii=False,indent=2))
    (qc/'METHODS.md').write_text('Existing 32-predictor table preserved verbatim; added recorded race/ethnicity, expanded same-stay anthropometry and specialty candidate summaries from accepted aggregate sources. Existing SMD values retained only; no new SMD derived from medians. Source-specific admission categories, historical OMR/mixed BMI and race subgroup analyses are separate. Original support evidence, reconciliation and SOFA summaries retained as local-only companion tables; not interpreted as harmonized prevalence. No raw record query, model fitting, cohort change or patient-level export. Comorbidity and AMI phenotype remain to be integrated from compatible prior results; do not assume historical rows are current cohort. Small-cell disclosure must be reviewed before sharing any aggregate.',encoding='utf-8')
    report=dict(run_id=run,completed=True,source_version_reconciliation=True,new_patient_level_cleaning_executed=False,cleaning_plan_archived=True,formal_cohort={'MIMIC':5696,'eICU':4923},existing_aggregate_sources=len(SOURCES),extended_baseline_rows=len(rows),original_predictor_rows=32,support_aggregate_reused=True,support_aggregate_exported=False,comorbidity_integration_complete=False,database_query=False,new_model_fit=False,formal_release_changed=False,patient_level_exported=False,manual_disclosure_review_required=True)
    (qc/'QC.json').write_text(json.dumps(report,indent=2))
    out=root/'98_EXPORT'/f'AMI_STEP_{run}.zip'; out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out,'x',zipfile.ZIP_DEFLATED) as z:
        for p in [*qc.iterdir(),*tab.iterdir(),script]:
            if 'LOCAL_ONLY' not in p.name: z.write(p,p.name)
    with zipfile.ZipFile(out) as z: assert z.testzip() is None
    summary=f'继承人体测量最新验收：身高3689/5696、体重5597/5696、ICU BMI3684/5696，含历史OMR4509/5696；本轮直接整合{len(rows)}行基线工作稿，原32项表保留；族裔及尿量/LVEF结果复用；原器官支持及SOFA汇总原样归档为本地补充表，未将记录证据混作跨库治疗率；无SQL、建模或队列变动；已记录两个来源版本差异的处理及新增变量清洗方案（未执行患者级清洗）。'
    next_step='使用既有器官支持汇总实际字段进行临床行选择，区分完整区间与记录证据；定向定位历史V3/V4/V7及当前V26合并症、AMI表型患者级结果，核对原始ICU ID、T0和定义后仅补真正缺项；不重复既有查询、族裔或人体测量分析；针对新增变量开展来源、单位、时间、异常和缺失专项清洗，保留清洗前后统计。'
    sync_progress(run,summary,next_step,script,'MIMIC/eICU','5696/4923')
    print(out,flush=True); subprocess.run(['open','-R',str(out)],check=False)

if __name__=='__main__': main()
