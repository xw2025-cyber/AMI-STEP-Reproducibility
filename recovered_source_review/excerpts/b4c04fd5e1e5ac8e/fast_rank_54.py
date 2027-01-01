def fast_rank(y,s,W):
    order=np.argsort(-s,kind='mergesort');v=s[order];yy=y[order];st=np.r_[0,np.flatnonzero(v[1:]!=v[:-1])+1];out=[]
    for i in range(0,len(W),40):
        ww=W[i:i+40,order].astype(float);p=np.add.reduceat(ww*yy,st,axis=1);n=np.add.reduceat(ww*(1-yy),st,axis=1);cp=np.cumsum(p,axis=1);cn=np.cumsum(n,axis=1);P=cp[:,-1];N=cn[:,-1];den=cp+cn
        a=np.divide((p*(N[:,None]-cn+.5*n)).sum(1),P*N,out=np.full(len(P),np.nan),where=(P*N)>0)
        ap=np.divide((p*np.divide(cp,den,out=np.zeros_like(cp),where=den>0)).sum(1),P,out=np.full(len(P),np.nan),where=P>0);ap[N<=0]=np.nan
        out.append(np.column_stack((a,ap)))
    return np.vstack(out)
