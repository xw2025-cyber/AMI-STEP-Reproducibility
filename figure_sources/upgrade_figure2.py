#!/usr/bin/env python3
"""Add six existing model trajectories to the signed Figure 2 SVG. No model or CI calculation."""
from pathlib import Path
import csv, math, hashlib, json, re, subprocess
import pandas as pd
import numpy as np
from lxml import etree as E
import openpyxl

ROOT=Path(__file__).resolve().parents[1]
INPUT=ROOT/'INPUT'; OUTPUT=ROOT/'OUTPUT'; QC=ROOT/'QC'
NS='http://www.w3.org/2000/svg'
def q(tag): return '{'+NS+'}'+tag
def sub(parent,tag,**kw): return E.SubElement(parent,q(tag),{k.replace('_','-'):str(v) for k,v in kw.items()})
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def el(id):return tree.xpath(f'//*[@id="{id}"]')[0]
def points(g):
    d=g.find(q('path')).get('d')
    values=np.array([float(i) for i in re.findall(r'[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?', d)])
    assert len(values)==14
    return values.reshape(7,2)
# Official statistical inputs: 455 source rows (existing figure);
# external full precision and internal source display precision for the six new models.
d=pd.read_csv(INPUT/'FIGURE2_RECONCILED_455_FOR_RENDER.csv')
assert len(d)==455 and not d.duplicated(['cohort','scope','model','day','metric']).any()
w=openpyxl.load_workbook(INPUT/'AMI_STEP_Supplementary_Algorithm_Data_File_1.xlsx',read_only=True,data_only=True)
wb=openpyxl.load_workbook(INPUT/'S01_S28_SOURCE_WORKBOOK.xlsx',read_only=True,data_only=True)
def sheet(ws):
    vals=list(ws.values);return pd.DataFrame(vals[1:],columns=vals[0])
r=sheet(w['Descriptive cohort ranks']);e=sheet(w['Seven external, all days'])
orig_s4=list(wb['Table_S04'].values)
s4_lookup={}
for row in orig_s4[4:]:
    if row[0] in ('EN27','RF','HGB','LGB','XGB','MLP','CAT') and str(row[1]).isdigit():
        for col,metric in zip(range(4,8),['AUROC','AP','Brier','OE']):
            assert int(row[2])==5696
            s4_lookup[(row[0],int(row[1]),metric)]=float(row[col])
assert len(s4_lookup)==196
assert len(r)==196 and len(e)==343
styles={
'XGB':('XGBoost','#b36e32','2.8,1.25'),
'HGB':('HGB','#7a65a4','4.5,1.6'),
'LGB':('LightGBM','#5f9260','2.0,1.0,0.6,1.0'),
'MLP':('MLP','#a45c91','1.0,1.5'),
'RF':('Random forest','#606d88','4.0,1.0,1.0,1.0'),
'CAT':('CatBoost','#a75a4c','1.7,1.0'),
}
# Confirm the R6 official source file and axis transforms using the already plotted EN models.
file=ROOT/'ORIGINAL'/'Figure2.svg';tree=E.parse(str(file),E.XMLParser(remove_blank_text=False))
fig=el('figure_1')
orig_groups={g.get('id'):E.tostring(g,method='c14n') for g in tree.xpath('//*[local-name()="g" and starts-with(@id,"line2d_")]') if not g.xpath('ancestor::*[@id="legend_1"]')}
# Each row: gid, cohort, scope, metric, EN27/EN8/age_icu original path IDs.
axes=[
(1,'MIMIC','SOFA_common','AUROC',18,19,16),
(2,'eICU','full','AUROC',37,38,35),
(3,'MIMIC','SOFA_common','AUPRC',57,58,55),
(4,'eICU','full','AUPRC',77,78,75),
(5,'MIMIC','full','Brier',93,94,92),
(6,'eICU','full','Brier',109,110,108),
(7,'MIMIC','full','OE',138,139,137),
(8,'eICU','full','OE',167,168,166),
]
def orig_values(c,s,m,metric):
    z=d[(d.cohort==c)&(d.scope==s)&(d.model==m)&(d.metric==metric)].sort_values('day')
    assert z.day.tolist()==list(range(1,8))
    return z.estimate.to_numpy()
