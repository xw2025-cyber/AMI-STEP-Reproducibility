SET statement_timeout = '40min';
SET work_mem = '64MB';
DROP TABLE IF EXISTS pg_temp.ami_step_frozen;
CREATE TEMP TABLE ami_step_frozen (study_row_id bigint PRIMARY KEY,hospital_stay_id bigint,index_unit_id bigint,index_out_hosp_min double precision,death_h double precision,alive_h double precision) ON COMMIT PRESERVE ROWS;
INSERT INTO ami_step_frozen /*__AMI_STEP_LOCAL_ROWS_0001__*/;
CREATE INDEX ON ami_step_frozen(index_unit_id);
ANALYZE ami_step_frozen;


\echo '===== A. CALENDAR TABLE POPULATION AND KEY INTEGRITY ====='
WITH c AS (
 SELECT DISTINCT patientunitstayid FROM public.eicu_all_icu_sofa_calendar
), d AS (
 SELECT DISTINCT patientunitstayid FROM public.eicu_all_icu_sofa_daily_v5
), p AS (
 SELECT DISTINCT patientunitstayid FROM public.patient
), f AS (
 SELECT DISTINCT index_unit_id FROM pg_temp.ami_step_frozen
)
SELECT
 (SELECT COUNT(*) FROM public.eicu_all_icu_sofa_calendar) AS calendar_rows,
 (SELECT COUNT(*) FROM c) AS calendar_distinct_stays,
 (SELECT COUNT(*) FROM d) AS daily_distinct_stays,
 (SELECT COUNT(*) FROM c JOIN d USING(patientunitstayid)) AS calendar_daily_id_overlap,
 (SELECT COUNT(*) FROM c JOIN p USING(patientunitstayid)) AS calendar_patient_id_overlap,
 (SELECT COUNT(*) FROM f JOIN c ON f.index_unit_id=c.patientunitstayid) AS frozen_calendar_id_overlap,
 (SELECT COUNT(*) FROM f JOIN d ON f.index_unit_id=d.patientunitstayid) AS frozen_daily_id_overlap;

\echo '===== B. CALENDAR OFFSET CONVENTIONS (NOT ASSUMED VALID YET) ====='
SELECT
 sofa_day,
 COUNT(*) AS rows_n,
 MIN(day_start_offset_min) AS min_start_min,
 MAX(day_start_offset_min) AS max_start_min,
 MIN(day_end_offset_min) AS min_end_min,
 MAX(day_end_offset_min) AS max_end_min,
 COUNT(*) FILTER (
   WHERE day_start_offset_min=(sofa_day-1)*1440
 ) AS start_matches_icu_day,
 COUNT(*) FILTER (
   WHERE day_end_offset_min=sofa_day*1440
 ) AS end_matches_icu_day,
 COUNT(*) FILTER (
   WHERE day_end_offset_min<day_start_offset_min
 ) AS invalid_windows
FROM public.eicu_all_icu_sofa_calendar
GROUP BY sofa_day ORDER BY sofa_day;

\echo '===== C. FROZEN T0 VALIDATION AGAINST EXISTING ANCHORS ====='
WITH frozen AS (
 SELECT f.study_row_id,f.index_unit_id,p.unitdischargeoffset,
        p.unitdischargeoffset-120 AS proposed_t0,
        m.icu_hours_at_t0,
        v.t0_offset_minutes AS legacy_t0
 FROM pg_temp.ami_step_frozen f
 JOIN public.patient p ON p.patientunitstayid=f.index_unit_id
 LEFT JOIN public.ami_step_v26_eicu_30d_model m
    ON m.study_row_id::text=f.study_row_id::text
 LEFT JOIN (SELECT patientunitstayid,
           MIN(t0_offset_minutes) AS t0_offset_minutes
            FROM public.ami_step_v2_eicu_cohort
            GROUP BY patientunitstayid
            HAVING COUNT(DISTINCT t0_offset_minutes)=1) v
    ON v.patientunitstayid=f.index_unit_id
)
SELECT
 COUNT(*) AS frozen_rows,
 COUNT(icu_hours_at_t0) AS model_icu_hours_available,
 COUNT(*) FILTER (WHERE icu_hours_at_t0 IS NOT NULL AND
      ABS(icu_hours_at_t0*60-proposed_t0) <= 5) AS model_within_5min,
 ROUND(MAX(ABS(icu_hours_at_t0*60-proposed_t0))::numeric,3) AS max_model_t0_diff_min,
 COUNT(legacy_t0) AS legacy_t0_available,
 COUNT(*) FILTER (WHERE legacy_t0=proposed_t0) AS legacy_exact_t0_agreement,
 MIN(proposed_t0) AS min_proposed_t0_min,
 MAX(proposed_t0) AS max_proposed_t0_min
FROM frozen;

