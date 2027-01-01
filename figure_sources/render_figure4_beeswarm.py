#!/usr/bin/env python3
"""Restyle the frozen R11.4 Figure4 SVG without computing SHAP or fitting models.
Dependencies: Python 3 with lxml, numpy, Pillow, PyMuPDF; Inkscape CLI.
Usage: python3 render_figure4_beeswarm.py /path/to/MAIN_FIGURES /path/to/preview_output
"""
import argparse, base64, hashlib, io, json, re, subprocess, tempfile
from pathlib import Path
from collections import Counter
import numpy as np
from lxml import etree as E
from PIL import Image
import fitz

NS='http://www.w3.org/2000/svg'
XL='http://www.w3.org/1999/xlink'
STEM='Figure4_Beeswarm_Preview'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def one(t,id):
    a=t.xpath('//*[@id=$id]',id=id); assert len(a)==1,id
    return a[0]
def digest_element(t,k): return hashlib.sha256(E.tostring(one(t,k),method='c14n')).hexdigest()
def rgb(h): return np.array(tuple(bytes.fromhex(h.lstrip('#'))),dtype=float)
def hexrgb(a): return '#'+''.join(f'{i:02x}' for i in np.rint(a).astype(int))
def palette(t):
    # Dense blue -> violet -> hot pink, with a shared monotone feature-value scale.
    stops=[(0.0,'#008bfa'),(.5,'#8029bd'),(1.0,'#ff0054')]
    lo,hi=(stops[0],stops[1]) if t<=.5 else (stops[1],stops[2])
    return hexrgb(rgb(lo[1])+(t-lo[0])/(hi[0]-lo[0])*(rgb(hi[1])-rgb(lo[1])))
def row_center(a,index):
    p=a.xpath('./*[starts-with(@id,"line2d_")]')[index].xpath('./*[local-name()="path"]')[0]
    v=re.match(r'M\s+([.\d]+)\s+([.\d]+)',p.get('d'))
    assert v; return float(v.group(2))