records=[]; checks=[]
for ax,cohort,scope,metric,p27,p8,pbase in axes:
    group=el(f'axes_{ax}'); old=el(f'line2d_{p27}')
    x,y=points(old).T
    toY=np.log if metric=='OE' else np.asarray
    v=orig_values(cohort,scope,'EN27',metric)
    slope,intercept=np.polyfit(toY(v),y,1)
    def scale(v):return slope*toY(v)+intercept
    errors=[]
    for mod,p in [('EN27',p27),('EN8',p8),('age_icu',pbase)]:
        pp=points(el(f'line2d_{p}'))
        assert np.max(np.abs(pp[:,0]-x))<1e-5
        errors.append(float(np.max(np.abs(scale(orig_values(cohort,scope,mod,metric))-pp[:,1]))))
    assert max(errors)<0.0001,(ax,errors)
    clip=old.find(q('path')).get('clip-path')
    rc=tree.xpath('//*[@id="'+clip[5:-1]+'"]')[0].find(q('rect'))
    top=float(rc.get('y')); bottom=top+float(rc.get('height'))
    # Draw new curves above confidence ribbons and below the original clinical/model lines.
    new=E.Element(q('g'),id=f'added_six_algorithms_axes_{ax}')
    group.insert(group.index(el(f'line2d_{pbase}')),new)
    for model,(label,color,dash) in styles.items():
        metric_wb='AP' if metric=='AUPRC' else metric
        v=[]; lows=[];highs=[]
        for day in range(1,8):
            z=r[(r.Model==model)&(r['Prediction day']==day)&(r['Performance measure']==metric_wb)]
            assert len(z)==1; zz=z.iloc[0]
            if cohort=='MIMIC':
                value=float(zz['MIMIC out-of-fold']); assert value==s4_lookup[(model,day,metric_wb)]
                n=5696; events=d[(d.cohort==cohort)&(d.scope=='full')&(d.model=='EN27')&(d.metric==metric)&(d.day==day)].iloc[0].events
                lo=hi=None; src='S4 Part A + Algorithm Data File 1 / Descriptive cohort ranks'
            else:
                vext=e[(e.Model==model)&(e['Prediction day']==day)&(e['Performance measure']==metric_wb)]
                assert len(vext)==1
                ep=vext.iloc[0];value=float(ep.Estimate)
                assert math.isclose(value,float(zz['eICU direct external']),rel_tol=0,abs_tol=1e-13)
                n=int(ep['Stays, n']);events=int(ep['Deaths, n']);assert n==4918
                lo=float(ep['95% CI lower']);hi=float(ep['95% CI upper'])
                src='Algorithm Data File 1 / Seven external, all days'
            v.append(value);lows.append(lo);highs.append(hi)
            records.append(dict(panel='ABCD'[(ax-1)//2],axis=ax,cohort=cohort,model=model,scope='full',n=n,events=int(events),day=day,metric=metric,estimate=value,lower=lo,upper=hi,source=src))
        yy=scale(np.array(v));assert np.all((yy>top)&(yy<bottom)),(ax,model,yy,top,bottom)
        path=' '.join(('M' if j==0 else 'L')+f' {a:.8f} {b:.8f}' for j,(a,b) in enumerate(zip(x,yy)))
        sub(new,'path',id=f'new_{model}_axis{ax}',d=path,clip_path=clip,fill='none',stroke=color,stroke_width='0.82',stroke_dasharray=dash,stroke_linecap='round',stroke_opacity='0.92')
    checks.append(dict(axis=ax,cohort=cohort,original_scope=scope,metric=metric,coordinate_max_error=max(errors),six_added_curves=6,added_points=42,all_inside_axis=True))
# Retain original lines, paths, markers and bands byte-for-byte in canonical XML form.
for id,content in orig_groups.items():
    assert E.tostring(el(id),method='c14n')==content,id
# Update group headers: the star is explained by the companion legend.
for i in ('text_14','text_37'):
    g=el(i); t=g.findall(q('text'))[1]; center=93.477799 if i=='text_14' else 347.25401
    y=54.11937
    t.attrib.pop('transform',None); t.set('x',str(center));t.set('y',str(y));t.set('text-anchor','middle');t.text='n=5,696 / 5,691*'
# Replace only the global legend. Preserve original colors & symbol conventions.
oldleg=el('legend_1');fig.remove(oldleg);leg=sub(fig,'g',id='legend_1')
def legend(x,y,label,color,dash='',marker=''):
    sub(leg,'path',d=f'M {x} {y} L {x+19} {y}',fill='none',stroke=color,stroke_width=1.1 if marker else .85,stroke_dasharray=dash or 'none')
    a=x+9.5
    if marker=='square':sub(leg,'rect',x=a-1.5,y=y-1.5,width=3,height=3,fill=color,stroke=color,stroke_width=.5)
    if marker=='circle':sub(leg,'circle',cx=a,cy=y,r=1.5,fill=color,stroke=color,stroke_width=.5)
    if marker=='triangle':sub(leg,'path',d=f'M {a} {y-1.8} L {a-1.8} {y+1.5} L {a+1.8} {y+1.5} Z',fill=color,stroke=color,stroke_width=.4)
    if marker=='diamond':sub(leg,'path',d=f'M {a} {y-1.8} L {a-1.8} {y} L {a} {y+1.8} L {a+1.8} {y} Z',fill=color,stroke=color,stroke_width=.4)
    t=sub(leg,'text',x=x+23,y=y+2.3,font_size=6.9,font_family='DejaVu Sans');t.text=label
legend(40,13,'EN27','#0f4d92',marker='square');legend(113,13,'EN8','#187e83',marker='circle')
legend(181,13,'Age + ICU duration','#72777d','4.07,1.76','triangle')
legend(322,13,'SOFA','#a2866b','1.1,1.815','diamond')
legend(393,13,'Event rate (B)','#b2b5b8','4.8,1.2,.75,1.2')
for xpos,(model,(label,color,dash)) in zip([26,105,181,269,332,420],styles.items()):
    legend(xpos,27,label,color,dash)
# Source labels remain editable text in the vector file.
output=OUTPUT/'Figure2_Eight_Model_Preview.svg'
tree.write(str(output),encoding='UTF-8',xml_declaration=True,pretty_print=False)
for id,content in orig_groups.items(): assert E.tostring(el(id),method='c14n')==content
assert len(records)==336
pd.DataFrame(records).to_csv(QC/'ADDED_336_POINTS_SOURCE.csv',index=False)
pd.DataFrame(checks).to_csv(QC/'AXIS_BINDING_QC.csv',index=False)
qc={'original_svg_sha256':sha(file),'updated_svg_sha256':sha(output),'original_csv_sha256':sha(INPUT/'FIGURE2_RECONCILED_455_FOR_RENDER.csv'),'algorithm_workbook_sha256':sha(INPUT/'AMI_STEP_Supplementary_Algorithm_Data_File_1.xlsx'),'supplementary_workbook_sha256':sha(INPUT/'S01_S28_SOURCE_WORKBOOK.xlsx'),'original_line_groups_preserved':len(orig_groups),'new_paths':48,'new_point_estimates':336,'original_455_rows_unchanged':True,'recalculated_statistics':0,'retrained_models':0,'scope':'MIMIC A/B original EN27/EN8, baseline and SOFA 5691; new six 5696. C/D full 5696. eICU all curves 4918.','eicu_SOFA':'exact approved vector retained','new_CIs_drawn':False}
(QC/'FIGURE2_UPGRADE_QC.json').write_text(json.dumps(qc,indent=2)+'\n')
# Export the same SVG to print-ready outputs with Inkscape.
for ext,options in [('pdf',['--export-text-to-path']),('png',['--export-dpi=600'])]:
    dest=OUTPUT/f'Figure2_Eight_Model_Preview.{ext}'
    subprocess.run(['inkscape',str(output),f'--export-filename={dest}',*options],check=True)
print(json.dumps(qc,indent=2))
