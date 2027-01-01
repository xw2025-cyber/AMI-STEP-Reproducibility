"""Compose AMI-STEP Supplementary Figures from R11.8 vector masters without changing data marks.

python3 build_supp_figures.py PATH_TO_R11_8_ROOT OUTPUT_DIRECTORY
Requires lxml, Inkscape 1.4, ImageMagick 7, DejaVu Sans. Run only in a fresh folder.
"""
from pathlib import Path
from copy import deepcopy
import argparse,hashlib,subprocess,re,shutil,json,tempfile
from lxml import etree as ET
NS='http://www.w3.org/2000/svg'
XL='http://www.w3.org/1999/xlink'
q=lambda s:'{'+NS+'}'+s
def sub(g,name,**kw):
 return ET.SubElement(g,q(name),{str(k):str(v) for k,v in kw.items()})
def at(g,ident):
 r=g.xpath('.//*[@id=$id]',id=ident)
 assert len(r)==1,ident
 return r[0]
def txt(g,key):
 it=at(g,'text_'+str(key)).find(q('text'))
 assert it is not None
 return it
def remove(e): e.getparent().remove(e)
def move(g,x,y,s=1):
 g.set('transform',f'translate({x} {y}) scale({s})')
 return g
def label(g,x,y,s,size=10.5,w=400,align='start',color='#111111'):
 t=sub(g,'text',x=x,y=y,style=f"font-weight: {w}; font-size: {size}px; font-family: 'DejaVu Sans', Arial, sans-serif; text-anchor: {align}; fill: {color}")
 t.text=s
 return t
def fsize(t,size):
 t.set('style',re.sub(r'font-size: [0-9.]+px',f'font-size: {size}px',t.get('style')))
def canvas(w,h,mm):
 svg=ET.Element(q('svg'),nsmap={None:NS,'xlink':XL},version='1.1',width=f'{mm*72/25.4:.6f}pt',height=f'{mm*72/25.4*h/w:.6f}pt',viewBox=f'0 0 {w} {h}')
 defs=sub(svg,'defs')
 sub(defs,'style',type='text/css').text='*{stroke-linejoin: round; stroke-linecap: butt}'
 sub(svg,'rect',x=0,y=0,width=w,height=h,fill='#ffffff')
 return svg
def original(svg,n):
 # Move marker definitions out of panels so that shared markers survive reordering.
 f=src/f'Figure_S{n:02}.svg'
 r=ET.parse(str(f)).getroot()
 prefix={2:'calibration',6:'complete',7:'masking',12:'hospital'}[n]
 ids={z.get('id'):prefix+'_'+z.get('id') for z in r.iter() if z.get('id')}
 for z in r.iter():
  for k,v in z.attrib.items():
   if k.endswith('href') and v[0]=='#': z.set(k,'#'+ids[v[1:]])
   elif 'url(#' in v: z.set(k,re.sub(r'url\(#([^)]+)\)',lambda m:'url(#'+ids[m.group(1)]+')',v))
 for z in r.findall('.//'+q('defs')):
  for el in list(z):
   if el.get('id'):
    el.set('id',ids[el.get('id')]);svg[0].append(el)
  remove(z)
 return r
def insert(svg,g,tag):
 for z in g.iter():
  if z.get('id'):z.set('id',tag+'_'+z.get('id'))
 svg.append(g)
def used(svg):
 refs=set()
 for e in svg.iter():
  for k,v in e.attrib.items():
   if k.endswith('href') and v.startswith('#'):refs.add(v[1:])
   refs.update(re.findall(r'url\(#([^)]+)\)',v))
 return refs
def export(svg,no):
 refs=used(svg)
 for e in list(svg[0]):
  if e.get('id') and e.get('id') not in refs: remove(e)
 ids=[e.get('id') for e in svg.iter() if e.get('id')]
 assert len(ids)==len(set(ids))
 assert not (used(svg)-set(ids))
 assert not svg.xpath('.//*[local-name()="image"]')
 name='Figure_S%02d'%no
 p=out/(name+'.svg')
 ET.ElementTree(svg).write(str(p),xml_declaration=True,encoding='UTF-8',pretty_print=True)
 subprocess.run(['inkscape',str(p),'--export-area-page','--export-filename='+str(p.with_suffix('.pdf'))],check=True)
 with tempfile.TemporaryDirectory() as temp:
  tmp=Path(temp)/'tmp.png'
  subprocess.run(['inkscape',str(p),'--export-area-page','--export-dpi=600','--export-filename='+str(tmp)],check=True)
  common=['magick',str(tmp),'-background','white','-alpha','remove','-alpha','off','-type','TrueColor','-depth','8','-strip','-units','PixelsPerInch']
  subprocess.run(common+['-density','600','-compress','lzw',str(tif/(name+'.tiff'))],check=True)
  subprocess.run(common+['-resize','50%','-density','300','PNG24:'+str(p.with_suffix('.png'))],check=True)
