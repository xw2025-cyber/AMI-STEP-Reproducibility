BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = 0;
WITH f(rid,pid,hid,uid,t0,death_h,alive_h) AS (/*__AMI_STEP_LOCAL_ROWS_0001__*/
)
SELECT f.rid, (i.stay_id IS NOT NULL AND i.hadm_id=f.hid AND i.subject_id=f.pid) AS matched,
EXTRACT(EPOCH FROM (i.outtime-f.t0))/3600.0 AS anchor_diff_h,
EXTRACT(EPOCH FROM (i.intime-f.t0))/3600.0 AS index_start_h,
EXTRACT(EPOCH FROM (a.deathtime-f.t0))/3600.0 AS raw_death_h,
EXTRACT(EPOCH FROM (a.dischtime-f.t0))/3600.0 AS raw_exit_h,
a.hospital_expire_flag AS expire_flag,
(SELECT COUNT(*) FROM mimiciv_icu.icustays x WHERE x.subject_id=f.pid AND x.intime<i.intime) AS prior_patient_icu,
COALESCE((SELECT json_agg(json_build_object('id',x.stay_id,'s',EXTRACT(EPOCH FROM(x.intime-f.t0))/3600.0,'e',EXTRACT(EPOCH FROM(x.outtime-f.t0))/3600.0) ORDER BY x.intime,x.stay_id) FROM mimiciv_icu.icustays x WHERE x.hadm_id=f.hid),'[]'::json) AS units,
COALESCE((SELECT json_agg(json_build_object('id',t.transfer_id,'s',EXTRACT(EPOCH FROM(t.intime-f.t0))/3600.0,'e',EXTRACT(EPOCH FROM(t.outtime-f.t0))/3600.0,'type',t.careunit,'event',t.eventtype) ORDER BY t.intime,t.transfer_id) FROM mimiciv_hosp.transfers t WHERE t.hadm_id=f.hid),'[]'::json) AS transfers
FROM f LEFT JOIN mimiciv_icu.icustays i ON i.stay_id=f.uid LEFT JOIN mimiciv_hosp.admissions a ON a.hadm_id=f.hid AND a.subject_id=f.pid ORDER BY f.rid;
COMMIT;
