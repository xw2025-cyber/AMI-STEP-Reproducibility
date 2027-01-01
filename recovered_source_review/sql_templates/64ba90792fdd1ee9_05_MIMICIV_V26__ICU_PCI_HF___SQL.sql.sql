DROP TABLE IF EXISTS pg_temp.ami_step_secondary_index;
CREATE TEMP TABLE ami_step_secondary_index (study_row_id bigint,subject_id bigint,hadm_id bigint,stay_id bigint,icu_outtime timestamp,death_h double precision,alive_h double precision) ON COMMIT PRESERVE ROWS;
INSERT INTO ami_step_secondary_index /*__AMI_STEP_LOCAL_ROWS_0001__*/;
CREATE INDEX ON ami_step_secondary_index(hadm_id);
DROP TABLE IF EXISTS pg_temp.ami_step_secondary_m_results;
CREATE TEMP TABLE ami_step_secondary_m_results ON COMMIT PRESERVE ROWS AS
WITH icu_candidates AS (
 SELECT s.study_row_id,t.intime,t.careunit,EXTRACT(EPOCH FROM (t.intime-s.icu_outtime))/3600.0 AS gap_h
 FROM ami_step_secondary_index s JOIN mimiciv_hosp.transfers t ON t.hadm_id=s.hadm_id
 WHERE t.intime>s.icu_outtime AND t.intime<=s.icu_outtime+interval '7 days'
 AND t.careunit ~* '(ICU|CCU|CSRU)'
 AND t.careunit !~* '(Step.?down|Intermediate|Nursery)'
 AND (s.death_h IS NULL OR EXTRACT(EPOCH FROM (t.intime-s.icu_outtime))/3600.0<s.death_h)
 AND (s.alive_h IS NULL OR EXTRACT(EPOCH FROM (t.intime-s.icu_outtime))/3600.0<s.alive_h)
), icu_agg AS (
 SELECT study_row_id,MIN(gap_h) FILTER(WHERE gap_h>0) AS any_return_h,
 MIN(gap_h) FILTER(WHERE gap_h>=6) AS return_after_6h_h,
 MIN(gap_h) FILTER(WHERE gap_h>=24) AS return_after_24h_h,
 COUNT(*) FILTER(WHERE gap_h>=6) AS return_unit_rows_7d
 FROM icu_candidates GROUP BY study_row_id
), pci_audit AS (
 SELECT s.study_row_id,pi.chartdate,pi.icd_code,pi.icd_version,dp.long_title,
 CASE WHEN (pi.icd_version=9 AND replace(pi.icd_code,'.','') IN ('0066','3606','3607')) OR
 (pi.icd_version=10 AND pi.icd_code LIKE '027%' AND COALESCE(dp.long_title,'') ILIKE '%coronary%')
 THEN 1 ELSE 0 END AS pci_code_supported
 FROM ami_step_secondary_index s JOIN mimiciv_hosp.procedures_icd pi ON pi.hadm_id=s.hadm_id
 LEFT JOIN mimiciv_hosp.d_icd_procedures dp ON dp.icd_code=pi.icd_code AND dp.icd_version=pi.icd_version
 WHERE ((pi.icd_version=9 AND replace(pi.icd_code,'.','') IN ('0066','3606','3607')) OR
       (pi.icd_version=10 AND pi.icd_code LIKE '027%' AND COALESCE(dp.long_title,'') ILIKE '%coronary%'))
), pci_agg AS (
 SELECT s.study_row_id,
 MIN(p.chartdate) FILTER (WHERE p.pci_code_supported=1 AND p.chartdate<=s.icu_outtime::date) AS first_pci_during_or_before_icu_day,
 MIN(p.chartdate) FILTER (WHERE p.pci_code_supported=1 AND p.chartdate>s.icu_outtime::date AND p.chartdate<=(s.icu_outtime+interval '7 days')::date AND (s.alive_h IS NULL OR p.chartdate<= (s.icu_outtime+s.alive_h*interval '1 hour')::date) AND (s.death_h IS NULL OR p.chartdate <= (s.icu_outtime+s.death_h*interval '1 hour')::date)) AS first_post_icu_pci_day_strict,
 COUNT(*) FILTER (WHERE p.pci_code_supported=1) AS all_icu_hospitalization_pci_bill_rows
 FROM ami_step_secondary_index s LEFT JOIN pci_audit p ON p.study_row_id=s.study_row_id
 GROUP BY s.study_row_id,s.icu_outtime,s.death_h,s.alive_h
),hf_codes AS (
 SELECT s.study_row_id, COUNT(*) AS hf_discharge_code_rows
 FROM ami_step_secondary_index s JOIN mimiciv_hosp.diagnoses_icd dx ON dx.hadm_id=s.hadm_id
 WHERE (dx.icd_version=9 AND dx.icd_code LIKE '428%') OR (dx.icd_version=10 AND dx.icd_code LIKE 'I50%')
 GROUP BY s.study_row_id
)
SELECT s.study_row_id,s.hadm_id,s.stay_id,
 EXTRACT(EPOCH FROM (s.icu_outtime-s.icu_outtime))/3600 AS time_anchor_check_h,
 s.death_h,s.alive_h,i.any_return_h,i.return_after_6h_h,i.return_after_24h_h,COALESCE(i.return_unit_rows_7d,0) AS return_unit_rows_7d,
 CASE WHEN i.return_after_6h_h>0 AND i.return_after_6h_h<=48 THEN 1 ELSE 0 END AS icu_return_48h_6h_gap,
 CASE WHEN i.return_after_6h_h>0 AND i.return_after_6h_h<=168 THEN 1 ELSE 0 END AS icu_return_7d_6h_gap,
 CASE WHEN i.return_after_6h_h IS NOT NULL AND (s.death_h IS NULL OR i.return_after_6h_h<s.death_h) THEN 1 ELSE 0 END AS icu_return_before_death,
 p.first_pci_during_or_before_icu_day,p.first_post_icu_pci_day_strict,
 CASE WHEN p.first_post_icu_pci_day_strict IS NOT NULL THEN 1 ELSE 0 END AS pci_after_icu_date_evidence_7d,
 CASE WHEN p.first_post_icu_pci_day_strict IS NOT NULL AND p.first_pci_during_or_before_icu_day IS NOT NULL THEN 1 ELSE 0 END AS repeat_pci_possible_not_adjudicated,
 COALESCE(p.all_icu_hospitalization_pci_bill_rows,0) AS pci_bill_rows,
 COALESCE(h.hf_discharge_code_rows,0) AS hf_anywhere_hospitalization_no_onset_time,
 CASE WHEN s.death_h IS NOT NULL AND s.death_h<=48 THEN 1 WHEN i.return_after_6h_h IS NOT NULL AND i.return_after_6h_h<=48 THEN 1 ELSE 0 END AS death_or_icu_return_48h,
 CASE WHEN s.death_h IS NOT NULL AND s.death_h<=168 THEN 1 WHEN i.return_after_6h_h IS NOT NULL AND i.return_after_6h_h<=168 THEN 1 ELSE 0 END AS death_or_icu_return_7d
FROM ami_step_secondary_index s
LEFT JOIN icu_agg i USING(study_row_id)
LEFT JOIN pci_agg p USING(study_row_id)
LEFT JOIN hf_codes h USING(study_row_id);
SELECT * FROM ami_step_secondary_m_results ORDER BY study_row_id;