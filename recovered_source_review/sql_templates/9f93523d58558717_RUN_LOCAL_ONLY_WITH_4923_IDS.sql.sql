SET statement_timeout = '40min';
SET work_mem = '64MB';
DROP TABLE IF EXISTS pg_temp.ami_step_frozen;
CREATE TEMP TABLE ami_step_frozen (study_row_id bigint PRIMARY KEY,hospital_stay_id bigint,index_unit_id bigint,index_out_hosp_min double precision,death_h double precision,alive_h double precision) ON COMMIT PRESERVE ROWS;
INSERT INTO ami_step_frozen /*__AMI_STEP_LOCAL_ROWS_0001__*/;
CREATE INDEX ON ami_step_frozen(index_unit_id);
ANALYZE ami_step_frozen;


\echo '===== FROZEN 4923 PATIENT LINK ====='
WITH a AS (
 SELECT f.study_row_id,f.index_unit_id,p.patientunitstayid AS pid,
        p.unitdischargeoffset,p.unitdischargeoffset-120 AS t0_min
 FROM pg_temp.ami_step_frozen f
 LEFT JOIN public.patient p ON p.patientunitstayid=f.index_unit_id
)
SELECT COUNT(*) AS frozen_rows,
       COUNT(DISTINCT study_row_id) AS study_ids,
       COUNT(DISTINCT index_unit_id) AS distinct_icu_ids,
       COUNT(*) FILTER (WHERE pid IS NOT NULL) AS matched_to_patient,
       COUNT(*) FILTER (WHERE unitdischargeoffset IS NOT NULL) AS time_available,
       COUNT(*) FILTER (WHERE t0_min>=0) AS nonnegative_t0,
       MIN(t0_min) AS min_t0_min,MAX(t0_min) AS max_t0_min
FROM a;

\echo '===== V26 MODEL JOIN ON FROZEN STUDY ID ====='
SELECT
 (SELECT COUNT(*) FROM public.ami_step_v26_eicu_30d_model) AS model_rows,
 (SELECT COUNT(DISTINCT study_row_id) FROM public.ami_step_v26_eicu_30d_model) AS model_unique_study_ids,
 COUNT(DISTINCT f.study_row_id) FILTER (WHERE m.study_row_id IS NOT NULL) AS frozen_ids_matched_model,
 COUNT(DISTINCT f.study_row_id) FILTER (WHERE ml.legacy_study_row_id IS NOT NULL) AS frozen_ids_matched_legacy
FROM pg_temp.ami_step_frozen f
LEFT JOIN public.ami_step_v26_eicu_30d_model m
 ON f.study_row_id::text=m.study_row_id::text
LEFT JOIN public.ami_step_v26_eicu_30d_model ml
 ON f.study_row_id::text=ml.legacy_study_row_id::text;

\echo '===== SEPARATE SOFA AND CALENDAR ID JOINS ====='
WITH f AS (SELECT DISTINCT index_unit_id FROM pg_temp.ami_step_frozen),
 d AS (SELECT DISTINCT patientunitstayid FROM public.eicu_all_icu_sofa_daily_v5),
 c AS (SELECT DISTINCT patientunitstayid FROM public.eicu_all_icu_sofa_calendar)
SELECT COUNT(*) AS frozen_distinct_unit_ids,
       COUNT(*) FILTER (WHERE d.patientunitstayid IS NOT NULL) AS matched_sofa_ids,
       COUNT(*) FILTER (WHERE c.patientunitstayid IS NOT NULL) AS matched_calendar_ids,
       COUNT(*) FILTER (WHERE d.patientunitstayid IS NOT NULL AND c.patientunitstayid IS NOT NULL) AS both
FROM f LEFT JOIN d ON d.patientunitstayid=f.index_unit_id
LEFT JOIN c ON c.patientunitstayid=f.index_unit_id;

\echo '===== SOFA DAY KEY VS CALENDAR KEY ====='
WITH a AS (
 SELECT f.study_row_id,f.index_unit_id,
        p.unitdischargeoffset-120 AS t0_min
 FROM pg_temp.ami_step_frozen f
 JOIN public.patient p ON p.patientunitstayid=f.index_unit_id
)
SELECT d.sofa_day,
       COUNT(*) AS day_slots,
       COUNT(*) FILTER (WHERE d.icu_day_active_flag=1) AS active_day_slots,
       COUNT(*) FILTER (WHERE c.patientunitstayid IS NOT NULL) AS calendar_key_matched,
       COUNT(*) FILTER (WHERE d.icu_day_active_flag=1 AND c.patientunitstayid IS NOT NULL) AS active_and_calendar,
       COUNT(*) FILTER (WHERE d.icu_day_active_flag=1 AND c.day_end_offset_min<=a.t0_min) AS completed_pre_t0_rows,
       COUNT(*) FILTER (WHERE d.icu_day_active_flag=1 AND c.day_start_offset_min<=a.t0_min AND c.day_end_offset_min>a.t0_min) AS crosses_t0_rows
