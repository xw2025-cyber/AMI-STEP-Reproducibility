'use strict';
// AMI-STEP. Stand-alone editorial drawing based on the R11.9 manuscript & Table 2.
// Run with Node.js. All dimensions in tenths of a mm, all text is live.
const fs=require('fs'), ico=require('./icons');
const navy='#163559', ink='#172f44', sub='#40576d',blue='#215389',teal='#007876',green='#08696c',red='#ac452a', white='#ffffff', rule='#bfced9';
let v=[];
function add(s){v.push(s)}
function group(id){add('<g id="'+id+'">')}
function end(){add('</g>')}
function text(x,y,s,size=27,fill=ink,b=0,a='middle',spacing=0){add('<text x="'+x+'" y="'+y+'" font-size="'+size+'" fill="'+fill+'" font-weight="'+(b?700:400)+'" text-anchor="'+a+'"'+(spacing?' letter-spacing="'+spacing+'"':'')+'>'+s+'</text>')}
function line(x,y,x2,y2,stroke=rule,w=2){add('<line x1="'+x+'" y1="'+y+'" x2="'+x2+'" y2="'+y2+'" stroke="'+stroke+'" stroke-width="'+w+'"/>')}
function dot(x,y,r,f,stroke="none",sw=0){add('<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+f+'" stroke="'+stroke+'" stroke-width="'+sw+'"/>')}
function box(x,y,w,h,f){add('<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" fill="'+f+'"/>')}
function path(d,fill,s='none',w=0){add('<path d="'+d+'" fill="'+fill+'" stroke="'+s+'" stroke-width="'+w+'"/>')}
function illustration(id,x,y,w,area=100,data=null){
 const art=data||fs.readFileSync(__dirname+'/'+id+'.svg','utf8').replace(/^[\s\S]*?<svg[^>]*>/,'').replace(/<\/svg>\s*$/,'');
 add('<g id="art-'+id+'" transform="translate('+x+' '+y+') scale('+(w/area)+')">'+art+'</g>')
}
const H=1080;
add('<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="'+H/10+'mm" viewBox="0 0 1800 '+H+'" font-family="Arial, Liberation Sans, sans-serif">')
add('<title>AMI-STEP — Predicting 7-day in-hospital mortality after ICU transfer</title>')
add('<desc>In adults with acute myocardial infarction, two elastic-net models estimate cumulative in-hospital mortality from day 1 to day 7 after transfer. The eICU-CRD validation included 4,918 evaluable stays from 168 hospitals.</desc>')
box(0,0,1800,H,white)
group('Title')
text(29,67,'<tspan fill="'+navy+'">AMI-</tspan><tspan fill="'+teal+'">STEP</tspan>',58,navy,1,'start',-1.5)
line(334,19,334,78,'#98aebb',2.5)
text(370,65,'Predicting 7-day in-hospital mortality after ICU transfer',51,ink,1,'start',-0.1)
end()
group('Headings')
box(0,175,550,H-175,'#f0f4f9')
box(565,175,625,H-175,'#f6f8fb')
box(1205,175,595,H-175,'#eef6f5')
path('M0 102 H539 L563 141 L539 180 H0Z',navy)
path('M552 102 H1179 L1203 141 L1179 180 H552 L576 141Z',blue)
path('M1192 102 H1800 V180 H1192 L1216 141Z',green)
text(275,154,'Clinical setting',38,white,1)
text(877,154,'Model development',38,white,1)
text(1502,154,'External validation',38,white,1)
end()
group('Clinical-setting')
text(275,241,'Acute myocardial infarction',35,navy,1)
illustration('bed',14,349,520,480)
path('M231 450 L370 304 L412 425Z','#dbe5ef')
line(231,450,370,304,'#7e99af',1.9)
line(231,450,412,425,'#7e99af',1.9)
dot(231,450,11,'#fff',red,3)
dot(231,450,6,'#bf5740')
dot(412,355,96,'#fff','#92abbe',2)
illustration('heart',335,271,154,220)
text(38,297,'Data cutoff',27,sub,0,'start')
text(38,334,'2 h before transfer',28,navy,1,'start')
group('Follow-up')
const x0=46,x1=502,dx=(x1-x0)/7,sy=753
text(x0-6,722,'Transfer out of the ICU',28,navy,1,'start')
text(x1+6,722,'Day 7',28,navy,1,'end')
line(x0,sy,x1,sy,blue,6)
line(x0+dx*2,sy,x1,sy,'#c65b3e',6)
for(let i=0;i<8;i++){dot(x0+dx*i,sy,[0,2,7].includes(i)?10:5.8,i>=2?'#bd5439':blue)}
text(x0+dx*2,798,'48 h',27,red,1)
end()
line(35,835,515,835)
text(275,881,'eICU-CRD',30,navy,1)
text(275,959,'37.2%',70,red,1)
text(275,1006,'of deaths by day 7 occurred',28,ink)
text(275,1044,'after the first 48 h (58/156)',28,ink)
end()
group('Development')
text(877,241,'MIMIC-IV',38,blue,1)
text(877,286,'5,696 ICU stays',30,ink)
line(600,319,1155,319)
text(877,371,'Elastic-net competing-risk models',32,navy,1)
text(877,417,'<tspan fill="'+blue+'" font-weight="700">EN27</tspan> · 27 predictors',29,ink,0,'middle')

group('Eight-predictors')
const cx=877,cy=668
const point=(a,r)=>[cx+r*Math.cos(a*Math.PI/180),cy+r*Math.sin(a*Math.PI/180)].map(n=>n.toFixed(2)).join(' ')
const colors=['#286398','#3279a8','#3e88a4','#2c8b93','#007c79','#196b83','#205d84','#204c7f']
for(let i=0;i<8;i++){
 const theta=45*i-90;
 const a=theta-21,b=theta+21
 path('M'+point(a,106)+' A106 106 0 0 1 '+point(b,106)+' L'+point(b,92)+' A92 92 0 0 0 '+point(a,92)+'Z',colors[i])
}
dot(cx,cy,88,teal)
text(cx,cy+3,'EN8',55,white,1)
text(cx,cy+37,'8 predictors',25,white)
function icon(key,x,y,w,label){
 illustration(key,x-w/2,y-w/2,w,100,ico[key])
 const parts=label.split('|')
 parts.forEach((word,i)=>text(x,y+(parts.length===1 ? 64 : 62)+i*30,word,26,ink,1))
}
icon('age',702,483,84,'Age')
icon('sex',877,483,78,'Sex')
icon('time',1056,483,85,'Elapsed ICU stay')
icon('map',667,637,85,'Lowest hourly|MAP')
icon('hr',1086,637,87,'Mean hourly|HR')
icon('ox',689,822,88,'Lowest hourly|SpO₂')
icon('brain',877,822,84,'Latest|GCS score')
icon('kidney',1063,822,85,'Serum|creatinine')
end()
line(600,943,1155,943)
text(877,988,'Cumulative mortality risk, days 1–7',30,navy,1)
text(877,1035,'Competing event: live hospital discharge',26,sub)
end()
group('External-validation')
text(1502,241,'eICU-CRD',38,green,1)
text(1502,286,'4,918 evaluable stays · 168 hospitals',28,ink)
line(1240,319,1765,319)
text(1502,371,'Day 7 AUROC (95% CI)',32,navy,1)
const chartx=a=>1290+(a-.80)*4200;
function auroc(label,y,mean,l,u,c){
 text(1240,y,label,31,c,1,'start')
 text(1760,y,mean.toFixed(3)+' ('+l.toFixed(3)+'–'+u.toFixed(3)+')',30,ink,1,'end')
 let yy=y+34
 line(chartx(l),yy,chartx(u),yy,c,5)
 for(const i of [l,u])line(chartx(i),yy-10,chartx(i),yy+10,c,3.6)
 if(label==='EN8')dot(chartx(mean),yy,11,c);else box(chartx(mean)-10,yy-10,20,20,c)
}
auroc('EN27',431,.843,.815,.875,blue)
auroc('EN8',532,.874,.848,.897,teal)
line(chartx(.8),608,chartx(.9),608,sub,1.8)
for(let tick of [.80,.85,.90]){
 line(chartx(tick),608,chartx(tick),617,sub,2)
 text(chartx(tick),646,tick.toFixed(2),25,sub)
}
line(1240,683,1765,683)
text(1502,736,'Simulated review at 10% capacity',32,navy,1)
text(1502,779,'492 highest-risk stays per model',28,ink)
text(1240,837,'Share of all 7-day deaths captured',28,sub,1,'start')
function capacity(label,n,share,y,c){
 text(1240,y,label,30,c,1,'start')
 text(1763,y,n+' of 156  ('+share+'%)',30,ink,1,'end')
 box(1240,y+15,525,26,'#d4e1e2')
 box(1240,y+15,525*n/156,26,c)
}
capacity('EN27',83,'53.2',900,blue)
capacity('EN8',88,'56.4',1006,teal)
end()
add('</svg>\n')
fs.writeFileSync(__dirname+'/AMI_STEP_Central_Illustration_v2.svg',v.join('\n'))
