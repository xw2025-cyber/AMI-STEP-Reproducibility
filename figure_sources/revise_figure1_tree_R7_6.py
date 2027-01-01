#!/usr/bin/env python3
"""Replace only the body of panel A in the R7.5 Figure 1 SVG with an eligibility tree."""
from lxml import etree as E
from pathlib import Path
import sys, hashlib

src, dst = map(Path, sys.argv[1:3])
doc = E.parse(str(src))
root = doc.getroot()
ns = "{http://www.w3.org/2000/svg}"
old = list(root)
assert old[1].text == "A" and old[2].text == "Study cohorts" and old[3].text == "B"
assert old[6].text == "Adults with AMI-associated" and old[39].text == "168 hospitals"
assert old[40].tag == ns+"rect"
retained = [E.tostring(x, method="c14n") for i,x in enumerate(old) if not 6 <= i <= 39]
for el in old[6:40]: root.remove(el)
g = E.Element(ns+"g", id="panel-A-eligibility-tree")
root.insert(6,g)
ink="#203243"; grey="#536574"; line="#CFD8DF"; blue="#405F7F"; purple="#786184"; rust="#A54D36"; neutral="#78929E"
font="Liberation Sans, Arial, sans-serif"
def add(tag,**attrs):
    return E.SubElement(g,ns+tag,{k.replace("_","-"):str(v) for k,v in attrs.items()})
def box(x,y,w,h,fill="#FFFFFF",stroke=line,sw=1.5):
    return add("rect",x=x,y=y,width=w,height=h,rx=5,fill=fill,stroke=stroke,stroke_width=sw)
def t(x,y,s,size=19,weight=400,color=grey,anchor="middle"):
    el=add("text",x=x,y=y,font_family=font,font_size=size,font_weight=weight,fill=color,text_anchor=anchor,letter_spacing=0)
    el.text=s
    return el
def ln(x1,y1,x2,y2,c=neutral,sw=1.6):
    return add("line",x1=x1,y1=y1,x2=x2,y2=y2,stroke=c,stroke_width=sw,stroke_linecap="round")
def down(x,y1,y2):
    assert y2>y1
    ln(x,y1,x,y2-5)
    add("path",d=f"M {x-4} {y2-6} L {x} {y2} L {x+4} {y2-6}",fill="none",stroke=neutral,stroke_width=1.6,stroke_linejoin="round",stroke_linecap="round")

# Shared eligibility gates: no unverifiable intermediate 30-day counts.
x=42; w=405; center=x+w/2
box(x,71,w,61,fill="#F4F7F8")
t(center,95,"AMI-associated hospitalizations",22,700,ink)
t(center,118,"ICD-9 410 series; ICD-10 I21/I22 series",18)
down(center,132,147)
box(x,147,w,104)
t(center,171,"Eligibility screening",20,700,ink)
t(center,195,"Age ≥18 years",18.5)
t(center,218,"First ICU stay per hospitalization",18.5)
t(center,241,"ICU stay >24 h",18.5)
down(center,251,266)
box(x,266,w,134)
t(center,290,"Transfer eligibility",20,700,ink)
t(center,314,"Alive transfer directly to non-ICU care",18.5)
t(center,337,"Within 30 days of ICU admission",18.5)
t(center,360,"Consistent hospital timing",18.5)
t(center,383,"48-h outcome ascertainable",18.5)

# Parallel cohort-specific flows; all day 7 to 30 transfers retained.
left=42; right=255; bw=192; centers=[left+bw/2,right+bw/2]
ln(center,400,center,413)
ln(centers[0],413,centers[1],413)
for cx in centers: down(cx,413,432)
for bx,c,fill,name,role1,role2,early,late,full,exclude1,exclude2,final,detail in [
    (left,blue,"#F1F5F8","MIMIC-IV","Development and","internal validation","5,057","639","5,696","No horizon","exclusions","5,696","5,365 patient groups"),
    (right,purple,"#F5F2F6","eICU-CRD","Multicentre","external evaluation","4,494","429","4,923","5 excluded","Nonpositive follow-up","4,918","168 hospitals"),
]:
    cx=bx+bw/2
    box(bx,432,bw,84,fill,c,1.5)
    t(cx,459,name,25,700,c)
    t(cx,482,role1,18)
    t(cx,503,role2,18)
    down(cx,516,532)
    box(bx,532,bw,100)
    t(cx,557,"Transfer timing",19,700,ink)
    t(bx+9,586,"By ICU day 7",17.5,400,grey,"start")
    t(bx+bw-9,586,early,23,700,ink,"end")
    t(bx+9,615,">7 to 30 days",17.5,400,grey,"start")
    t(bx+bw-9,615,late,23,700,ink,"end")
    down(cx,632,648)
    box(bx,648,bw,70)
    t(cx,672,"Full eligible cohort",18.5,400,grey)
    t(cx,702,full,29,700,ink)
    down(cx,718,734)
    box(bx,734,bw,66)
    t(cx,759,exclude1,19,700 if bx==right else 400,rust if bx==right else grey)
    t(cx,784,exclude2,17.5,400,grey)
    down(cx,800,821)
    box(bx,821,bw,109,fill,c,1.8)
    t(cx,870,final,36,700,c)
    t(cx,901,"Analysis stays",19,700,ink)

now=[E.tostring(el,method="c14n") for el in root if el is not g]
assert retained==now, "Original content outside panel A changed"
assert 5057+639==5696 and 4494+429==4923 and 4923-5==4918
doc.write(str(dst),encoding="UTF-8",xml_declaration=True,pretty_print=False)
print("A-only SVG edit; all other original SVG elements identical")
