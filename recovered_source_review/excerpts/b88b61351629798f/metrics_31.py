def metrics(y,p):
    y=np.asarray(y,int);p=np.asarray(p,float)
    n=len(y);e=int(y.sum()); capacity=int(round(n/6))
    r={'n':n,'events':e,'event_rate':e/n,'AUROC':float(roc_auc_score(y,p)) if 0<e<n else None,
       'AUPRC':float(average_precision_score(y,p)) if 0<e<n else None,
       'Brier':float(brier_score_loss(y,p)),
       'OE':float(e/p.sum()) if p.sum()>0 else None,
       'review_n':capacity}
    sel=np.argsort(-p,kind='stable')[:capacity]
    r['captured_events']=int(y[sel].sum())
    r['capture_rate']=r['captured_events']/e if e else None
    return r
