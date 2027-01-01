from .shapley import need, SEED
def shapley(X,B,predict,reps=8,seed=SEED):
    import numpy as np
    rng=np.random.default_rng(seed);n,k=X.shape;out=np.zeros((2,n,k,7));base=predict(B).mean(0);target=predict(X)
    # Batch all paths for one row; each half has identical background weights.
    for i,x in enumerate(X):
        for half in range(2):
            paths=[];orders=[]
            for b in B:
                for _ in range(reps//2):
                    o=rng.permutation(k)
                    for order in (o,o[::-1]):
                        a=np.tile(b,(k+1,1));
                        for j,col in enumerate(order):a[j+1:,col]=x[col]
                        paths.append(a);orders.append(order)
            p=predict(np.concatenate(paths)).reshape(len(paths),k+1,7);delta=np.diff(p,axis=1)
            for j,o in enumerate(orders):out[half,i,o]+=delta[j]/len(paths)
        if (i+1)%32==0:print('SHAP rows',i+1,'/',n,flush=True)
    val=out.mean(0);err=float(np.max(np.abs(base+val.sum(1)-target)));need(err<1e-9,'Shapley additivity failed')
    return base,target,val,out,err