def main(src,out):
    out.mkdir(parents=True,exist_ok=True)
    for ext in ('svg','pdf','png'): assert (src/f'Figure4.{ext}').is_file()
    t=E.parse(str(src/'Figure4.svg'))
    original=E.parse(str(src/'Figure4.svg'))
    # Recover actual plotted, not inferred or synthetic, source points and color values.
    colbar=one(t,'axes_3')
    im=colbar.xpath('.//*[local-name()="image"]')[0]
    bar_png=im.get('{'+XL+'}href').split(',',1)[1]
    bar=np.array(Image.open(io.BytesIO(base64.b64decode(bar_png))).convert('RGB'))
    strip=bar[bar.shape[0]//2].astype(float)
    cache={}
    max_residual=0.
    qc=[]
    all_count=0
    for aid, expected, max_half in [('axes_1',15,4.85),('axes_2',8,7.25)]:
        a=one(t,aid)
        rows=a.xpath('./*[starts-with(@id,"PathCollection_")]')
        assert len(rows)==expected
        for i,row in enumerate(rows):
            u=row.xpath('.//*[local-name()="use"]')
            assert len(u)==256
            coord=np.array([float(v.get('x')) for v in u])
            center=row_center(a,i)
            # Classic deterministic beeswarm: pack vertically in narrow x bins.
            # Keep the horizontal coordinates EXACTLY as stored in the original SVG.
            bins=np.floor((coord-coord.min())/1.32+0.5).astype(int)
            max_bin=max(Counter(bins).values())
            spacing=min(1.2, max_half/max(1,(max_bin-1)/2))
            rng=np.random.default_rng(14000+int(row.get('id').split('_')[-1]))
            for idx in np.unique(bins):
                ids=np.flatnonzero(bins==idx)
                ids=rng.permutation(ids)
                offsets=(np.arange(len(ids))-(len(ids)-1)/2)*spacing
                for j,off in zip(ids,offsets):
                    u[j].set('y',f'{center+off:.6f}')
            for v in u:
                old=v.get('style')
                m=re.search(r'fill:\s*(#[0-9a-fA-F]{6})',old);assert m,old
                c=m.group(1)
                if c not in cache:
                    d=np.sum((strip-rgb(c))**2,axis=1)
                    winners=np.flatnonzero(d==d.min())
                    residual=float(np.sqrt(d.min()))
                    max_residual=max(max_residual,residual)
                    if residual>2:
                        # Missingness colors are retained, never assigned a fabricated feature value.
                        assert np.ptp(rgb(c))<8, (c,residual)
                        cache[c]=c
                    else:
                        cache[c]=palette(float(winners.mean()/(len(strip)-1)))
                v.set('style',f'fill: {cache[c]}; fill-opacity: 0.92')
            # Circle path, radius 0.76 pt, reduced for compact publication-style beeswarm.
            path=row.xpath('./*[local-name()="defs"]/*[local-name()="path"]')
            assert len(path)==1
            path[0].set('d','M 0 0.76 A 0.76 0.76 0 1 1 0 -0.76 A 0.76 0.76 0 1 1 0 0.76 Z')
            oldrow=one(original,row.get('id')).xpath('.//*[local-name()="use"]')
            assert [x.get('x') for x in u]==[x.get('x') for x in oldrow]
            qc.append({'panel':aid,'row_id':row.get('id'),'points':len(u),'x_coordinates_exact':True,'max_vertical_offset_pt':round(max(abs(float(x.get('y'))-center) for x in u),4)})
            all_count+=len(u)
        # Soften horizontal guides; baseline zero line and all axis ticks remain.
        for g in a.xpath('./*[starts-with(@id,"line2d_")]')[:expected]:
            p=g.xpath('./*[local-name()="path"]')[0]
            p.set('style','fill: none; stroke: #e3e5e8; stroke-width: 0.38; stroke-dasharray: 1.25, 1.25; stroke-linecap: round')
    assert all_count==5888
    # Replace the original embedded raster color bar with 3-stop vector gradient.
    i=colbar.index(im); colbar.remove(im)
    defs=E.Element('{'+NS+'}defs')
    grad=E.SubElement(defs,'{'+NS+'}linearGradient',id='FeatureValueBlueMagenta',x1='0%',x2='100%',y1='0%',y2='0%')
    for p in (0,.5,1):
        E.SubElement(grad,'{'+NS+'}stop',offset=f'{p*100}%',attrib={'stop-color':palette(p)})
    colbar.insert(i,defs)
    rect=E.Element('{'+NS+'}rect',x='221.952756',y='11.055118',width='81.637795',height='4.974803',fill='url(#FeatureValueBlueMagenta)')
    colbar.insert(i+1,rect)
    unchanged=['axes_4','axes_5','text_120','text_121','text_122','text_123']
    assert all(digest_element(t,k)==digest_element(original,k) for k in unchanged)
    svg=out/(STEM+'.svg')
    t.write(str(svg),encoding='utf-8',xml_declaration=True)
    # Export upper revised vector layer, re-use ORIGINAL PDF for the lower panels.
    # PNG/TIFF re-use exact original lower pixels to protect C/D.
    png=out/(STEM+'.png')
    pdf=out/(STEM+'.pdf')
    oldpdf=fitz.open(src/'Figure4.pdf')
    assert len(oldpdf)==1
    oldpage=oldpdf[0]; w,h=oldpage.rect.width,oldpage.rect.height
    split=287.5  # white inter-panel gap; no data objects cross this line
    with tempfile.TemporaryDirectory() as temp:
        uppdf=Path(temp)/'upper.pdf'
        subprocess.run(['inkscape',str(svg),'--export-type=pdf',f'--export-filename={uppdf}'],check=True)
        upper=fitz.open(uppdf)
        final=fitz.open()
        page=final.new_page(width=w,height=h)
        a=fitz.Rect(0,0,w,split); b=fitz.Rect(0,split,w,h)
        page.show_pdf_page(a,upper,0,clip=a)
        page.show_pdf_page(b,oldpdf,0,clip=b)
        final.save(pdf,garbage=4,deflate=True)
        fullpng=Path(temp)/'full.png'
        origim=Image.open(src/'Figure4.png').convert('RGB')
        subprocess.run(['inkscape',str(svg),'--export-type=png',f'--export-width={origim.width}',f'--export-height={origim.height}',f'--export-filename={fullpng}'],check=True)
        revised=Image.open(fullpng).convert('RGB')
        assert revised.size==origim.size,(revised.size,origim.size)
        cut=round(split/h*origim.height)
        revised.paste(origim.crop((0,cut,origim.width,origim.height)),(0,cut))
        assert np.array_equal(np.asarray(revised)[cut:],np.asarray(origim)[cut:])
        revised.save(png,dpi=(600,600),optimize=True)
        revised.save(out/(STEM+'.tiff'),dpi=(600,600),compression='tiff_lzw')
        final.close(); upper.close()
    # Compare PDF lower region rendered independently to ensure original C/D preserved.
    outpdf=fitz.open(pdf)
    clip=fitz.Rect(0,split+1,w,h)
    r1=oldpage.get_pixmap(matrix=fitz.Matrix(2,2),clip=clip,alpha=False)
    r2=outpdf[0].get_pixmap(matrix=fitz.Matrix(2,2),clip=clip,alpha=False)
    d=np.abs(np.frombuffer(r1.samples,dtype=np.uint8).astype(int)-np.frombuffer(r2.samples,dtype=np.uint8).astype(int))
    print('C/D PDF render delta mean',d.mean(),'max',d.max(), 'changed',np.count_nonzero(d))
    assert d.mean()<0.01
    q={'status':'CANDIDATE_PREVIEW_NOT_APPROVED','source':'R11.4 Figure4 (original plotted SHAP points, not full patient-level arrays)',
       'source_sha256':{e:sha(src/f'Figure4.{e}') for e in ('svg','pdf','png')},
       'n_stays_per_model_in_frozen_legend':256,'n_scatter_points':all_count,'panel_A_points':3840,'panel_B_points':2048,
       'x_coordinates_exact':True,'mean_abs_shap_labels_rankings_axis_scale_unchanged':True,
       'old_color_to_new_palette':'Matched original encoded RGB values to original colorbar; remapped to same relative color scale; no new predictor values inferred.',
       'maximum_colorbar_rgb_distance':max_residual,'C_D_svg_elements_exact':unchanged,
       'C_D_png_pixels_exact_below_split':True,'C_D_pdf_render_mean_abs_channel_diff':float(d.mean()),
       'C_D_pdf_render_max_abs_channel_diff':int(d.max()),'split_y_pt':split,'pixel_size':list(revised.size),
       'rows':qc,'no_SHAP_recalculation':True,'no_model_training':True,'no_other_figure_changed':True}
    def text_signature(tree):
        return [(v.getparent().get('id'), ''.join(v.itertext()), dict(v.attrib)) for v in tree.xpath('//*[local-name()="text"]')]
    assert text_signature(original)==text_signature(t)
    tif=Image.open(out/(STEM+'.tiff'))
    assert tif.size==revised.size and tif.tobytes()==revised.tobytes()
    q['all_text_and_text_positions_exact']=True
    q['TIFF_equals_PNG_pixels']=True
    q['TIFF_dpi']=[float(x) for x in tif.info['dpi']]
    (out/'QC.json').write_text(json.dumps(q,indent=2)+'\n')
    print(json.dumps({k:v for k,v in q.items() if k!='rows'},indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('output',type=Path)
    x=p.parse_args();main(x.source,x.output)
