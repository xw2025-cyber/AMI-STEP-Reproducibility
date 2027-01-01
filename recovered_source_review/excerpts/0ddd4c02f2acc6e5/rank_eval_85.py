def rank_eval(cohort,scope,y,g,preds,out):
    """New paired rank comparison only; all scores share identical case set and cluster draws."""
    n=len(y);groups,inv=np.unique(np.asarray(g,str),return_inverse=True);G=len(groups);need(G>1,'clusters');rng=np.random.default_rng(SEED);wg=rng.multinomial(G,np.full(G,1/G),B).astype(np.int16);w=wg[:,inv];wh=hashlib.sha256(wg.tobytes()).hexdigest();rows=[];pairs=[];curves=[]
    for j in range(7):
        z=y[:,j];ev=int(z.sum());
        if not 0<ev<n:continue
        point={};boot={}
        for k,a in preds.items():
            s=np.asarray(a[:,j] if a.ndim==2 else a,float);need(np.isfinite(s).all() and len(s)==n,'invalid score');point[k]=np.array([roc_auc_score(z,s),average_precision_score(z,s)]);boot[k]=fast_rank(z,s,w)
            for i,m in enumerate(('AUROC','AUPRC')):
                lo,hi,nv=interval(boot[k][:,i]);rows.append(dict(cohort=cohort,scope=scope,day=j+1,n=n,events=ev,clusters=G,model=k,metric=m,estimate=point[k][i],lower=lo,upper=hi,valid_draws=nv,bootstrap_sha256=wh))
            f,t,_=roc_curve(z,s,drop_intermediate=False);p,r,_=precision_recall_curve(z,s)
            curves.extend(dict(day=j+1,model=k,curve='ROC',x=x,y=v) for x,v in zip(f,t));curves.extend(dict(day=j+1,model=k,curve='PR',x=x,y=v) for x,v in zip(r,p))
        for k in ('EN27','EN8'):
            for c in preds:
                if c in ('EN27','EN8'):continue
                for i,m in enumerate(('AUROC','AUPRC')):
                    lo,hi,nv=interval(boot[k][:,i]-boot[c][:,i]);pairs.append(dict(cohort=cohort,scope=scope,day=j+1,n=n,events=ev,clusters=G,comparison=k+' minus '+c,metric=m,estimate=point[k][i]-point[c][i],lower=lo,upper=hi,valid_draws=nv,bootstrap_sha256=wh))
    pd.DataFrame(curves).to_csv(out/(scope+'_ROC_PR_LOCAL_ONLY.csv.gz'),index=False,compression='gzip');return pd.DataFrame(rows),pd.DataFrame(pairs)
