BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout='15min';
SET LOCAL lock_timeout='15s';
SET LOCAL enable_nestloop=off;
WITH f(rid,pid,hid,uid,outtime,death_h,alive_h) AS (/*__AMI_STEP_LOCAL_ROWS_0001__*/), a AS MATERIALIZED (SELECT f.*,i.intime AS start_t,f.outtime-interval '2 hours' AS t0 FROM f JOIN mimiciv_icu.icustays i ON i.stay_id=f.uid AND i.hadm_id=f.hid AND i.subject_id=f.pid AND i.outtime=f.outtime), raw AS (SELECT a.rid,l.specimen_id,extract(epoch from(a.t0-l.charttime))/3600 AS hours_before_t0,l.itemid,d.label,d.fluid,l.value,l.valuenum,l.valueuom FROM a JOIN mimiciv_hosp.labevents l ON l.hadm_id=a.hid AND l.subject_id=a.pid JOIN mimiciv_hosp.d_labitems d ON d.itemid=l.itemid WHERE l.charttime BETWEEN a.start_t AND a.t0 AND l.storetime<=a.t0 AND l.itemid IN (50800,52033,50816,50818,50821)) SELECT * FROM raw;
COMMIT;
