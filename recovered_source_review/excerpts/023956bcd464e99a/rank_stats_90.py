def rank_stats(y,s,w):
    """Weighted exact AUROC and AP with tie blocks, equivalent to sklearn, cluster weights."""
    order=np.argsort(-s,kind='mergesort');v=s[order];yy=y[order];starts=np.r_[0,np.flatnonzero(v[1:]!=v[:-1])+1];ww=w[order]
    pos=np.add.reduceat(ww*yy,starts);neg=np.add.reduceat(ww*(1-yy),starts);P=pos.sum();N=neg.sum()
    if P<=0 or N<=0:return [np.nan,np.nan]
    cp=np.cumsum(pos);cn=np.cumsum(neg);den=cp+cn
    auc=np.sum(pos*(N-cn+.5*neg))/(P*N)
    ap=np.sum(pos*np.divide(cp,den,out=np.zeros_like(cp,dtype=float),where=den>0))/P
    return [auc,ap]
