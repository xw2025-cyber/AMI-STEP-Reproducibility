def bind_models(pin):
    h=mod(pin(f'05_ANALYSIS_CODE/{EXT}/ami27_external.py'),'v26_external_readonly');hp=lambda k:pin(*h.PINS[k]);m=npz(hp('dev'));o=npz(hp('oof'));o8=npz(pin(f'06_ANALYSIS_RESULTS/{TRANS}/MATCHED8_OOF_LOCAL_ONLY.npz'));r=ids(m['rid']);g=np.asarray(m['group']).astype(str);y=h.assemble_y(m['time'],m['status']);need(len(r)==5696 and len(set(g))==5365 and np.array_equal(m['rid'],o['rid']) and np.array_equal(m['rid'],o8['rid']) and np.array_equal(m['fold'],o['fold']) and np.array_equal(m['fold'],o8['fold']),'MIMIC frozen row/fold mismatch');need(y[:,0].sum()==40 and y[:,6].sum()==175,'MIMIC event mismatch')
    e=npz(hp('external'));r2=h.ids(e['rid']).to_numpy(str);g2=np.asarray(e['hospital']).astype(str);y2=h.assemble_y(e['time'],e['status']);need(len(r2)==4918 and len(set(g2))==168 and y2[:,0].sum()==80 and y2[:,6].sum()==156,'external endpoint mismatch');tt=np.asarray(e['time']);ss=np.asarray(e['status']);need(np.isfinite(tt).all() and (tt>0).all() and np.isin(ss,[0,1,3]).all() and (tt[ss==0]>=168-1e-7).all(),'unresolved external censoring')
    tt=np.asarray(m['time']);ss=np.asarray(m['status']);need(np.isfinite(tt).all() and (tt>0).all() and np.isin(ss,[0,1,3]).all() and (tt[ss==0]>=168-1e-7).all(),'unresolved internal censoring')
    pp=npz(pin(f'06_ANALYSIS_RESULTS/{EXT}/DIRECT_PREDICTIONS_LOCAL_ONLY.npz'));p8=npz(pin(f'06_ANALYSIS_RESULTS/{UN}/DIRECT_EN8_PREDICTIONS_LOCAL_ONLY.npz'));need(set(ids(p8['rid']))==set(ids(r2)),'EN8 external identity mismatch')
    D={'MIMIC':(r,g,y,{'EN27':validprob(o['pred'],5696),'EN8':validprob(o8['pred'],5696)}),'eICU':(ids(r2),g2,y2,{'EN27':validprob(pp['pred'][h.align_array(pp,r2)],4918),'EN8':validprob(p8['pred'][align(p8['rid'],r2)],4918)})}
    # Replay all four core metrics against the current inherited point CIs (not only D7).
    for c,(r,g,y,p) in D.items():
        ref=csv(pin(f'07_QC/{UN}/'+('INTERNAL_PAIRED_INHERITED.csv' if c=='MIMIC' else 'EXTERNAL_PAIRED_CI.csv')));ref['day']=pd.to_numeric(ref.day,errors='coerce')
        for k,v in p.items():
            for j in range(7):
                ref0=ref[(ref.model_or_comparison==k)&(ref.day==j+1)&ref.metric.isin(MET[:4])].set_index('metric');need(set(ref0.index)==set(MET[:4]) and np.max(np.abs(points(y[:,j],v[:,j])-ref0.loc[MET[:4],'estimate'].to_numpy(float)))<1e-10,'frozen model point replay mismatch '+c+k+str(j+1))
    pin(f'06_ANALYSIS_RESULTS/{UN}/EN8_FINAL_LOCAL_ONLY.npz');hp('params');return D
