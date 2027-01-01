SET statement_timeout = 0;
DROP TABLE IF EXISTS pg_temp.ami_step_frozen;
CREATE TEMP TABLE ami_step_frozen(study_row_id bigint PRIMARY KEY,subject_id bigint,hadm_id bigint,stay_id bigint,icu_outtime timestamp,death_h double precision,alive_h double precision) ON COMMIT PRESERVE ROWS;
INSERT INTO ami_step_frozen /*__AMI_STEP_LOCAL_ROWS_0001__*/;
CREATE INDEX ON ami_step_frozen(stay_id);
DROP TABLE IF EXISTS pg_temp.ami_step_mimic_sofa_t0;
CREATE TEMP TABLE ami_step_mimic_sofa_t0 ON COMMIT PRESERVE ROWS AS
WITH anchor AS (
 SELECT f.study_row_id,f.subject_id,f.hadm_id,f.stay_id,
        f.icu_outtime,f.icu_outtime-INTERVAL '2 hours' AS t0_ts,
        icu.intime AS icu_intime,icu.outtime AS icu_outtime_official
 FROM ami_step_frozen f
 LEFT JOIN mimiciv_icu.icustays icu ON icu.stay_id=f.stay_id
)
SELECT a.study_row_id,a.subject_id,a.hadm_id,a.stay_id,a.icu_intime,a.icu_outtime,
       a.t0_ts,a.icu_outtime_official,
       z.endtime AS sofa_window_endtime,
       EXTRACT(EPOCH FROM(a.t0_ts-z.endtime))/60.0 AS sofa_end_to_t0_minutes,
       z.sofa_24hours::double precision AS sofa_t0_rolling24h,
       NULLIF(to_jsonb(z)->>'respiration_24hours','')::double precision AS sofa_respiration,
       NULLIF(to_jsonb(z)->>'coagulation_24hours','')::double precision AS sofa_coagulation,
       NULLIF(to_jsonb(z)->>'liver_24hours','')::double precision AS sofa_liver,
       NULLIF(to_jsonb(z)->>'cardiovascular_24hours','')::double precision AS sofa_cardiovascular,
       NULLIF(to_jsonb(z)->>'cns_24hours','')::double precision AS sofa_cns,
       NULLIF(to_jsonb(z)->>'renal_24hours','')::double precision AS sofa_renal,
       CASE WHEN z.endtime IS NULL THEN 'NO_SOFA_BEFORE_T0'
            WHEN z.endtime<a.t0_ts-INTERVAL '2 hours' THEN 'STALE_SOFA_OVER_2H'
            ELSE 'T0_NEAR_ROLLING24H' END AS sofa_status
FROM anchor a
LEFT JOIN LATERAL (
 SELECT s.*
 FROM mimiciv_derived.sofa s
 WHERE s.stay_id=a.stay_id AND s.endtime<=a.t0_ts
 ORDER BY s.endtime DESC, s.hr DESC NULLS LAST
 LIMIT 1
) z ON true;
DO $$ BEGIN
 IF (SELECT count(*) FROM ami_step_mimic_sofa_t0)<>5696
 OR EXISTS (SELECT 1 FROM ami_step_mimic_sofa_t0 GROUP BY study_row_id HAVING count(*)<>1)
 THEN RAISE EXCEPTION 'MIMIC SOFA output mismatch'; END IF;
END $$;
SELECT * FROM ami_step_mimic_sofa_t0 ORDER BY study_row_id;
