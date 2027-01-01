def calibrate(y,p):
    pp=np.clip(np.asarray(p,float),1e-7,1-1e-7)
    lg=np.log(pp/(1-pp)).reshape(-1,1)
    if len(np.unique(y))<2: return {'calibration_intercept':None,'calibration_slope':None}
    m=LogisticRegression(solver='lbfgs',C=1e6,max_iter=3000)
    m.fit(lg,y)
    return {'calibration_intercept':float(m.intercept_[0]),'calibration_slope':float(m.coef_[0,0])}
