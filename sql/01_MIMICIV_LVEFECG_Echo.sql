DO $$
BEGIN
 IF to_regclass('public.ami_step_v2_mimic_gateb_features') IS NULL
    OR to_regclass('public.ami_step_v2_mimic_gatec_ecg_candidate') IS NULL
    OR to_regclass('public.ami_step_v2_mimic_gatec_echo_study') IS NULL
    OR to_regclass('mimiciv_echo.ami_echo_measurements') IS NULL THEN
   RAISE EXCEPTION '请先在mimiciv数据库执行此前Gate B和Gate C脚本，必要表不存在';
 END IF;
END $$;

DROP TABLE IF EXISTS public.ami_step_v2_gated_mimic_export;
DROP TABLE IF EXISTS public.ami_step_v2_gated_mimic_qc;
DROP TABLE IF EXISTS public.ami_step_v2_gated_lvef_studies;

CREATE TABLE public.ami_step_v2_gated_lvef_studies AS
WITH eligible_studies AS (
 SELECT DISTINCT s.subject_id,s.measurement_id
 FROM public.ami_step_v2_mimic_gatec_echo_study s
 JOIN public.ami_step_v2_mimic_gateb_features f ON f.subject_id=s.subject_id
 JOIN mimiciv_hosp.admissions a ON a.hadm_id=f.hadm_id
 WHERE s.echo_time>=a.admittime AND s.echo_time<f.t0
   AND (UPPER(BTRIM(s.test_type))='TTE' OR s.test_type ILIKE '%transthoracic%')
), raw_values AS (
 SELECT x.subject_id,x.measurement_id::text AS measurement_id,
        LOWER(BTRIM(x.measurement::text)) AS metric,
        CASE WHEN BTRIM(x.result::text) ~ '^[0-9]+([.][0-9]+)?%?$'
             THEN REPLACE(BTRIM(x.result::text),'%','')::numeric END AS val
 FROM mimiciv_echo.ami_echo_measurements x
 JOIN eligible_studies s ON s.subject_id=x.subject_id AND s.measurement_id=x.measurement_id::text
 WHERE LOWER(BTRIM(x.measurement::text)) IN ('lvef','lvef_upper','biplane_lvef','lvef_3d')
), per_study AS (
 SELECT subject_id,measurement_id,
        MAX(val) FILTER (WHERE metric='lvef' AND val BETWEEN 5 AND 90) AS lvef_base,
        MAX(val) FILTER (WHERE metric='lvef_upper' AND val BETWEEN 5 AND 90) AS lvef_upper,
        MAX(val) FILTER (WHERE metric='biplane_lvef' AND val BETWEEN 5 AND 90) AS lvef_biplane,
        MAX(val) FILTER (WHERE metric='lvef_3d' AND val BETWEEN 5 AND 90) AS lvef_3d,
        COUNT(DISTINCT val) FILTER (WHERE metric='lvef' AND val BETWEEN 5 AND 90) AS n_base_values,
        COUNT(DISTINCT val) FILTER (WHERE metric='lvef_upper' AND val BETWEEN 5 AND 90) AS n_upper_values,
        COUNT(DISTINCT val) FILTER (WHERE metric='biplane_lvef' AND val BETWEEN 5 AND 90) AS n_biplane_values,
        COUNT(DISTINCT val) FILTER (WHERE metric='lvef_3d' AND val BETWEEN 5 AND 90) AS n_3d_values
 FROM raw_values GROUP BY subject_id,measurement_id
)
SELECT p.*,
       CASE
         WHEN p.n_biplane_values=1 AND p.lvef_biplane IS NOT NULL THEN 'BIPLANE'
         WHEN p.n_3d_values=1 AND p.lvef_3d IS NOT NULL THEN '3D'
         WHEN p.n_base_values=1 AND p.n_upper_values=1 AND p.lvef_base IS NOT NULL
              AND p.lvef_upper IS NOT NULL AND p.lvef_upper>=p.lvef_base
              AND p.lvef_upper-p.lvef_base<=35 THEN 'PAIR_MIDPOINT'
         WHEN p.lvef_base IS NOT NULL AND p.lvef_upper IS NULL THEN 'SINGLE_LVEF_NOT_USED'
         WHEN p.lvef_upper IS NOT NULL AND p.lvef_base IS NULL THEN 'SINGLE_UPPER_NOT_USED'
         WHEN p.lvef_base IS NOT NULL AND p.lvef_upper IS NOT NULL THEN 'INVALID_OR_DISCORDANT_PAIR'
         ELSE 'NO_VALID_POINT_ESTIMATE'
       END AS lvef_source,
       CASE
         WHEN p.n_biplane_values=1 THEN p.lvef_biplane
         WHEN p.n_3d_values=1 THEN p.lvef_3d
         WHEN p.n_base_values=1 AND p.n_upper_values=1 AND p.lvef_base IS NOT NULL
              AND p.lvef_upper IS NOT NULL AND p.lvef_upper>=p.lvef_base
              AND p.lvef_upper-p.lvef_base<=35
              THEN ROUND((p.lvef_base+p.lvef_upper)/2,1)
       END AS lvef_percent_clean
