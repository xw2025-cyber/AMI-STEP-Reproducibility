#!/usr/bin/env python3
"""Typography-only revision of the signed 13 supplemental SVGs."""
from pathlib import Path
from collections import Counter
from lxml import etree as ET
import csv,hashlib,json,re,subprocess,zipfile,shutil
import fitz
from PIL import Image,ImageDraw

BASE=Path('/workspace/scratch/ef993eee8a73/work/refined_supp_reader_v3_20261221')
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'REVIEW_13_FIGURES';OUT.mkdir(exist_ok=True)
NS='http://www.w3.org/2000/svg'
WIDTH=510.23622  # 180 mm at 72 pt/in, matching accepted main Figures 2–5

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def parse_style(s):
 return {k.strip():v.strip() for pair in s.split(';') if ':' in pair for k,v in [pair.split(':',1)]}
def css(style):return '; '.join(k.strip()+': '+v.strip() for k,v in style.items())
def geometry(root):
 kinds=('path','line','polyline','polygon','circle','ellipse')
 return Counter((ET.QName(e).localname,e.get('d'),e.get('points'),e.get('cx'),e.get('cy'),e.get('x1'),e.get('y1'),e.get('x2'),e.get('y2')) for e in root.iter() if isinstance(e.tag,str) and ET.QName(e).localname in kinds and not e.get('data-editorial'))
def texts(root,i):
 out=[]
 for e in root.iter():
  if not isinstance(e.tag,str) or ET.QName(e).localname!='text' or e.get('data-editorial'):continue
  s=''.join(e.itertext()).strip()
  if i==5:s=re.sub(r'^[ABC]  (?=Day [137]$)','',s)
  out.append(s)
 return Counter(out)

