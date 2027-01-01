BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout='15min';
SET LOCAL lock_timeout='15s';
SET LOCAL enable_nestloop=off;
WITH f(rid,pid,hid,uid,outtime,death_h,alive_h) AS (/*__AMI_STEP_LOCAL_ROWS_0001__*/), a AS MATERIALIZED (SELECT f.*,i.intime AS start_t,f.outtime-interval '2 hours' AS t0 FROM f JOIN mimiciv_icu.icustays i ON i.stay_id=f.uid AND i.hadm_id=f.hid AND i.subject_id=f.pid AND i.outtime=f.outtime) SELECT rid,extract(epoch from(t0-start_t))/3600 AS duration FROM a ORDER BY rid;
COMMIT;
