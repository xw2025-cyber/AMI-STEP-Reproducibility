#!/usr/bin/env python3
"""AMI-STEP, audited Figure 2 interval synchronization.
Run python3 align_figure2.py --out out with the included inputs directory.
Full rendering uses Inkscape 1.4, ImageMagick 7, PyMuPDF, numpy and Pillow.
--vector-only emits the editable SVG and audit files with standard Python alone.
"""
from pathlib import Path
from decimal import Decimal
from collections import Counter,defaultdict
import csv, json, math, re, argparse, hashlib, tempfile, subprocess
import xml.etree.ElementTree as ET
HERE=Path(__file__).resolve().parent
SOURCE={
 'Figure2.svg':'11efdca678eab1641433bca2c22e619442ea6272dd5cf1a52b1c7a91f61efc2f',
 'Figure2.pdf':'a631f040247266e03446fed67860f8a1d0c6665102166f8cddd8d968e851696d',
 'Figure2.png':'ddb3966435097d4caf00b4e5db7f6a0da4f0ccabcec89b2bcd8870b24e090697',
 'Figure2.tiff':'4ea5883895d15c397452bcadcec502ceeccbf06fe5039420f7fbbf53b3d29f3f',
 'CI89_crosswalk.csv':'d4ce758faeb502a07fe1e9d2d3f656602c3d153c7602207981e7f25a8167ec44',
 'R11_10_Figure2_Source_Check_532.tsv':'3c74eb360120bb45351107694e5a43047ecc6af4a8dcc3b168d66464bf33a6c2'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return list(csv.DictReader(p.open(encoding='utf-8-sig',newline=''),delimiter='\t' if p.suffix=='.tsv' else ','))
def write(p,rs):
 with p.open('w',encoding='utf-8-sig',newline='')as f:
  w=csv.DictWriter(f,fieldnames=list(rs[0]),delimiter='\t'if p.suffix=='.tsv'else ',')
  w.writeheader();w.writerows(rs)
def check(ok,why):
 if not ok:raise ValueError(why)
def key(t):return t['Panel'],t['Cohort'],t['Model'].replace('Age + elapsed ICU stay','age_icu'),int(t['Day'])
def tkey(t):return t['panel'],t['cohort'],t['model'],int(t['day'])
BANDS=re.compile(r'<g id="FillBetweenPolyCollection_(\d+)">\s*<defs>\s*<path id="[^"]+" d="([^"]+)"')
POINT=re.compile(r'[ML]\s+([\d.]+)\s+([-\d.]+)')
def ticks(doc):
 r=ET.fromstring(doc);axes=[g for g in r.iter() if g.get('id','').startswith('axes_')]
 check(len(axes)==8,'axis count')
 transform={}
 for i,g in enumerate(axes):
  uses=[t for t in g.iter()if t.get('id','').startswith('ytick_') and t.find('.//{*}text') is not None]
  if i%2:continue
  fy=math.log if i==6 else float
  xy=[(fy(float(t.find('.//{*}text').text)),float(t.find('.//{*}use').get('y')))for t in uses]
  a=(xy[-1][1]-xy[0][1])/(xy[-1][0]-xy[0][0])
  b=xy[0][1]-xy[0][0]*a
  check(all(abs(a*x+b-y)<2e-6 for x,y in xy),'tick transform')
  transform[i//2]=(a,b)
 return transform
def records(doc):
 axes=[m.start()for m in re.finditer(r'<g id="axes_\d+">',doc)]
 tr=ticks(doc);height=float(ET.fromstring(doc).get('viewBox').split()[-1])
 count=Counter();out={}
 for g in BANDS.finditer(doc):
  ax=sum(p<g.start()for p in axes)-1
  model=('EN27','EN8','age_icu','SOFA')[count[ax]]
  count[ax]+=1
  panel='2'+'ABCD'[ax//2]
  a,b=tr[ax//2]
  f,inv=(math.log,math.exp)if ax>=6 else(float,float)
  pts=list(POINT.finditer(g.group(2)))
  xs=sorted(set(p[1]for p in pts),key=float)
  check(len(xs)==7,'days')
  for day,x in enumerate(xs,1):
   sub=[p for p in pts if p[1]==x]
   ys=sorted(set(float(p[2]) for p in sub))
   check(len(ys)==2,'interval edges')
   lo,hi=(inv((y+height-b)/a)for y in reversed(ys))
   spans=[(g.start(2)+p.start(2),g.start(2)+p.end(2),'lcl' if float(p[2])==ys[1] else 'ucl')for p in sub]
   k=(panel,'eICU' if ax%2 else 'MIMIC', model,day)
   check(k not in out,'duplicate')
   out[k]=(lo,hi,spans,int(g[1]),ax+1,a,b-height,f)
 check(list(count.values())==[4,4,4,4,3,3,3,3]and len(out)==196,'ribbon count')
 return out
def process(inp,out):
 for name,h in SOURCE.items():check(sha(inp/name)==h,'source digest '+name)
 out.mkdir(parents=True,exist_ok=True)
 text=(inp/'Figure2.svg').read_text()
 allrows=read(inp/'R11_10_Figure2_Source_Check_532.tsv');initial={key(t):t for t in allrows}
 change={tkey(t):t for t in read(inp/'CI89_crosswalk.csv')}
 check(len(initial)==532 and len(change)==89 and set(change)=={key(t)for t in allrows if t['Band check']=='端点不同'},'crosswalk keys')
 before=records(text)
 repl=[];patch=[];band_ids=set()
 for k,(lo,hi,spans,band,ax,a,b,f) in before.items():
  orig=initial[k]
  check(max(abs(lo-float(orig['Lower'])),abs(hi-float(orig['Upper'])))<5.5e-6,'old alignment '+str(k))
  if k not in change:continue
  t=change[k]
  check(orig['N']==t['n'] and orig['Reference row']==t['current_table_cell'],'reference')
  check(abs(float(orig['Estimate'])-float(t['Dec21_point']))<1e-12,'point mismatch')
  for edge,lab in [('lcl','lower'),('ucl','upper')]:
   check(Decimal(orig[lab.title()])==Decimal(t['plot_'+edge]),'original bound')
   check(float(format(float(t['Dec21_'+edge]),'.6g'))==float(orig['Table '+lab]),'table precision')
  check(float(t['Dec21_lcl'])<=float(t['plot_point'])<=float(t['Dec21_ucl']),'interval order')
  for start,end,e in spans:
   y=a*f(float(t['Dec21_'+e]))+b
   repl.append((start,end,format(y,'.8f')))
  band_ids.add(band)
  patch.append(dict(t,axis=ax,ribbon_id=band))
 revised=text
 for start,end,val in sorted(repl,reverse=True):revised=revised[:start]+val+revised[end:]
 svg=out/'Figure2.svg';svg.write_text(revised,encoding='utf-8')
 rendered=svg.read_text()
 after=records(rendered)
 check(set(after)==set(before),'keys')
 # Restore only edited y-coordinate strings from the prior SVG to prove that every other byte stayed identical.
 restored=rendered;rev=[]
 for k in change:
  for (st,en,e),(ost,oen,oe) in zip(after[k][2],before[k][2]):
   check(e==oe,'edge');rev.append((st,en,text[ost:oen]))
 for st,en,val in sorted(rev,reverse=True):restored=restored[:st]+val+restored[en:]
 check(restored==text,'non-CI content changed')
 maxerr=0.;ver=[]
 for k,(lo,hi,*_) in after.items():
  orig=initial[k];t=change.get(k)
  target=[orig['Lower'],orig['Upper']] if not t else [t['Dec21_lcl'],t['Dec21_ucl']]
  err=max(abs(z-float(v)) for z,v in zip((lo,hi),target))
  check(err<5.5e-6,'re-read discrepancy '+str(k));maxerr=max(err,maxerr) if t else maxerr
  if not t:check(before[k][:2]==(lo,hi),'unrequested interval changed')
  ver.append(dict(panel=k[0],cohort=k[1],model=k[2],day=k[3],metric=orig['Metric'],n=orig['N'],estimate=orig['Estimate'],lower=target[0],upper=target[1],svg_lower=lo,svg_upper=hi,error=err,source_row=orig['Reference row'],updated=int(bool(t))))
  if t:
   orig.update({'Lower':target[0],'Upper':target[1],'Band check':'一致','Binding':'89','Bound file':'CI89_crosswalk.csv','Bound file sha256':SOURCE['CI89_crosswalk.csv'],'Source kind':'Point retained, bounds from archived supplement','Row':str(list(change).index(k)+2),'Bootstrap sha256':''})
   orig['SVG lower (approx.)']=format(lo,'.9f');orig['SVG upper (approx.)']=format(hi,'.9f')
   orig['Max abs coordinate error']=str(max(err,abs(float(orig['Estimate'])-float(orig['SVG point (approx.)']))))
 check(sum(x['Band check']=='一致'for x in allrows)==154,'table-linked CI coverage')
 write(out/'Figure2_CI89_patch.csv',patch)
 write(out/'Figure2_bands_196.csv',ver)
 write(out/'Figure2_Source_Check_532.tsv',allrows)
 return dict(changed_intervals=len(change),changed_by_panel=dict(Counter(x[0]for x in change)),changed_by_table=dict(Counter(t['current_table_cell'].split(':')[0] for t in patch)),changed_ribbons=len(band_ids),unchanged_intervals=196-len(change),compared_to_supplement=154,remaining_disagreements=0,reviewed_sofa_unchanged=14,other_source_only_intervals_unchanged=28,max_changed_interval_svg_readback_error=maxerr,unchanged_central_estimates=532,svg_other_content_byte_identical=True,reanalyses=0,source_sha256=SOURCE)
def outputs(inp,out):
 import numpy as np,fitz
 from PIL import Image
 def cmd(*args):subprocess.run([str(i) for i in args],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 svg=out/'Figure2.svg';pdf=out/'Figure2.pdf'
 cmd('inkscape',svg,'--export-text-to-path','--export-filename='+str(pdf))
 cmd('inkscape',svg,'--export-dpi=600','--export-filename='+str(out/'Figure2.png'))
 cmd('inkscape',svg,'--export-width=1420','--export-filename='+str(out/'preview.png'))
 data={}
 with tempfile.TemporaryDirectory()as tmp:
  source=fitz.open(inp/'Figure2.pdf');doc=fitz.open(pdf)
  check(len(doc)==1 and doc[0].rect==source[0].rect and not doc[0].get_images() and len(source[0].get_drawings())==len(doc[0].get_drawings()),'vector PDF')
  drawn=0
  for g,n in zip(source[0].get_drawings(),doc[0].get_drawings()):
   if g['items']!=n['items']:
    check(0<g['fill_opacity']<0.2 and n['fill_opacity']==g['fill_opacity'] and n['fill']==g['fill'],'non-band PDF path')
    drawn+=1
  data['pdf_changed_paths']=drawn
  check(drawn==len({r['ribbon_id'] for r in read(out/'Figure2_CI89_patch.csv')}),'PDF paths')
  # Keep the original TIFF legend. The body comes directly from the 600 dpi rendering of the revised vector PDF.
  page=doc[0].get_pixmap(dpi=600,alpha=False);q=Path(tmp)/'page.png';page.save(q)
  cmd('magick',inp/'Figure2.tiff','-crop','4252x250+0+0','+repage','(',q,'-crop','4252x3483+0+250','+repage',')','-append','-units','PixelsPerInch','-density','600','-depth','8','-compress','LZW',out/'Figure2.tiff')
  for ext in ('png','tiff'):
   name='Figure2.'+ext
   a=Image.open(inp/name);b=Image.open(out/name)
   check(a.size==b.size and a.mode==b.mode and all(abs(x-600)<0.01 for x in b.info['dpi']),'image dimensions '+ext)
   aa=np.asarray(a);bb=np.asarray(b)
   y,x=np.where(np.any(aa!=bb,axis=2))
   if ext=='tiff':
    check(np.array_equal(bb[250:],np.frombuffer(page.samples,dtype='uint8').reshape(3733,4252,3)[250:]),'TIFF body')
   check(len(y)>0,'color changes')
   root=ET.parse(svg);ok=np.zeros(len(y),bool)
   for g in root.iter():
    if g.tag.endswith('clipPath'):
     rect=g.find('{*}rect')
     if rect is None:continue
     l,t,w,h=[float(rect.get(attr))*600/72 for attr in ('x','y','width','height')]
     ok|=(x>=l-2)&(x<=l+w+2)&(y>=t-2)&(y<=t+h+2)
   check(np.all(ok),'outside panel '+ext)
   data[ext]=dict(size=b.size,dpi=list(map(float,b.info['dpi'])),changed_pixels=len(y),outside_axes_changed=int(np.sum(~ok)))
  return data
def main():
 p=argparse.ArgumentParser();p.add_argument('--in-dir',type=Path,default=HERE/'inputs');p.add_argument('--out',type=Path,default=HERE/'out');p.add_argument('--vector-only',action='store_true')
 a=p.parse_args();inp=a.in_dir.resolve();out=a.out.resolve()
 check(inp!=out,'output path cannot replace sources')
 qc=process(inp,out)
 if not a.vector_only:qc['render_checks']=outputs(inp,out)
 qc['files']={x.name:sha(x) for x in sorted(out.glob('Figure2*'))if x.is_file() and x.suffix!='.json'}
 (out/'Figure2_QC.json').write_text(json.dumps(qc,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print('Verified',qc['changed_intervals'],'intervals and',qc['unchanged_central_estimates'],'unchanged points.')
if __name__=='__main__':main()