def calibration():
 s=canvas(364,312,125)
 o=original(s,2)
 g=at(o,'axes_2')
 for i in range(1,6):
  # Both original axes use the same y-axis limits. Reattach the shared labels.
  a,b=at(o,f'ytick_{i}'),at(o,f'ytick_{i+5}')
  assert a.xpath('.//*[local-name()="use"]')[0].get('y')==b.xpath('.//*[local-name()="use"]')[0].get('y')
  b.append(move(deepcopy(at(o,'text_'+str(8+i))),350.665916-33.440313,0))
 at(o,'matplotlib.axis_4').append(move(deepcopy(at(o,'text_14')),350.665916-33.440313,0))
 txt(g,26).text='Calibration in held-out hospitals'
 txt(g,28).text='Common logit update'
 txt(g,29).text='Phase-specific hazard update'
 lg=move(at(g,'legend_2'),-53,1)
 lg.insert(0,ET.Element(q('rect'),x='536',y='25',width='170',height='39',fill='#ffffff'))
 for i in (27,28,29):fsize(txt(g,i),9)
 insert(s,move(g,44-350.665916,4),'calibration')
 return s
def row(s,y,title,keys):
 label(s,9,y,title,11.8,700)
 for (x,n),col in zip(keys,['#245b82','#167c72']):
  sub(s,'rect',x=x,y=y-7.5,width=16,height=7,fill=col)
  label(s,x+21,y,n,10.2,400)
 sub(s,'line',x1=9,x2=664,y1=y+8,y2=y+8,style='stroke:#aab9c1;stroke-width:0.65')
def missing():
 s=canvas(674,576,180)
 u=original(s,6);v=original(s,7)
 for a in (u,v):
  for e in a.xpath('.//*[starts-with(@id,"legend_")]'):remove(e)
 row(s,17,'Day 7 performance by EN8 input completeness in eICU-CRD',[(554,'EN27'),(620,'EN8')])
 for i in range(1,4):
  g=at(u,'axes_'+str(i))
  insert(s,move(g,1,29),'measured')
 row(s,307,'EN8 performance after masking recorded inputs',[(468,'MIMIC-IV (OOF)'),(585,'eICU-CRD')])
 for k,c in [(18,'D  Random masking'),(37,'E  One input entirely unavailable')]:txt(v,k).text=c
 for k in (7,28): txt(v,k).set('y','316.4')
 for k in [*range(1,7),*range(8,17),*range(21,28),*range(29,37)]: fsize(txt(v,k),11.92)
 for k,offset in [(1,12),(2,48)]:
  g=at(v,'axes_'+str(k))
  insert(s,move(g,offset,308,0.786),'masked')
 return s
def hospitals():
 s=canvas(594,542,180)
 o=original(s,12)
 for n,x,y,dx,dy,ti,title in [
 (2,324.448446,33.90897,101,36,36,'A  Within-hospital comparison'),
 (4,74.48399,251.901855,400,36,65,'B  Day 7 discrimination'),
 (5,324.448446,251.901855,101,287,77,'C  Day 7 calibration'),
 (6,580.519534,251.901855,400,287,87,'D  Day 7 prediction error')]:
  g=at(o,'axes_'+str(n))
  remove(at(g,'text_'+str(ti)))
  if n==2:
   txt(g,35).set('transform','translate(-6 0) rotate(-90 306.694696 120.015423)')
   txt(g,27).set('y','237.121875')
   txt(g,35).text='Day after ICU transfer'
  else:
   for q0 in {4:[62,63,64],5:[74,75,76],6:[84,85,86]}[n]:fsize(txt(g,q0),10.45)
   txt(g,{4:61,5:73,6:83}[n]).set('y',str(y+172.212905+(41 if n in [5,6] else 32)))
  for r in g.xpath('.//*[starts-with(@id,"xtick_")]//*[local-name()="text"]'): fsize(r,9.8 if n in [2,5] else 10.5)
  for r in g.xpath('.//*[starts-with(@id,"ytick_")]//*[local-name()="text"]'): fsize(r,10.45)
  if n==2:
   for i in [27,35]:fsize(txt(g,i),11)
   for r in g.xpath('.//*[starts-with(@id,"xtick_")]//*[local-name()="text"]'):
    r.set('y',str(y+172.212905+15))
  if n!=2:fsize(txt(g,{4:61,5:73,6:83}[n]),11)
  insert(s,move(g,dx-x,dy-y),'panel'+title[0])
  label(s,dx-90,dy-15,title,12.4,700)
 label(s,203,529,'B–D',10.9,700)
 for i,col,model in [(252,'#28658a','EN27'),(333,'#16816e','EN8')]:
  sub(s,'circle',cx=i,cy=525.3,r=3.3,fill=col)
  label(s,i+9,529,model,11)
 return s
def build():
 for i in range(1,12):
  if i in (2,6,10):
   export({2:calibration,6:missing,10:hospitals}[i](),i)
  else:
   old={1:1,3:3,4:4,5:5,7:8,8:10,9:11,11:13}[i]
   for a,b,e in [(src,out,'.svg'),(src,out,'.pdf'),(src,out,'.png'),(master/'PUBLICATION_TIFF_600DPI',tif,'.tiff')]:
    shutil.copyfile(a/(f'Figure_S{old:02}'+e), b/(f'Figure_S{i:02}'+e))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('master',type=Path)
 p.add_argument('dest',type=Path)
 args=p.parse_args()
 master=args.master.resolve(); src=master/'SUBMISSION'/'SUPPLEMENTARY_FIGURES'
 out=args.dest.resolve()/'SUPPLEMENTARY_FIGURES';tif=args.dest.resolve()/'TIFF'
 for path in (out,tif):
  if path.exists() and list(path.iterdir()):raise SystemExit(f'Use an empty target directory: {path}')
  path.mkdir(parents=True,exist_ok=True)
 build()
