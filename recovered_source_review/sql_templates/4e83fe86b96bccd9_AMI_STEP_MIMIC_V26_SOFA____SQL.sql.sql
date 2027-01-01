SET statement_timeout = '30min';
DROP TABLE IF EXISTS pg_temp.ami_step_frozen;
CREATE TEMP TABLE ami_step_frozen(study_row_id bigint PRIMARY KEY,subject_id bigint,hadm_id bigint,stay_id bigint,icu_outtime timestamp,death_h double precision,alive_h double precision) ON COMMIT PRESERVE ROWS;
INSERT INTO ami_step_frozen /*__AMI_STEP_LOCAL_ROWS_0001__*/;
CREATE INDEX ON ami_step_frozen (stay_id);
ANALYZE ami_step_frozen;
SET work_mem = '64MB';
SET enable_nestloop = off;
DROP TABLE IF EXISTS pg_temp.ami_step_sofa_best;
CREATE TEMP TABLE ami_step_sofa_best ON COMMIT PRESERVE ROWS AS
SELECT DISTINCT ON (f.study_row_id)
       f.study_row_id,
       s.endtime AS sofa_window_endtime,
       s.hr AS sofa_hr,
       s.sofa_24hours::double precision AS sofa_t0_rolling24h,
       NULLIF(to_jsonb(s)->>'respiration_24hours','')::double precision AS sofa_respiration,
       NULLIF(to_jsonb(s)->>'coagulation_24hours','')::double precision AS sofa_coagulation,
       NULLIF(to_jsonb(s)->>'liver_24hours','')::double precision AS sofa_liver,
       NULLIF(to_jsonb(s)->>'cardiovascular_24hours','')::double precision AS sofa_cardiovascular,
       NULLIF(to_jsonb(s)->>'cns_24hours','')::double precision AS sofa_cns,
       NULLIF(to_jsonb(s)->>'renal_24hours','')::double precision AS sofa_renal
FROM mimiciv_derived.sofa AS s
JOIN ami_step_frozen AS f ON f.stay_id = s.stay_id
WHERE s.endtime <= f.icu_outtime - INTERVAL '2 hours'
  AND s.endtime >= f.icu_outtime - INTERVAL '26 hours'
ORDER BY f.study_row_id, s.endtime DESC, s.hr DESC NULLS LAST;
RESET enable_nestloop;
CREATE UNIQUE INDEX ON ami_step_sofa_best (study_row_id);
ANALYZE ami_step_sofa_best;
DROP TABLE IF EXISTS pg_temp.ami_step_mimic_sofa_t0;
CREATE TEMP TABLE ami_step_mimic_sofa_t0 ON COMMIT PRESERVE ROWS AS
SELECT f.study_row_id, f.subject_id, f.hadm_id, f.stay_id,
       icu.intime AS icu_intime,
       f.icu_outtime,
       f.icu_outtime - INTERVAL '2 hours' AS t0_ts,
       icu.outtime AS icu_outtime_official,
       z.sofa_window_endtime,
       EXTRACT(EPOCH FROM(f.icu_outtime - INTERVAL '2 hours' - z.sofa_window_endtime))/60.0
         AS sofa_end_to_t0_minutes,
       z.sofa_t0_rolling24h,
       z.sofa_respiration, z.sofa_coagulation, z.sofa_liver,
       z.sofa_cardiovascular, z.sofa_cns, z.sofa_renal,
       CASE WHEN z.sofa_window_endtime IS NULL THEN 'NO_SOFA_WITHIN_24H_BEFORE_T0'
            WHEN z.sofa_window_endtime < f.icu_outtime - INTERVAL '4 hours'
               THEN 'STALE_SOFA_OVER_2H'
            ELSE 'T0_NEAR_ROLLING24H' END AS sofa_status
FROM ami_step_frozen f
LEFT JOIN ami_step_sofa_best z ON z.study_row_id=f.study_row_id
LEFT JOIN mimiciv_icu.icustays icu ON icu.stay_id=f.stay_id;
DO $$ BEGIN
 IF (SELECT count(*) FROM ami_step_mimic_sofa_t0)<>5696
 OR EXISTS (SELECT 1 FROM ami_step_mimic_sofa_t0 GROUP BY study_row_id HAVING count(*)<>1)
 THEN RAISE EXCEPTION 'MIMIC SOFA output mismatch'; END IF;
END $$;
SELECT * FROM ami_step_mimic_sofa_t0 ORDER BY study_row_id;
