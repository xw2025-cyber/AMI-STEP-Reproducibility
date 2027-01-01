import zipfile,csv,io,json
from pathlib import Path
z=zipfile.ZipFile('upload/S29_FINAL_AGGREGATE_ONLY.zip')
source=list(csv.DictReader(io.StringIO(z.read('S29_AGGREGATE_RESULTS.csv').decode('utf-8-sig'))))
title='Supplementary Table S29. Electrocardiographic and echocardiographic characteristics of the MIMIC-IV development cohort'
foot='Values are n (%) or median (interquartile range). Denominators are all 5,696 ICU stays for availability and overlap, and stays with the relevant measurement for continuous variables and LVEF categories. No imputation was applied. ECG availability denotes machine records, not validated clinical diagnoses; ECG timing uses recorded machine timestamps, for which clock synchronization was not independently verified. Valid LVEF denotes an eligible measurement, not all echocardiographic examinations. T0 = 120 minutes before actual ICU transfer.'
rows=[[title,None,None],[None,None,None],['Characteristic','Denominator, n','Value']]
sections={'ECG':'Electrocardiography (ECG)','Echo':'Echocardiography','Overlap':'Availability of both measures'}
last=None
for r in source:
 if r['section']!=last:
  rows.append([sections[r['section']],None,None]);last=r['section']
 rows.append([r['characteristic'],int(r['available_n']),r['value']])
rows.append([foot,None,None])
Path('build/rows.json').write_text(json.dumps({'title':title,'foot':foot,'rows':rows},ensure_ascii=False))
