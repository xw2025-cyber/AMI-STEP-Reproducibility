BEGIN;
CREATE TEMP TABLE tmp_ami30_eicu_map ON COMMIT DROP AS
WITH old_stays AS (
 SELECT f.patientunitstayid
 FROM public.ami_step_v2_eicu_gateb_features f
 JOIN public.ami_step_v2_eicu_cohort c ON c.patientunitstayid=f.patientunitstayid
 WHERE c.flag_adult IS TRUE AND c.flag_icu_gt24h IS TRUE
   AND c.flag_alive_at_exit IS TRUE AND c.flag_consistent_hospital_time IS TRUE
   AND c.destination_class='非ICU病房候选'
   AND c.death48h_hospital_proxy IS NOT NULL
   AND c.unitdischargeoffset<=10080
), all_stays AS (
 SELECT patientunitstayid FROM old_stays
 UNION ALL
 SELECT patientunitstayid FROM public.ami_step_v26_eicu_new_features
)
SELECT ROW_NUMBER() OVER(ORDER BY patientunitstayid)::integer AS study_row_id,patientunitstayid
FROM all_stays;

DO $$ DECLARE a bigint; b bigint; BEGIN
 SELECT COUNT(*),COUNT(DISTINCT patientunitstayid) INTO a,b FROM tmp_ami30_eicu_map;
 IF a<>4923 OR b<>a THEN RAISE EXCEPTION 'eICU-ID映射数量异常：%（唯一%）',a,b; END IF;
 IF EXISTS (
  SELECT 1 FROM tmp_ami30_eicu_map m
  JOIN public.ami_step_v26_eicu_30d_model z USING(study_row_id)
  JOIN public.ami_step_v2_eicu_cohort c ON c.patientunitstayid=m.patientunitstayid
  WHERE ABS(z.icu_days-c.unitdischargeoffset/1440.0)>0.00001
 ) THEN RAISE EXCEPTION 'eICU-ID按排序对齐失败，终止'; END IF;
END $$;

WITH diag AS (
 SELECT m.study_row_id, COUNT(d.patientunitstayid) AS code_n,
        COALESCE(BOOL_OR(REPLACE(UPPER(COALESCE(d.icd9code,'')),'.','') ~
           '(^|[^A-Z0-9])(I50|428)'),FALSE) AS hf,
        COALESCE(BOOL_OR(REPLACE(UPPER(COALESCE(d.icd9code,'')),'.','') ~
           '(^|[^A-Z0-9])(N18|585)'),FALSE) AS ckd,
        COALESCE(BOOL_OR(REPLACE(UPPER(COALESCE(d.icd9code,'')),'.','') ~
           '(^|[^A-Z0-9])(250|E08|E09|E10|E11|E12|E13)'),FALSE) AS dm
 FROM tmp_ami30_eicu_map m
 LEFT JOIN public.diagnosis d ON d.patientunitstayid=m.patientunitstayid
 GROUP BY m.study_row_id
), features AS (
 SELECT z.study_row_id,z.death48,z.death7d,z.original_7d,
        CASE WHEN d.code_n=0 THEN '无诊断编码记录'
             WHEN d.hf AND d.ckd THEN '心衰+CKD'
             WHEN d.hf THEN '仅心衰'
             WHEN d.ckd THEN '仅CKD'
             ELSE '两者均无编码' END AS comorbidity,
        (d.hf::integer+d.ckd::integer+d.dm::integer) AS code_burden
 FROM public.ami_step_v26_eicu_30d_model z
 JOIN diag d ON z.study_row_id=d.study_row_id
)
SELECT 'eICU-CRD' AS database,
       CASE WHEN original_7d THEN '原7天' ELSE '新增7至30天' END AS cohort,
       comorbidity,code_burden,COUNT(*) AS n,
       SUM(death48) AS death48,SUM(death7d) AS death7d,
       ROUND(100.0*AVG(death48::numeric),3) AS death48_pct,
       ROUND(100.0*AVG(death7d::numeric),3) AS death7d_pct
FROM features
GROUP BY original_7d,comorbidity,code_burden
ORDER BY original_7d DESC,comorbidity,code_burden;
COMMIT;
