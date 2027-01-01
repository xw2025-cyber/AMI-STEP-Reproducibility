def plot_roc(out,h,y,po,pn):
    fig,ax=plt.subplots(figsize=(6.2,5.2))
    for pred,label,style in [(po,'修复前','--'),(pn,'修复后','-')]:
        fpr,tpr,_=roc_curve(y,pred)
        ax.plot(fpr,tpr,linestyle=style,lw=2,label=f'{label}  AUROC {roc_auc_score(y,pred):.3f}')
    ax.plot([0,1],[0,1],color='#888888',ls=':',lw=1)
    ax.set(xlabel='1 - Specificity',ylabel='Sensitivity',xlim=(0,1),ylim=(0,1))
    ax.legend(frameon=False,loc='lower right');ax.spines[['top','right']].set_visible(False)
    fig.tight_layout()
    for ext in ['png','svg']:fig.savefig(out/f'ROC_{h}.{ext}',dpi=250)
    plt.close(fig)
