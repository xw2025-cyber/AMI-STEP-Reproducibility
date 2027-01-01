BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout='15min';
SET LOCAL lock_timeout='15s';
SET LOCAL enable_nestloop=off;
WITH f(rid,pid,hid,uid,outtime,death_h,alive_h) AS (/*__AMI_STEP_LOCAL_ROWS_0001__*/), a AS MATERIALIZED (SELECT f.*,i.intime AS start_t,f.outtime-interval '2 hours' AS t0 FROM f JOIN mimiciv_icu.icustays i ON i.stay_id=f.uid AND i.hadm_id=f.hid AND i.subject_id=f.pid AND i.outtime=f.outtime) SELECT a.rid,extract(epoch from(a.t0-c.charttime))/3600 AS hours_before_t0,c.valuenum AS val,c.valueuom AS unit FROM a JOIN mimiciv_icu.chartevents c ON c.stay_id=a.uid AND c.hadm_id=a.hid AND c.subject_id=a.pid WHERE c.itemid=223835 AND c.charttime BETWEEN a.start_t AND a.t0 AND c.storetime<=a.t0 AND c.valuenum IS NOT NULL;
COMMIT;
