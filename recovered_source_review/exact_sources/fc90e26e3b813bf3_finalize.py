"""Apply the verified, aggregate-only S9 result to the R11.10 publication copy."""
from pathlib import Path
import datetime, io, json, re, shutil, csv, zipfile, hashlib
from xml.etree import ElementTree as ET
import docs, correct as c
from correct import need,sha
HERE=Path(__file__).resolve().parent
S9='xl/worksheets/sheet9.xml'
PART='word/document.xml'
JOB='R11.10_F2CI89_S9review_20261230'
def load(f):return json.loads(f.read_text(encoding='utf8'))
def digest(b):return hashlib.sha256(b).hexdigest()
def text(f):return f.read_text(encoding='utf8')
def only(x):return docs._one(x,'unique source file')
def readpart(f,part=PART):
    with zipfile.ZipFile(f)as z:return z.read(part)
def xmltxt(f):return ''.join(ET.fromstring(readpart(f)).itertext())
def checks9(d):
    need(c.cached(d),'复核版 S9 的汇总数据或校验记录不完整')
    v=load(d/'S9_VERIFIED.json')
    import locate
    b=v['binding']
    for k,x in dict(n=4918,deaths=156,hospitals=168,changed_scores=25,daily_checks=14,score_column='reviewed_candidate_total').items():
        need(b[k]==x,'SOFA 复核口径不符 '+k)
    need(0<=b['max_abs_error_14']<=1e-12 and b['source_sha256']=={k:a[1]for k,a in locate._FILES.items()},'SOFA 输入版本不匹配')
    need(c.same(b['AUROC'],locate._F2[-1,0]) and c.same(b['AP'],locate._F2[-1,1]),'SOFA D7 核验失败')
    need(b['reviewed_sha256']!=b['prior_sha256'] and all(re.fullmatch('[a-f0-9]{64}',s) for s in (b['reviewed_sha256'],b['prior_sha256'],v['draws_sha256'])),'缺少评分版本或抽样记录')
    return v