FROM per_study p;

CREATE INDEX ami_step_v2_gated_lvef_study_idx ON public.ami_step_v2_gated_lvef_studies(subject_id,measurement_id);
ANALYZE public.ami_step_v2_gated_lvef_studies;

CREATE TABLE public.ami_step_v2_gated_mimic_export AS
WITH ecg_last_valid AS (
 SELECT DISTINCT ON (stay_id)
        stay_id,ecg_age_hours,qrs_duration_ms,qtc_bazett_ms,
        machine_report_af_candidate,machine_report_conduction_candidate
 FROM public.ami_step_v2_mimic_gatec_ecg_candidate
 WHERE qrs_duration_ms IS NOT NULL
 ORDER BY stay_id,ecg_time DESC,ecg_study_id DESC
), echo_last_valid AS (
 SELECT DISTINCT ON (f.stay_id)
        f.stay_id,ROUND(EXTRACT(EPOCH FROM (f.t0-s.echo_time))::numeric/3600,2) AS echo_age_hours,
        c.lvef_percent_clean,c.lvef_source,
        c.lvef_base,c.lvef_upper,c.lvef_biplane,c.lvef_3d
 FROM public.ami_step_v2_mimic_gateb_features f
 JOIN mimiciv_hosp.admissions a ON a.hadm_id=f.hadm_id
 JOIN public.ami_step_v2_mimic_gatec_echo_study s
   ON s.subject_id=f.subject_id AND s.echo_time>=a.admittime AND s.echo_time<f.t0
 JOIN public.ami_step_v2_gated_lvef_studies c
   ON c.subject_id=s.subject_id AND c.measurement_id=s.measurement_id
 WHERE c.lvef_percent_clean IS NOT NULL
   AND (UPPER(BTRIM(s.test_type))='TTE' OR s.test_type ILIKE '%transthoracic%')
 ORDER BY f.stay_id,s.echo_time DESC,s.measurement_id DESC
), any_ecg AS (
 SELECT stay_id,COUNT(*)::integer AS ecg_count,
        BOOL_OR(machine_report_af_candidate=1) AS any_machine_af
 FROM public.ami_step_v2_mimic_gatec_ecg_candidate
 GROUP BY stay_id
), any_tte AS (
 SELECT f.stay_id,COUNT(*)::integer AS tte_count
 FROM public.ami_step_v2_mimic_gateb_features f
 JOIN mimiciv_hosp.admissions a ON a.hadm_id=f.hadm_id
 JOIN public.ami_step_v2_mimic_gatec_echo_study s
   ON s.subject_id=f.subject_id AND s.echo_time>=a.admittime AND s.echo_time<f.t0
  AND (UPPER(BTRIM(s.test_type))='TTE' OR s.test_type ILIKE '%transthoracic%')
 GROUP BY f.stay_id
), full_rows AS (
 SELECT DENSE_RANK() OVER(ORDER BY MD5('AMI_STEP_V2_MIMIC_PERSON_GROUP:' || f.subject_id::text)) AS patient_group_id,
        f.stay_id, f.outcome_48h::integer AS outcome_48h,
        f.strict_ward_destination AS strict_ward,
        f.ami_primary_diagnosis AS ami_primary,
        f.type2_mi_coded AS type2_mi,
        (f.subject_ami_hospital_sequence=1) AS first_ami_stay,
        f.age,f.icu_hours_at_t0,f.map_min6_hourly,f.map_mean6_hourly,
        f.map_delta6_hourly,f.hr_mean6_hourly,f.rr_mean6_hourly,
        f.spo2_min6_hourly,f.sbp_min6_hourly,f.urine_sum12h_ml,
        f.creatinine_last24h,f.hemoglobin_last24h,
        f.potassium_last24h,f.lactate_last24h,
        f.vaso6_documented,f.all_infusion_records24h,
        f.map_covered_hours6,f.hr_covered_hours6,f.rr_covered_hours6,
        COALESCE(a.ecg_count,0) AS ecg_count,
        COALESCE(t.tte_count,0) AS tte_count,
        e.ecg_age_hours,e.qrs_duration_ms AS ecg_qrs_ms,
        e.qtc_bazett_ms AS ecg_qtc_ms,
        CASE WHEN a.ecg_count>0 THEN a.any_machine_af::integer END AS ecg_af_machine_any,
        e.machine_report_conduction_candidate AS ecg_conduction_machine_latest,
        h.echo_age_hours,h.lvef_percent_clean AS echo_lvef_percent,
        h.lvef_source,h.lvef_base AS echo_lvef_source_base,h.lvef_upper AS echo_lvef_source_upper
 FROM public.ami_step_v2_mimic_gateb_features f
 LEFT JOIN ecg_last_valid e ON e.stay_id=f.stay_id
 LEFT JOIN echo_last_valid h ON h.stay_id=f.stay_id
 LEFT JOIN any_ecg a ON a.stay_id=f.stay_id
 LEFT JOIN any_tte t ON t.stay_id=f.stay_id
)
SELECT 'MIMIC-IV'::text AS database_source,
       ROW_NUMBER() OVER(ORDER BY stay_id)::integer AS study_row_id,
       patient_group_id,outcome_48h,strict_ward,ami_primary,type2_mi,first_ami_stay,
       age,icu_hours_at_t0,map_min6_hourly,map_mean6_hourly,map_delta6_hourly,
       hr_mean6_hourly,rr_mean6_hourly,spo2_min6_hourly,sbp_min6_hourly,
       urine_sum12h_ml,creatinine_last24h,hemoglobin_last24h,potassium_last24h,lactate_last24h,
       vaso6_documented,all_infusion_records24h,
       map_covered_hours6,hr_covered_hours6,rr_covered_hours6,
       ecg_count,tte_count,ecg_age_hours,ecg_qrs_ms,ecg_qtc_ms,
       ecg_af_machine_any,ecg_conduction_machine_latest,
       echo_age_hours,echo_lvef_percent,lvef_source,
       echo_lvef_source_base,echo_lvef_source_upper
