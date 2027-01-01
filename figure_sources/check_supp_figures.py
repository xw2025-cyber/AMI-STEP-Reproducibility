"""Inspect tidy, composed supplementary figures; pass R11.8 and either publication package or isolated build folder."""
import hashlib, re, json, sys
from pathlib import Path
from PIL import Image
import fitz
from lxml import etree as E
base=Path(sys.argv[1]);out=Path(sys.argv[2])
figs=out/'SUBMISSION'/'SUPPLEMENTARY_FIGURES'
if not figs.exists():figs=out/'SUPPLEMENTARY_FIGURES'
tif=out/'PUBLICATION_TIFF_600DPI'
if not tif.exists():tif=out/'TIFF'
src=base/'SUBMISSION'/'SUPPLEMENTARY_FIGURES'
old_tif=base/'PUBLICATION_TIFF_600DPI'
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
def signature(root,gid):
 ax=root.xpath('.//*[@id=$id]',id=gid)
 assert len(ax)==1,gid
 ret=[]
 for el in ax[0].xpath('.//*[local-name()="path" or local-name()="use"]'):
  if any(z.tag.endswith('defs') or 'legend_' in z.get('id','') for z in el.iterancestors()): continue
  desc={k:v for k,v in el.attrib.items() if not (k in ['id','clip-path'] or k.endswith('href'))}
  url=el.get('{http://www.w3.org/1999/xlink}href')
  if url:
   target=root.xpath('.//*[@id=$id]',id=url[1:])[0]
   desc['marker']={k:v for k,v in target.attrib.items() if k!='id'}
  clip=el.get('clip-path')
  if clip:
   rect=root.xpath('.//*[@id=$id]',id=clip[5:-1])[0][0]
   desc['clip']=dict(rect.attrib)
  ret.append(desc)
 return ret
def name(n): return f'Figure_S{n:02d}'
map_fixed={1:1,3:3,4:4,5:5,7:8,8:10,9:11,11:13}
map_comp={2:[(2,2,'calibration')],6:[(6,1,'measured'),(6,2,'measured'),(6,3,'measured'),(7,1,'masked'),(7,2,'masked')],10:[(12,2,'panelA'),(12,4,'panelB'),(12,5,'panelC'),(12,6,'panelD')]}
check=[]
for i in range(1,12):
 n=name(i)
 pdf=fitz.open(figs/(n+'.pdf')); p=pdf[0]
 assert len(pdf)==1
 with Image.open(tif/(n+'.tiff')) as t:
  assert all(abs(x-600)<0.1 for x in t.info['dpi'])
  dpi=t.info['dpi']
  res=t.size
  t.verify()
 with Image.open(figs/(n+'.png')) as t:
  assert abs((t.width/t.height)/(res[0]/res[1])-1)<0.01
  t.verify()
 rec={'figure':n,'tiff_dpi':float(dpi[0]),'tiff_pixels':res}
 if i in map_fixed:
  old=name(map_fixed[i])
  for u,v,e in [(src,figs,'.svg'),(src,figs,'.pdf'),(src,figs,'.png'),(old_tif,tif,'.tiff')]:
   assert sha(u/(old+e))==sha(v/(n+e))
  rec['source_byte_match']=old
 else:
  assert not p.get_images()
  spans=[s for b in p.get_text('dict')['blocks'] if b['type']==0 for line in b['lines'] for s in line['spans']]
  assert min(s['size'] for s in spans)>=7.0
  for sp in spans:assert p.rect.contains(fitz.Rect(sp['bbox'])),sp
  rec['min_pt']=round(min(s['size'] for s in spans),2)
  rec['unchanged_SVG_path_and_marker_instances_per_panel']=[]
  svg=E.parse(str(figs/(n+'.svg')))
  for o,ax,tag in map_comp[i]:
   z=E.parse(str(src/(name(o)+'.svg')))
   old=signature(z,'axes_'+str(ax))
   new=signature(svg,tag+'_axes_'+str(ax))
   assert old==new and len(new)>0, (o,ax,tag,len(old),len(new))
   rec['unchanged_SVG_path_and_marker_instances_per_panel'].append(len(new))
 check.append(rec)
print(json.dumps(check,indent=2))
