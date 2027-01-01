import csv,io,zipfile,json
from pathlib import Path
z=zipfile.ZipFile(next(Path('upload').glob('*104440*zip')))
def get(n):return list(csv.DictReader(io.StringIO(z.read(n+'.csv').decode('utf-8-sig'))))
def num(x):return float(x)
def count(x):
 f=float(x);return str(int(f)) if f.is_integer() else f'{f:.4f}'
def val(x,scale=1,d=4):return f'{float(x)*scale:.{d}f}' if x!='' else '—'
def ci(r,k,scale=1,d=2):return f'{val(r[k],scale,d)} ({val(r[k+"_lower95"],scale,d)}–{val(r[k+"_upper95"],scale,d)})'
rows=[]
def block(title,head,data,note):
 rows.extend([('blank',[]),('section',[title]),('header',head)]+[('body',r) for r in data]+[('note',[note])])
block('Part F. Matched clinical benchmarks at 10% pooled review capacity (external day 7)',
 ['Clinical benchmark','Model','Eligible stays','D7 deaths','Hospitals','Review slots','Deaths captured','Capture, % (95% CI)','PPV, % (95% CI)','Specificity, % (95% CI)','NPV, % (95% CI)','Enrichment (95% CI)','Reviews per death (95% CI)'],
 [[r['comparison'],r['model'],count(r['n']),count(r['events']),count(r['cluster_count']),count(r['selected']),count(r['captured'])]+[ci(r,k,100 if k in ('capture','PPV','specificity','NPV') else 1) for k in ['capture','PPV','specificity','NPV','enrichment','reviews_per_event']] for r in get('ALL_SIX_MATCHED_10PCT_CAPACITY')],
 'Each comparison uses the same eligible stays for both AMI-STEP models and the benchmark. Capacity is the smallest integer at least 10% of eligible stays. At a tied score boundary, fractional membership represents the expected selection under outcome-independent random tie resolution. Thus captured deaths may be fractional. PPV, positive predictive value; NPV, negative predictive value. Enrichment is PPV divided by the observed event proportion; reviews per death is selected stays divided by captured deaths. Intervals: 1,000 hospital-cluster bootstrap replicates; original full-cohort capture/PPV intervals retained. All listed intervals had 1,000 valid replicates.')
block('Part G. Paired model-minus-benchmark contrasts at fixed capacity',
 ['Clinical benchmark','Contrast','Metric','Eligible stays','D7 deaths','Hospitals','Review slots','Difference','95% CI lower','95% CI upper','Adjusted lower','Adjusted upper','Valid replicates'],
 [[r['comparison'],r['contrast'],{'capture':'Capture (percentage points)','PPV':'PPV (percentage points)','enrichment':'Enrichment (fold)','reviews_per_event':'Reviews per death'}[r['metric']],r['n'],r['events'],r['clusters'],r['selected']]+[val(r[k],100 if r['metric'] in ('capture','PPV') else 1,4) for k in ['estimate','lower95','upper95','bonferroni_12_lower','bonferroni_12_upper']]+[r['valid']] for r in get('ALL_SIX_MATCHED_10PCT_PAIRED_CONTRASTS')],
 'Positive capture, PPV and enrichment differences favor the AMI-STEP model; negative reviews-per-death differences favor it. Paired percentile bootstrap intervals used shared hospital draws. Adjusted intervals are Bonferroni simultaneous 95% familywise intervals for the 12 capture contrasts (individual coverage 99.5833%); secondary metrics have ordinary 95% CIs. An em dash indicates that multiplicity adjustment was not applied.')
block('Part H. Descriptive operating characteristics at a fixed 5% day-7 risk threshold',
 ['Cohort','Model','Eligible stays','D7 deaths','Selected','Deaths captured','Sensitivity (%)','Specificity (%)','PPV (%)','NPV (%)','Enrichment','Reviews per death','Net benefit per 100 stays'],
 [[{'MIMIC':'MIMIC-IV (OOF)','eICU':'eICU-CRD'}[r['cohort']],r['model']]+[count(r[k]) for k in ['n','events','selected','captured']]+[val(r[k],100 if k in ('sensitivity','specificity','PPV','NPV','net_benefit_at_5pct') else 1,4) for k in ['sensitivity','specificity','PPV','NPV','enrichment','reviews_per_event','net_benefit_at_5pct']] for r in get('FIXED_D7_5PCT_THRESHOLD')],
 'Stays with predicted day-7 risk ≥5% were selected; workload is allowed to vary. This is a descriptive operating point, not an optimized threshold. Decision-curve uncertainty is reported in Supplementary Table S19.')
block('Part I. Brier skill score relative to cohort-specific observed cumulative mortality, days 1–7',
 ['Cohort','Model','Day','Eligible stays','Deaths by day','Brier skill score','95% CI lower','95% CI upper','Valid replicates'],
 [[{'MIMIC':'MIMIC-IV (OOF)','eICU':'eICU-CRD'}[r['cohort']],r['model'],r['day'],r['n'],r['events']]+[val(r[k],1,6) for k in ['estimate','lower','upper']]+[count(r['valid']) if r['valid'] else '—'] for r in get('SCALED_BRIER_D1_D7')],
 'Brier skill score = 1 − Brier score / [p(1 − p)], where p is the observed cumulative event proportion in the corresponding cohort and horizon. Positive values indicate smaller squared error than a constant cohort-incidence prediction. Confidence intervals use fixed predictions and patient (MIMIC-IV) or hospital (eICU-CRD) clusters. Previously reported estimates and intervals are retained (Tables S1 and S20); valid replicate counts were not separately reported for those estimates.')
# JSON for artifact authoring and Markdown transfer.
Path('r118_rows.json').write_text(json.dumps(rows,ensure_ascii=False))