def excel(old,f,changes):
    with zipfile.ZipFile(io.BytesIO(old))as z,zipfile.ZipFile(f)as w:
        need(w.namelist()==z.namelist() and w.testzip() is None,'工作簿结构改变')
        need(all(z.read(n)==w.read(n)for n in z.namelist() if n!=S9),'S9 之外的工作表被修改')
        need(len([n for n in z.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+.xml',n)])==26,'应有 26 份补表')
        get=lambda a:{e.attrib['r']:''.join(e.itertext()) for e in ET.fromstring(a.read(S9)).iter()if e.tag.endswith('}c')}
        o,u=get(z),get(w);allow={j+str(i):v for i,t in changes.items()for j,v in t.items()}
        need(o.keys()==u.keys() and len(allow)==35 and all(u[k]==allow.get(k,o[k]) for k in u),'S9 单元格范围或值核对失败')
        return sorted(k for k in u if u[k]!=o[k])
def combine(old,new):
    for fn,fields,num in [(c.A,['comparison','model'],18),(c.BFILE,['comparison','contrast','metric'],48)]:
        key=lambda r:tuple(r[a]for a in fields)
        base=c.read(old/('ALL_SIX_'+fn));sub=c.read(new/fn)
        v={key(t):t for t in sub};out=[v.get(key(r),r)for r in base]
        need(len(out)==len(set(map(key,out)))==num and set(v)<=set(map(key,base)),'匹配结果缺行')
        f=new/('ALL_SIX_'+fn);c.rows(f,out)
        need(c.read(f)==out,'合并表回读失败')
        need(all(r==s for r,s in zip(base,out) if not c.hit(r) or r.get('model') in c.MODELS),'其他比较发生改变')
        if fn==c.BFILE:
            q=[r for r in out if r['metric']=='capture']
            need(len(q)==12 and all(r['bonferroni_12_upper'] and r['bonferroni_12_lower'] for r in q),'捕获率差缺少调整区间')
            return {m:sum(1 for a in q if a['contrast'].startswith(m+' minus ') and float(a['bonferroni_12_lower'])>1e-13) for m in c.MODELS}
def apply(root,d,mode):
    verified=checks9(d)
    q=root/'INTERNAL';hist=q/'History';fig=q/'FIGURE2';src=q/'R118_Allocation_Evidence'
    s=root/'SUBMISSION';man=s/'MANUSCRIPT';obs=only((root/'OBSIDIAN').glob('AMI_STEP*'))
    book=s/'SUPPLEMENTARY_TABLES'/docs._TAB
    before=book.read_bytes()
    old_manifest=load(hist/'MANIFEST.json')['files']
    need(digest(before)==old_manifest[book.relative_to(root).as_posix()]['sha256'],'补表版本变更')
    orig_md=text(only(man.glob('*Manuscript*.md')))
    expected,st,cp=docs._generate(d/c.A,d/c.BFILE)
    prose,_=docs._wording(root,st,cp)
    r=docs.patch(root,d/c.A,d/c.BFILE)
    need(r['row_changes']==expected,'S9 写入范围不符')
    cells=excel(before,book,expected)
    new=q/'S9_REVIEWED';new.mkdir()
    for n in (c.A,c.BFILE,'S9_VERIFIED.json','PLAN.json'):shutil.copyfile(d/n,new/n)
    checks9(new)
    tally=combine(src,new)
    src.rename(hist/src.name)
    need(tally=={'EN8':5+int(r['lo8']>0),'EN27':2+int(r['lo27']>0)},'自然语言与调整区间不符')
    for item in (c.A,c.BFILE):
        need(sha(hist/src.name/('ALL_SIX_'+item))==sha(HERE/'refs'/('ALL_SIX_'+item)),'源本不一致')
    report=load(fig/'Figure2_QC.json')
    need(all(sha(fig/k)==h for k,h in report['files'].items()),'图件数据文件校验失败')
    a=c.read(fig/'Figure2_bands_196.csv')
    need(len(a)==196 and sum(int(t['updated']) for t in a)==89 and sum(t['source_row'].startswith('S')for t in a)==154 and report['remaining_disagreements']==0,'区间回读失败')
    need(len(c.read(fig/'SOFA14.csv'))==14 and len(c.read(fig/'Figure2_CI89_patch.csv'))==89,'SOFA 核实表或区间清单行数不符')
    for t in c.read(fig/'SOFA14.csv'):
        row=only(x for x in a if x['cohort']=='eICU' and x['model']=='SOFA' and x['day']==t['day'] and x['panel']==t['panel'])
        need(row['updated']=='0' and all(c.same(row[u],t[v])for u,v in [('estimate','review_estimate'),('lower','review_lower95'),('upper','review_upper95')]),'SOFA 与图源不符')
    need(all(float(t['error'])<(1e-9 if t['updated']=='1' else 1e-7) for t in a)and report['unchanged_central_estimates']==532,'图件回读误差')
    for ext in ['svg','png','pdf','tiff']:
        n='Figure2.'+ext
        need(sha((root/'PUBLICATION_TIFF_600DPI' if ext=='tiff' else s/'MAIN_FIGURES')/n)==report['files'][n],'Figure 2 副本不一致')
    need(sha(obs/'assets/Figure2.png')==report['files']['Figure2.png'],'Obsidian 图件不一致')
    for p in list(man.glob('*.docx'))+[book]:need(sha(p)==sha(obs/'sources'/p.name),'Obsidian 与投稿副本不一致 '+p.name)
    def verify_words(t,key):
        for old,val in prose[key]:
            need(val in t and (old==val or old not in t),'演示内容或文稿未同步 '+key+' '+val[:50])
    primary=text(only(man.glob('*Manuscript*.md')))
    need(primary.split('## References')[-1]==orig_md.split('## References')[-1] and '## References' in primary,'参考文献发生改变')
    for p in man.glob('*'):
        body=xmltxt(p) if p.suffix=='.docx' else text(p)
        if 'Manuscript' in p.name:
            verify_words(body,'main')
            need('0.762 (0.709–0.805)' in body,'复核 SOFA AUROC')
        if 'Supplementary' in p.name:
            verify_words(body,'supp');need(docs._F2S[1] in body and 'SOFA-derived score shown in Figure 2A and 2B' in body,'补充材料缺少版本口径')
        if 'Legends' in p.name:need(docs._F2L[1] in body and 'SOFA comparison uses the pre-transfer score shown in Figure 2A and 2B' in body,'图注核查失败')
    for p in (root/'MEETING').glob('*.docx'):
        verify_words(xmltxt(p),'oral')
        with zipfile.ZipFile(p)as z:need(sum(digest(z.read(k))==report['files']['Figure2.png'] for k in z.namelist()if k.startswith('word/media/'))==1,'讲稿图像版本不匹配')
    for p in ('12_核心科研结果速记.md','09_论文完整故事线.md','讲稿_Figure_5.md','讲稿_Table_S09.md'):verify_words(text(only(obs.rglob(p))),'obs')
    for part in ['content.json','content.xml']:verify_words(readpart(only((root/'MEETING').glob('*.xmind')),part).decode('utf8'),'mind')
    verify_words(text(only((root/'MEETING').glob('*.opml'))),'mind')
    edits=[]
    for path,rec in old_manifest.items():
        if not path.startswith(('SUBMISSION/','MEETING/','OBSIDIAN/','PUBLICATION_TIFF_600DPI/','WEB_CALCULATOR/')):continue
        f=root/path
        need(f.is_file(),'文件缺失 '+path)
        if sha(f)==rec['sha256']:continue
        ok=(path in r['files'] or path.startswith('SUBMISSION/MANUSCRIPT/') and 'Manuscript_R11' not in f.name or path.startswith('OBSIDIAN/') and '/sources/' in path and f.suffix=='.docx' or path.startswith('MEETING/') and f.suffix=='.docx' or f.name in ('Figure2.png','Figure2.svg','Figure2.pdf','Figure2.tiff'))
        need(ok,'非目标文件发生变更 '+path);edits.append(path)
    scripts=q/'CODE';scripts.mkdir()
    for item in ('docs.py','rank.py','correct.py','locate.py','finalize.py','launch.py'):shutil.copyfile(HERE/item,scripts/item)
    shutil.copytree(HERE/'refs',scripts/'refs')
    changed={k:v for k,v in r.items() if k not in ('files','texts','row_changes')}
    qc=dict(revision=JOB,verified=True,archive_created=datetime.datetime.now().astimezone().isoformat(),basis='R11.10',figure2=report,sofa=verified,capacity_source=mode,summary_percentage_points=changed,adjusted_capture_lower_bound_positive=tally,checked_S9_rows=[68]+list(range(91,99)),S9_cells_compared=35,S9_cells_changed=cells,other_25_worksheets_byte_identical=True,other_primary_and_supplementary_figures_unaltered=True,primary_tables_unaltered=True,other_five_comparators_unaltered=True,manuscript_references_unchanged=True,changed_active_files=edits)
    c.dump(q/'VERIFICATION.json',qc)
    vv=only(t for t in c.read(new/c.A) if t['model']==c.LABEL)
    lines=['AMI-STEP V26   |   R11.10   |   Figure 2 · Supplementary Table S9','',
           'Figure 2 · 89 组区间已统一。154 组同口径区间全部通过，其他 42 组保留原值。532 个点估计不变。',
           'eICU · 已核对复核版 SOFA 的 14 个点估计和 25 条评分修订。4,918 例，168 家医院，156 例死亡，合并分配 492 个复评名额。',
           'SOFA 预期捕获数 %.4f，捕获率 %.2f%%（95%% CI %.2f%%–%.2f%%）。'%(float(vv['captured']),cp,100*float(vv['capture_lower95']),100*float(vv['capture_upper95']))]
    for model in ['EN27','EN8']:
        e,l,h,al,ah=st[model]
        lines.append('%s 减去 SOFA 的捕获率差为 %+.4f 个百分点，95%% CI %.4f 至 %.4f，Bonferroni 调整后 %.4f 至 %.4f。'%(model,e,l,h,al,ah))
    lines+=['边界同分者等概率入选，因此预期捕获数可含小数。调整范围为原 12 项捕获率差。','',
    '已检查正文、图注、补充方法、附录、S9E 与 S9F、Obsidian、XMind 及两份讲稿。','其余 25 张补表、其他主图、全部补图、两张主表及 EN27、EN8 原有单模型结果保持不变。','',
    'S9 来源  '+mode,'S9 核对  9 行 / 35 个单元格，显示值改变 %d 格。'%len(cells),'旧版记录在 INTERNAL/History。正式资料见 SUBMISSION。']
    (root/'RECEIPT.txt').write_text('\n'.join(lines)+'\n',encoding='utf8')
    (root/'README_FIRST.md').write_text('# AMI-STEP · R11.10 专项更新\n\n'+'\n\n'.join(lines[2:])+'\n\n## 文件位置\n\n- 正文、图注、附录及补充方法在 `SUBMISSION/MANUSCRIPT`。\n- 主图在 `SUBMISSION/MAIN_FIGURES`，印刷版在 `PUBLICATION_TIFF_600DPI`。\n- 26 张补表在 `SUBMISSION/SUPPLEMENTARY_TABLES`。\n- 全部 196 组区间及改动清单在 `INTERNAL/FIGURE2`。\n- 汇总结果及核验记录在 `INTERNAL/S9_REVIEWED` 和 `INTERNAL/VERIFICATION.json`。代码在 `INTERNAL/CODE`，其中的 refs 仅供核对旧版。\n- 旧版检查报告仅为历史记录。未复制过时的阅读版 PDF，请以更新后的 Word 为准。\n',encoding='utf8')
    return lines