\echo '===== D. DAILY SOFA ROW METADATA QUALITY IN FROZEN COHORT ====='
SELECT
 d.sofa_day,
 COUNT(*) AS records,
 COUNT(*) FILTER(WHERE d.icu_day_active_flag=1) AS active_records,
 COUNT(*) FILTER(WHERE d.unitdischargeoffset IS NULL) AS null_daily_discharge_offset,
 COUNT(*) FILTER(WHERE d.icu_day_active_flag=1 AND d.sofa_total_zero_imputed_active IS NOT NULL) AS active_operational,
 COUNT(*) FILTER(WHERE d.icu_day_active_flag=1 AND d.sofa_total_complete IS NOT NULL) AS active_complete,
 COUNT(*) FILTER(WHERE d.icu_day_active_flag=1 AND d.sofa_component_count>=4) AS active_four_plus_components,
 COUNT(*) FILTER(WHERE d.icu_day_active_flag=1 AND d.sofa_component_count=6) AS active_six_components
FROM pg_temp.ami_step_frozen f
JOIN public.eicu_all_icu_sofa_daily_v5 d ON d.patientunitstayid=f.index_unit_id
GROUP BY d.sofa_day ORDER BY d.sofa_day;

\echo '===== E. CALENDAR-INDEPENDENT, CONSERVATIVE COMPLETED-DAY CANDIDATES ====='
WITH candidates AS (
 SELECT f.study_row_id,p.unitdischargeoffset-120 AS proposed_t0,
        d.sofa_day,d.sofa_component_count,
        d.sofa_total_zero_imputed_active AS operational,
        d.sofa_total_complete AS complete,
        d.sofa_day*1440 AS assumed_day_end,
        (p.unitdischargeoffset-120) - d.sofa_day*1440 AS age_min
 FROM pg_temp.ami_step_frozen f
 JOIN public.patient p ON p.patientunitstayid=f.index_unit_id
 JOIN public.eicu_all_icu_sofa_daily_v5 d ON d.patientunitstayid=f.index_unit_id
 WHERE d.icu_day_active_flag=1
   AND d.sofa_day*1440 <= p.unitdischargeoffset-120
), ranked AS (
 SELECT *, ROW_NUMBER() OVER(
      PARTITION BY study_row_id ORDER BY sofa_day DESC
 ) AS rank_latest
 FROM candidates
)
SELECT
 (SELECT COUNT(*) FROM pg_temp.ami_step_frozen) AS frozen_denominator,
 COUNT(*) AS stays_with_completed_icu_day,
 COUNT(operational) AS latest_completed_day_operational,
 COUNT(complete) AS latest_completed_day_complete,
 COUNT(*) FILTER(WHERE sofa_component_count>=4) AS latest_completed_four_plus_components,
 COUNT(*) FILTER(WHERE age_min BETWEEN 0 AND 360) AS within_6h,
 COUNT(*) FILTER(WHERE age_min BETWEEN 0 AND 720) AS within_12h,
 COUNT(*) FILTER(WHERE age_min BETWEEN 0 AND 1440) AS within_24h,
 COUNT(*) FILTER(WHERE age_min>1440) AS older_than_24h,
 MIN(age_min) AS min_age_min,
 MAX(age_min) AS max_age_min
FROM ranked WHERE rank_latest=1;

\echo '===== F. COVERAGE OF COMPLETED DAY CANDIDATES BY ICU LENGTH ====='
WITH f AS (
 SELECT f.study_row_id,f.index_unit_id,
        p.unitdischargeoffset-120 AS proposed_t0
 FROM pg_temp.ami_step_frozen f
 JOIN public.patient p ON p.patientunitstayid=f.index_unit_id
), q AS (
 SELECT f.study_row_id,f.proposed_t0,
        MAX(CASE WHEN d.icu_day_active_flag=1
                   AND d.sofa_day*1440<=f.proposed_t0
                 THEN d.sofa_day ELSE NULL END) AS last_complete_sofa_day
 FROM f LEFT JOIN public.eicu_all_icu_sofa_daily_v5 d
     ON d.patientunitstayid=f.index_unit_id
 GROUP BY f.study_row_id,f.proposed_t0
)
SELECT
 CASE WHEN proposed_t0<1440 THEN '<24h_pre_T0'
      WHEN proposed_t0<2880 THEN '24-48h_pre_T0'
      WHEN proposed_t0<4320 THEN '48-72h_pre_T0'
      ELSE '>=72h_pre_T0' END AS proposed_t0_group,
 COUNT(*) AS frozen_stays,
 COUNT(last_complete_sofa_day) AS with_completed_day,
 MIN(last_complete_sofa_day) AS min_last_day,
 MAX(last_complete_sofa_day) AS max_last_day
FROM q
GROUP BY 1 ORDER BY 1;

\echo '===== G. PRIORITY SOURCES FOR ROLLING PRE-T0 SCORE ====='
SELECT table_name,
 STRING_AGG(column_name,', ' ORDER BY ordinal_position)
    FILTER (WHERE column_name ~* '(patientunitstayid|study_row_id|sofa|t0|unitdischargeoffset|day_start|day_end)') AS relevant_fields
FROM information_schema.columns
WHERE table_schema='public'
  AND table_name IN (
    'eicu_all_icu_sofa_daily_v5',
    'eicu_all_icu_sofa_calendar',
    'ami_step_v26_eicu_30d_model',
    'ami_step_v2_eicu_cohort',
    'ami_step_v26_eicu_new_features'
  )
GROUP BY table_name ORDER BY table_name;