FROM full_rows;

CREATE UNIQUE INDEX ami_step_v2_gated_mimic_export_row_idx ON public.ami_step_v2_gated_mimic_export(study_row_id);
ANALYZE public.ami_step_v2_gated_mimic_export;

CREATE TABLE public.ami_step_v2_gated_mimic_qc AS
WITH named_groups AS (
 SELECT v.cohort AS cohort_name,f.outcome_48h,f.echo_lvef_percent,f.lvef_source,
        f.ecg_qrs_ms,f.ecg_qtc_ms,f.ecg_count,f.tte_count,
        f.ecg_age_hours,f.echo_age_hours
 FROM public.ami_step_v2_gated_mimic_export f
 CROSS JOIN LATERAL (VALUES
  ('全部AMI队列',TRUE),
  ('严格病房去向',f.strict_ward IS TRUE),
  ('未编码2型心梗',f.type2_mi IS FALSE),
  ('严格病房且未编码2型',f.strict_ward IS TRUE AND f.type2_mi IS FALSE)
 ) AS v(cohort,hit)
 WHERE v.hit
), indicators AS (
 SELECT cohort_name,outcome_48h,v.metric,v.hit
 FROM named_groups g
 CROSS JOIN LATERAL (VALUES
  ('有T0前ECG',g.ecg_count>0),
  ('有T0前TTE',g.tte_count>0),
  ('ECG有效QRS',g.ecg_qrs_ms IS NOT NULL),
  ('ECG有效QTc',g.ecg_qtc_ms IS NOT NULL),
  ('Echo数值LVEF清洗后',g.echo_lvef_percent IS NOT NULL),
  ('ECG_QRS+Echo_LVEF同时有效',g.ecg_qrs_ms IS NOT NULL AND g.echo_lvef_percent IS NOT NULL),
  ('ECG近48h且有效QRS',g.ecg_qrs_ms IS NOT NULL AND g.ecg_age_hours<=48),
  ('Echo近48h且有效LVEF',g.echo_lvef_percent IS NOT NULL AND g.echo_age_hours<=48),
  ('Echo_LVEF低于40',g.echo_lvef_percent<40),
  ('ECG_QRS至少120ms',g.ecg_qrs_ms>=120),
  ('ECG_QTc至少500ms',g.ecg_qtc_ms>=500)
 ) AS v(metric,hit)
)
SELECT cohort_name AS "队列",metric AS "指标",COUNT(*) AS "总住院",
       COUNT(*) FILTER (WHERE outcome_48h=1) AS "总事件",
       COUNT(*) FILTER (WHERE hit) AS "符合人数",
       COUNT(*) FILTER (WHERE hit AND outcome_48h=1) AS "符合事件数",
       ROUND(100.0*COUNT(*) FILTER (WHERE hit)/NULLIF(COUNT(*),0),2) AS "总体占比百分比",
       ROUND(100.0*COUNT(*) FILTER (WHERE hit AND outcome_48h=1)/NULLIF(COUNT(*) FILTER (WHERE outcome_48h=1),0),2) AS "事件覆盖率百分比"
