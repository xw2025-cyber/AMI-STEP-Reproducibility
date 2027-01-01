def calibration(y,p,w):
    """Same estimands as V26 unified EN8 diagnostic calibration. Never updates predictions."""
    x=logit(np.clip(p,1e-10,1-1e-10)); e=w@y;n=w.sum()
    if not 0<e<n:return np.full(3,np.nan)
    try:a=brentq(lambda a:w@(expit(x+a)-y),-60,60)
    except ValueError:return np.full(3,np.nan)
    A=np.column_stack((np.ones(len(x)),x));b=np.array([a,1.]);
    def loss(v):t=A@v;return w@(np.logaddexp(0,t)-y*t)
    for _ in range(60):
        q=expit(A@b);g=A.T@(w*(q-y))
        if np.max(np.abs(g))<1e-6:return np.array([a,*b])
        try:step=np.linalg.solve(A.T@((w*q*(1-q))[:,None]*A),g)
        except np.linalg.LinAlgError:break
        old=loss(b);k=1.
        while k>1e-8 and loss(b-k*step)>old+1e-12:k*=.5
        if k<=1e-8:break
        b-=k*step
        if np.max(np.abs(b))>100:break
    return np.array([a,np.nan,np.nan])