FROM a JOIN public.eicu_all_icu_sofa_daily_v5 d ON d.patientunitstayid=a.index_unit_id
LEFT JOIN public.eicu_all_icu_sofa_calendar c
 ON c.patientunitstayid=d.patientunitstayid AND c.sofa_day=d.sofa_day
GROUP BY d.sofa_day ORDER BY d.sofa_day;

\echo '===== FROZEN COHORT PRE-T0 SOFA COVERAGE ====='
WITH a AS (
 SELECT f.study_row_id,f.index_unit_id,
        p.unitdischargeoffset-120 AS t0_min
 FROM pg_temp.ami_step_frozen f
 JOIN public.patient p ON p.patientunitstayid=f.index_unit_id
), joined AS (
 SELECT a.study_row_id,a.t0_min,d.sofa_day,d.icu_day_active_flag,
        c.day_start_offset_min,c.day_end_offset_min,
        d.sofa_total_zero_imputed_active AS operational,
        d.sofa_total_complete AS complete,
        d.sofa_component_count
 FROM a JOIN public.eicu_all_icu_sofa_daily_v5 d
 ON d.patientunitstayid=a.index_unit_id
 LEFT JOIN public.eicu_all_icu_sofa_calendar c
 ON c.patientunitstayid=d.patientunitstayid AND c.sofa_day=d.sofa_day
)
SELECT COUNT(DISTINCT study_row_id) AS cohort_with_sofa_day_row,
       COUNT(DISTINCT study_row_id) FILTER (WHERE icu_day_active_flag=1) AS cohort_with_active_day,
       COUNT(DISTINCT study_row_id) FILTER (WHERE day_end_offset_min<=t0_min AND icu_day_active_flag=1) AS cohort_with_completed_pre_t0_day,
       COUNT(DISTINCT study_row_id) FILTER (WHERE day_end_offset_min<=t0_min AND icu_day_active_flag=1 AND operational IS NOT NULL) AS cohort_pre_t0_operational,
       COUNT(DISTINCT study_row_id) FILTER (WHERE day_end_offset_min<=t0_min AND icu_day_active_flag=1 AND complete IS NOT NULL) AS cohort_pre_t0_complete,
       COUNT(DISTINCT study_row_id) FILTER (WHERE day_start_offset_min<=t0_min AND day_end_offset_min>t0_min AND icu_day_active_flag=1) AS cohort_has_day_crossing_t0
FROM joined;

\echo '===== LATEST COMPLETED DAY AGE BEFORE T0 ====='
WITH a AS (
 SELECT f.study_row_id,f.index_unit_id,p.unitdischargeoffset-120 AS t0_min
 FROM pg_temp.ami_step_frozen f
 JOIN public.patient p ON p.patientunitstayid=f.index_unit_id
), q AS (
 SELECT a.study_row_id,a.t0_min-c.day_end_offset_min AS score_age_minutes,
        d.sofa_component_count,d.sofa_total_complete AS complete,
        d.sofa_total_zero_imputed_active AS operational,
        ROW_NUMBER() OVER (PARTITION BY a.study_row_id ORDER BY c.day_end_offset_min DESC,d.sofa_day DESC) AS rn
 FROM a JOIN public.eicu_all_icu_sofa_daily_v5 d ON d.patientunitstayid=a.index_unit_id
 JOIN public.eicu_all_icu_sofa_calendar c
 ON c.patientunitstayid=d.patientunitstayid AND c.sofa_day=d.sofa_day
 WHERE d.icu_day_active_flag=1 AND c.day_end_offset_min<=a.t0_min
)
SELECT COUNT(*) AS stays_with_completed_day,
       COUNT(operational) AS score_available,
       COUNT(complete) AS all_six_observed_score,
       COUNT(*) FILTER (WHERE score_age_minutes BETWEEN 0 AND 360) AS scored_within_6h,
       COUNT(*) FILTER (WHERE score_age_minutes BETWEEN 0 AND 720) AS scored_within_12h,
       COUNT(*) FILTER (WHERE score_age_minutes BETWEEN 0 AND 1440) AS scored_within_24h,
       MIN(score_age_minutes) AS min_score_age_minutes,
       MAX(score_age_minutes) AS max_score_age_minutes
FROM q WHERE rn=1;