def update(src,dest,i):
 tree=ET.parse(str(src));root=tree.getroot();old=ET.parse(str(src)).getroot()
 vb=list(map(float,root.get('viewBox').split()))
 changes=[]
 if i==5:
  for old_label,prefix in (('Day 1','A  '),('Day 3','B  '),('Day 7','C  ')):
   candidates=[e for e in root.xpath('//*[local-name()="text"]') if ''.join(e.itertext()).strip()==old_label]
   assert len(candidates)==1,(i,old_label)
   candidates[0].text=prefix+old_label
  changes.append('Added A/B/C to the existing Day 1/3/7 panel headings')
 if i==9:
  for label,x in [('A  Patients selected for review','52'),('B  D7 deaths captured','310')]:
   e=ET.SubElement(root,'{%s}text'%NS,x=x,y='21')
   e.text=label;e.set('data-editorial','panel-heading')
   e.set('style','font-weight: 700; font-size: 9px; font-family: DejaVu Sans; text-anchor: start; fill: #243241')
  changes.append('Added A/B headings above the two unchanged capacity panels')
 if i==10:
  # The supplied SVG has all title glyphs outlined. Mask only four title
  # bounding areas, then reproduce the exact words as editable live text.
  headings=[('A  MIMIC · ROC',155,17),('B  MIMIC · PR',425,17),
            ('C  eICU · ROC',155,245),('D  eICU · PR',425,245)]
  for label,x,y in headings:
   mask=ET.SubElement(root,'{%s}rect'%NS,x=str(x-85),y=str(y-18),width='170',height='25')
   mask.set('style','fill: white; stroke: none');mask.set('data-editorial','title-mask')
   e=ET.SubElement(root,'{%s}text'%NS,x=str(x),y=str(y))
   e.text=label;e.set('data-editorial','panel-heading')
   e.set('style','font-weight: 700; font-size: 9px; font-family: DejaVu Sans; text-anchor: middle; fill: #243241')
  changes.append('Restored four outlined headings as editable, bold A–D panel text; original curves and legend outlines preserved')
 if i==5:
  # Three horizontal forests become two on top and one centred below.
  # The axes group is translated intact: every point and interval stays fixed.
  groups=root.xpath('//*[local-name()="g" and @id="axes_3"]');assert len(groups)==1
  groups[0].set('transform','translate(-330 405)')
  root.xpath('//*[local-name()="g" and @id="axes_2"]')[0].set('transform','translate(115 0)')
  backdrop=ET.Element('{%s}rect'%NS,x='0',y='407',width='910',height='413',style='fill: #ffffff')
  figure=root.xpath('//*[local-name()="g" and @id="figure_1"]')[0]
  figure.set('transform','translate(110 0)')
  figure.insert(1,backdrop)
  vb=[0,0,910,820]
  changes.append('Reflowed intact third forest panel below first two panels')
 if i in (3,7,12):
  extra={3:(90,960),7:(15,825),12:(40,900)}[i]
  group=root.xpath('//*[local-name()="g" and @id="figure_1"]')[0]
  group.set('transform',f'translate({extra[0]} 0)')
  vb[2]=extra[1]
  changes.append(f'Added left label margin without changing any data coordinates ({extra[0]} source pt)')
  if i==3:
   for which in (2,4):root.xpath(f'//*[local-name()="g" and @id="axes_{which}"]')[0].set('transform','translate(50 0)')
   for which in (3,4):root.xpath(f'//*[local-name()="g" and @id="axes_{which}"]')[0].set('transform',('translate(50 20)' if which==4 else 'translate(0 20)'))
   for which in (3,4):
    for e in root.xpath(f'//*[local-name()="g" and @id="axes_{which}"]//*[local-name()="text"]'):
     if ''.join(e.itertext()).strip()=='Mean absolute attribution (percentage points)':
      e.set('y',str(float(e.get('y'))+13))
   vb[3]+=38
   changes.append('Separated right-column label blocks from left-column plots')
  if i==12:
   for which,dx,dy in ((2,45,0),(3,90,0),(4,0,16),(5,45,16),(6,90,16)):
    root.xpath(f'//*[local-name()="g" and @id="axes_{which}"]')[0].set('transform',f'translate({dx} {dy})')
   for e in root.xpath('//*[local-name()="g" and @id="axes_5"]//*[local-name()="text"]'):
    label=''.join(e.itertext()).strip()
    if re.fullmatch(r'\d\.\d\d',label) and float(e.get('y','0'))>400:
     x,y=e.get('x'),e.get('y')
     e.set('transform',f'rotate(-28 {x} {y})')
     e.set('style',e.get('style','').replace('text-anchor: middle','text-anchor: end'))
    elif label=='Observed / expected':e.set('y',str(float(e.get('y'))+24))
   vb[3]+=40
   changes.append('Separated three columns in both rows without moving data within panels')
 if i==8:
  # Rotate only the dense numeric ticks of panel C and give its axis label
  # and panel D separate vertical space. Tick values are unchanged.
  top,bottom=root.xpath('./*[local-name()="svg"]')
  top.set('x','3')
  panel_c=top.xpath('.//*[local-name()="g" and @id="top_axes_3"]')
  assert len(panel_c)==1
  for e in panel_c[0].xpath('.//*[local-name()="text"]'):
   label=''.join(e.itertext()).strip()
   if re.fullmatch(r'[−-]?0\.\d{4}',label):
    x,y=e.get('x'),e.get('y')
    e.set('transform',f'rotate(-42 {x} {y})')
    e.set('style',e.get('style','').replace('text-anchor: middle','text-anchor: end'))
   elif label=='EN27 minus EN8' and float(e.get('y','0'))>230:
    x=e.get('x');e.set('y','280');e.set('transform',f'rotate(-0 {x} 280)')
  bottom.set('y','335')
  for e in root.xpath('./*[local-name()="text"]'):
   if ''.join(e.itertext()).strip().startswith('D  '):e.set('y','324')
  vb[3]=560
  changes.append('Rotated unchanged panel C ticks; separated its axis label from D')
 root.set('viewBox',' '.join(f'{v:g}' for v in vb))
 root.set('width',f'{WIDTH:.5f}pt')
 root.set('height',f'{WIDTH*vb[3]/vb[2]:.5f}pt')
 scale=WIDTH/vb[2]
 count=0;minsize=99
 for e in root.iter():
  if not isinstance(e.tag,str) or ET.QName(e).localname!='text':continue
  st=parse_style(e.get('style',''))
  label=''.join(e.itertext()).strip()
  size=st.get('font-size')
  if size:
   m=re.search(r'([\d.]+)',size)
   if not m:continue
   orig=float(m.group(1))
  else:
   shorthand=st.get('font','')
   m=re.search(r'([\d.]+)px',shorthand)
   if not m:continue
   orig=float(m.group(1));st.pop('font')
   st['font-weight']='700'
  is_panel=bool(re.match(r'^[A-F](?:\s|\b)',label)) and not label.startswith(('AUROC','APACHE','Average'))
  if is_panel:target=(6.8 if i==12 else 8.0 if i==3 else 8.2)
  elif orig>=9:target=8.0
  elif orig<7.5:target=6.8
  else:target=7.1
  if st.get('text-anchor','').strip()=='end' and len(label)>15:
   if i==3:target=6.4
   elif i==5:target=6.5
   elif i==12:target=6.4
  if i in (7,12) and label in ('Mean daily Brier score','Pair-weighted AUROC','Hospitals with cases and noncases'):
   e.set('transform','translate(-12 0) '+e.get('transform',''))
  if i==7 and label=='MIMIC OOF':target=6.8
  st['font-size']=f'{target/scale:.3f}px'
  st['font-family']="'DejaVu Sans', Arial, sans-serif"
  if is_panel:st['font-weight']='700'
  else:st.pop('font-weight',None)
  e.set('style',css(st));count+=1;minsize=min(minsize,target)
 # Subtle axes/grid strokes would otherwise disappear when a wide source
 # canvas is printed at 180 mm; raise only strokes below 0.55 pt.
 stroke_edits=0
 for e in root.iter():
  if not isinstance(e.tag,str) or ET.QName(e).localname not in ('path','line','polyline','polygon'):continue
  st=parse_style(e.get('style',''))
  sw=st.get('stroke-width')
  if not sw or st.get('stroke') in (None,'none'):continue
  m=re.match(r'([\d.]+)',sw)
  if m and float(m.group(1))*scale<.55:
   st['stroke-width']=f'{.55/scale:.3f}'
   e.set('style',css(st));stroke_edits+=1
 assert geometry(root)==geometry(old),f'Geometric path change: S{i}'
 assert texts(root,i)==texts(old,i),f'Scientific text content change: S{i}'
 dest.write_bytes(ET.tostring(tree,encoding='utf-8',xml_declaration=True))
 for ext in ('pdf','png'):
  p=dest.with_suffix('.'+ext)
  cmd=['inkscape',str(dest),f'--export-filename={p}',f'--export-type={ext}']
  if ext=='png':cmd.append('--export-dpi=300')
  subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 return {'figure':f'S{i:02d}','source_svg_sha256':sha(src),'output_svg_sha256':sha(dest),
         'output_pdf_sha256':sha(dest.with_suffix('.pdf')),'output_png_sha256':sha(dest.with_suffix('.png')),
         'page_width_pt':WIDTH,'page_height_pt':WIDTH*vb[3]/vb[2],
         'text_objects':count,'min_editable_text_pt':None if count==0 else minsize,
         'line_width_adjustments':stroke_edits,'layout':changes or ['Panel structure unchanged'],
         'path_geometry_unchanged':True,'text_content_unchanged':True}

