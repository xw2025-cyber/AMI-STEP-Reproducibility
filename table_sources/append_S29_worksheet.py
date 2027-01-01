from pathlib import Path
from lxml import etree as E
from zipfile import ZipFile, ZIP_DEFLATED
from copy import deepcopy,copy
import json
from openpyxl import load_workbook
base=next(Path('work').rglob('*S01_S28_Source_Wording*.xlsx'))
src=Path('build/S29_standalone.xlsx')
out=Path('build/AMI_STEP_V26_Supplementary_Tables_S01_S29.xlsx')
ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
rel='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
pkgrel='http://schemas.openxmlformats.org/package/2006/relationships'
ct='http://schemas.openxmlformats.org/package/2006/content-types'
def tag(n):return '{%s}%s'%(ns,n)
def dump(x): return E.tostring(x,encoding='utf-8',xml_declaration=True)
with ZipFile(base) as b,ZipFile(src) as s:
 # Transfer only the authored S29 sheet. Preserve all original worksheet XML
 # and original style definitions; append the new style definitions with remapped indices.
 a=E.fromstring(b.read('xl/styles.xml')); n=E.fromstring(s.read('xl/styles.xml'))
 m={}
 for kind,attr in [('fonts','fontId'),('fills','fillId'),('borders','borderId')]:
  old,new=a.find(tag(kind)),n.find(tag(kind));offset=len(old)
  for el in new:old.append(deepcopy(el))
  old.set('count',str(len(old)));m[attr]={i:offset+i for i in range(len(new))}
 old,new=a.find(tag('numFmts')),n.find(tag('numFmts')); ids={int(x.get('numFmtId')) for x in old}; nm={}
 for el in new:
  ni=int(el.get('numFmtId'));di=max(ids|{163})+1;ids.add(di);cp=deepcopy(el);cp.set('numFmtId',str(di));old.append(cp);nm[ni]=di
 old.set('count',str(len(old)))
 old,new=a.find(tag('cellXfs')),n.find(tag('cellXfs'));off=len(old)
 for el in new:
  cp=deepcopy(el)
  for attr,mp in m.items():
   if attr in cp.attrib:cp.set(attr,str(mp[int(cp.get(attr))]))
  if int(cp.get('numFmtId','0')) in nm:cp.set('numFmtId',str(nm[int(cp.get('numFmtId'))]))
  assert cp.get('xfId','0')=='0';old.append(cp)
 old.set('count',str(len(old)))
 sh=E.fromstring(s.read('xl/worksheets/sheet1.xml'))
 assert not sh.findall('.//'+tag('c')+'[@t="s"]')
 for c in sh.findall('.//'+tag('c')):
  if 's' in c.attrib:c.set('s',str(off+int(c.get('s'))))
 # Use a single printed page, as in the surrounding publication tables.
 prop=E.Element(tag('sheetPr'));E.SubElement(prop,tag('pageSetUpPr'),fitToPage='1');sh.insert(0,prop)
 E.SubElement(sh,tag('pageMargins'),left='0.3',right='0.3',top='0.4',bottom='0.4',header='0.2',footer='0.2')
 E.SubElement(sh,tag('pageSetup'),paperSize='9',orientation='landscape',fitToWidth='1',fitToHeight='1')
 w=E.fromstring(b.read('xl/workbook.xml'));E.SubElement(w.find(tag('sheets')),tag('sheet'),name='Table_S29',sheetId='29',attrib={'{%s}id'%rel:'rIdSupplementaryS29'})
 dn=w.find(tag('definedNames'))
 if dn is None:dn=E.SubElement(w,tag('definedNames'))
 d=E.SubElement(dn,tag('definedName'),name='_xlnm.Print_Area',localSheetId='28');d.text="'Table_S29'!$A$1:$C$17"
 rs=E.fromstring(b.read('xl/_rels/workbook.xml.rels'));E.SubElement(rs,'{%s}Relationship'%pkgrel,Id='rIdSupplementaryS29',Type=rel+'/worksheet',Target='/xl/worksheets/sheet29.xml')
 cts=E.fromstring(b.read('[Content_Types].xml'));E.SubElement(cts,'{%s}Override'%ct,PartName='/xl/worksheets/sheet29.xml',ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
 changes={'xl/styles.xml':dump(a),'xl/workbook.xml':dump(w),'xl/_rels/workbook.xml.rels':dump(rs),'[Content_Types].xml':dump(cts)}
 with ZipFile(out,'w',ZIP_DEFLATED) as z:
  for i in b.infolist():z.writestr(i,changes.get(i.filename,b.read(i.filename)))
  z.writestr('xl/worksheets/sheet29.xml',dump(sh))
with ZipFile(base) as b,ZipFile(out) as o:
 for k in b.namelist():
  if k not in changes:assert b.read(k)==o.read(k),k
a,b=load_workbook(base),load_workbook(out)
assert b.sheetnames==a.sheetnames+['Table_S29']
for sn in a.sheetnames:
 x,y=a[sn],b[sn]
 assert x.max_row==y.max_row and x.max_column==y.max_column
 for rr,ss in zip(x.iter_rows(),y.iter_rows()):
  for c,d in zip(rr,ss):assert c.value==d.value and c.number_format==d.number_format and copy(c.font)==copy(d.font) and copy(c.alignment)==copy(d.alignment) and copy(c.fill)==copy(d.fill) and copy(c.border)==copy(d.border),(sn,c.coordinate)
rows=json.loads(Path('build/rows.json').read_text())['rows']
assert [list(r) for r in b['Table_S29'].values]==rows
print('PASS: identical S01–S28 worksheet XML, values and styles; S29 exact aggregate rows',out)
