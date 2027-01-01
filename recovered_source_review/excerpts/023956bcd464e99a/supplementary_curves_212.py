def supplementary_curves(res,figdir):
    import matplotlib;matplotlib.use('Agg');import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib import font_manager
    fonts={f.name for f in font_manager.fontManager.ttflist};plt.rcParams.update({'font.family':next(x for x in ('Arial','Helvetica','DejaVu Sans') if x in fonts),'font.size':7,'axes.spines.top':False,'axes.spines.right':False,'axes.linewidth':.65,'pdf.fonttype':42,'svg.fonttype':'none','legend.frameon':False})
    for src in sorted(res.glob('*_ROC_PR_LOCAL_ONLY.csv.gz')):
        tab=pd.read_csv(src);scope=str(tab.scope.iloc[0]);cohort=str(tab.cohort.iloc[0]);models=[k for k in STYLE if k in tab.model.unique()]
        for kind in ('ROC','PR'):
            f,axs=plt.subplots(2,4,figsize=(180/25.4,105/25.4));f.subplots_adjust(left=.085,right=.985,top=.88,bottom=.12,wspace=.48,hspace=.54)
            for j,ax in enumerate(axs.flat[:7]):
                q=tab[(tab.curve==kind)&(tab.day==j+1)]
                for k in models:
                    z=q[q.model==k];co,ls,_=STYLE[k];ax.plot(z.x,z.y,color=co,ls=ls,lw=.95)
                if kind=='ROC':ax.plot([0,1],[0,1],color='#B2B5B8',lw=.6,ls=':')
                ax.set(xlim=(0,1),ylim=(0,1.02),xticks=[0,.5,1],yticks=[0,.5,1]);ax.set_title('Day '+str(j+1),fontsize=7,pad=3)
                if j%4==0:ax.set_ylabel('Sensitivity' if kind=='ROC' else 'Precision')
                if j>=4:ax.set_xlabel('False-positive rate' if kind=='ROC' else 'Recall')
            ax=axs.flat[7];ax.axis('off');ax.legend(handles=[Line2D([0],[0],color=STYLE[k][0],ls=STYLE[k][1],label=LABEL[k],lw=1.1) for k in models],loc='center left',fontsize=6.5)
            f.text(.09,.965,('MIMIC-IV (OOF)' if cohort=='MIMIC' else 'eICU')+' · '+('SOFA common cases' if scope=='SOFA_common' else 'Full evaluation cohort'),ha='left',va='top',fontsize=8)
            for ext in ('png','svg','pdf'):f.savefig(figdir/f'Supplement_{cohort}_{scope}_{kind}_LOCAL_ONLY.{ext}',dpi=600)
            plt.close(f)