def overview(qc):
 doc=fitz.open()
 for i in range(1,14):
  src=fitz.open(OUT/f'Figure_S{i:02d}.pdf')
  doc.insert_pdf(src);src.close()
 doc.save(ROOT/'SUPPLEMENT_FIGURES_13_AT_180MM.pdf',deflate=True);doc.close()
 # Contact sheet for navigation; inspect individual 180 mm pages for print size.
 page_w,page_h=1190,1684
 imgs=[]
 for i in range(1,14):
  im=Image.open(OUT/f'Figure_S{i:02d}.png').convert('RGB')
  im.thumbnail((545,505))
  imgs.append(im)
 for pageidx in range(2):
  canvas=Image.new('RGB',(page_w,page_h),'white');draw=ImageDraw.Draw(canvas)
  for k in range(8):
   idx=pageidx*8+k
   if idx>=13:break
   col,row=k%2,k//2;x=30+col*575;y=30+row*410
   im=imgs[idx].copy();im.thumbnail((535,365))
   draw.text((x,y),f'Supplementary Figure S{idx+1}',fill='#243241')
   canvas.paste(im,(x+(535-im.width)//2,y+28+(365-im.height)//2))
  canvas.save(ROOT/f'CONTACT_SHEET_{pageidx+1}.png')
 pages=fitz.open()
 for j in range(1,3):
  im=ROOT/f'CONTACT_SHEET_{j}.png'
  pg=pages.new_page(width=595,height=842)
  pg.insert_image(pg.rect,filename=str(im))
 pages.save(ROOT/'CONTACT_SHEET_13.pdf',deflate=True);pages.close()

def main():
 arr=[]
 for i in range(1,14):
  src=BASE/'PUBLICATION_FIGURES'/f'Figure_S{i:02d}.svg'
  arr.append(update(src,OUT/src.name,i))
 overview(arr)
 (ROOT/'FIGURE_STYLE_QC.json').write_text(json.dumps(arr,indent=2))
 print('RENDERED',len(arr),'FIGURES')

if __name__=='__main__':main()
