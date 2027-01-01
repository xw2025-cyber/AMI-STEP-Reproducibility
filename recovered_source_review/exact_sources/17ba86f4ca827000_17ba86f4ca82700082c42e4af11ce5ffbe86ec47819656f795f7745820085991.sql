BEGIN;
CREATE TEMP TABLE tmp_ami30_mimic_map ON COMMIT DROP AS
WITH old_stays AS (
 SELECT f.stay_id,f.hadm_id
 FROM public.ami_step_v2_mimic_gateb_features f
 JOIN public.ami_step_v2_mimic_cohort c ON c.stay_id=f.stay_id
 WHERE c.flag_adult IS TRUE AND c.flag_icu_gt24h IS TRUE
   AND c.flag_alive_at_exit IS TRUE AND c.flag_consistent_hospital_time IS TRUE
   AND c.destination_class='非ICU病房候选'
   AND c.death48h_in_hospital IS NOT NULL
   AND UPPER(TRIM(COALESCE(c.next_careunit,''))) NOT IN ('DISCHARGE LOUNGE','NURSERY','UNKNOWN')
   AND c.outtime<=c.intime+INTERVAL '7 days'
), all_stays AS (
 SELECT * FROM old_stays
 UNION ALL
 SELECT stay_id,hadm_id FROM public.ami_step_v26_mimic_new_features
)
SELECT ROW_NUMBER() OVER(ORDER BY stay_id)::integer AS study_row_id,stay_id,hadm_id
FROM all_stays;

DO $$ DECLARE a bigint; b bigint; BEGIN
 SELECT COUNT(*),COUNT(DISTINCT stay_id) INTO a,b FROM tmp_ami30_mimic_map;
 IF a<>5696 OR b<>a THEN RAISE EXCEPTION 'MIMIC-ID映射数量异常：%（唯一%）',a,b; END IF;
 IF EXISTS (
  SELECT 1 FROM tmp_ami30_mimic_map m
  JOIN public.ami_step_v26_mimic_30d_model z USING(study_row_id)
  JOIN public.ami_step_v2_mimic_cohort c ON c.stay_id=m.stay_id
  WHERE ABS(z.icu_days-EXTRACT(EPOCH FROM(c.outtime-c.intime))/86400.0)>0.00001
     OR z.age<>c.age_at_icu
 ) THEN RAISE EXCEPTION 'MIMIC-ID按排序对齐失败，终止'; END IF;
END $$;

WITH diag AS (
 SELECT m.study_row_id,
        COUNT(di.icd_code) AS code_n,
        COALESCE(BOOL_OR((di.icd_version=9 AND di.icd_code LIKE '428%')
             OR (di.icd_version=10 AND di.icd_code LIKE 'I50%')),FALSE) AS hf,
        COALESCE(BOOL_OR((di.icd_version=9 AND di.icd_code LIKE '585%')
             OR (di.icd_version=10 AND di.icd_code LIKE 'N18%')),FALSE) AS ckd,
        COALESCE(BOOL_OR((di.icd_version=9 AND di.icd_code LIKE '250%')
             OR (di.icd_version=10 AND (di.icd_code LIKE 'E08%' OR di.icd_code LIKE 'E09%'
               OR di.icd_code LIKE 'E10%' OR di.icd_code LIKE 'E11%' OR di.icd_code LIKE 'E12%' OR di.icd_code LIKE 'E13%'))),FALSE) AS dm
 FROM tmp_ami30_mimic_map m
 LEFT JOIN mimiciv_hosp.diagnoses_icd di ON di.hadm_id=m.hadm_id
 GROUP BY m.study_row_id
), features AS (
 SELECT z.study_row_id,z.death48,z.death7d,z.original_7d,
        CASE WHEN d.code_n=0 THEN '无诊断编码记录'
             WHEN d.hf AND d.ckd THEN '心衰+CKD'
             WHEN d.hf THEN '仅心衰'
             WHEN d.ckd THEN '仅CKD'
             ELSE '两者均无编码' END AS comorbidity,
        (d.hf::integer+d.ckd::integer+d.dm::integer) AS code_burden
 FROM public.ami_step_v26_mimic_30d_model z
 JOIN diag d ON z.study_row_id=d.study_row_id
)
SELECT 'MIMIC-IV' AS database,
       CASE WHEN original_7d THEN '原7天' ELSE '新增7至30天' END AS cohort,
       comorbidity,code_burden,COUNT(*) AS n,
       SUM(death48) AS death48,SUM(death7d) AS death7d,
       ROUND(100.0*AVG(death48::numeric),3) AS death48_pct,
       ROUND(100.0*AVG(death7d::numeric),3) AS death7d_pct
FROM features
GROUP BY original_7d,comorbidity,code_burden
ORDER BY original_7d DESC,comorbidity,code_burden;
COMMIT;