FROM indicators GROUP BY cohort_name,metric;

INSERT INTO public.ami_step_v2_gated_mimic_qc
SELECT 'LVEF字段来源',COALESCE(lvef_source,'无有效LVEF'),
       (SELECT COUNT(*) FROM public.ami_step_v2_gated_mimic_export),
       (SELECT COUNT(*) FROM public.ami_step_v2_gated_mimic_export WHERE outcome_48h=1),
       COUNT(*),
       COUNT(*) FILTER (WHERE outcome_48h=1),
       ROUND(100.0*COUNT(*)/NULLIF((SELECT COUNT(*) FROM public.ami_step_v2_gated_mimic_export),0),2),
       ROUND(100.0*COUNT(*) FILTER (WHERE outcome_48h=1)/
             NULLIF((SELECT COUNT(*) FROM public.ami_step_v2_gated_mimic_export WHERE outcome_48h=1),0),2)
FROM public.ami_step_v2_gated_mimic_export GROUP BY COALESCE(lvef_source,'无有效LVEF');

SELECT * FROM public.ami_step_v2_gated_mimic_qc ORDER BY "队列","指标";
SELECT COUNT(*) AS "总住院", COUNT(*) FILTER (WHERE outcome_48h=1) AS "死亡事件",
       COUNT(*) FILTER (WHERE ecg_qrs_ms IS NOT NULL AND echo_lvef_percent IS NOT NULL) AS "联合有效人数",
       COUNT(*) FILTER (WHERE outcome_48h=1 AND ecg_qrs_ms IS NOT NULL AND echo_lvef_percent IS NOT NULL) AS "联合有效事件"
FROM public.ami_step_v2_gated_mimic_export;
