WITH f(rid,uid,hid) AS (/*__AMI_STEP_LOCAL_ROWS_0001__*/),
idx AS (SELECT f.*, i.subject_id,i.intime,i.outtime-interval '120 minutes' AS t0
FROM f JOIN mimiciv_icu.icustays i ON i.stay_id=f.uid AND i.hadm_id=f.hid)
SELECT x.rid, EXTRACT(EPOCH FROM(c.charttime-x.t0))/60.0 AS chart_rel_min,
EXTRACT(EPOCH FROM(c.storetime-x.t0))/60.0 AS store_rel_min,
c.value AS status_value
FROM idx x LEFT JOIN mimiciv_icu.chartevents c
ON c.stay_id=x.uid AND c.hadm_id=x.hid AND c.subject_id=x.subject_id
AND c.itemid=223758 AND c.charttime>=x.intime AND c.charttime<=x.t0
ORDER BY x.rid,c.charttime,c.storetime;