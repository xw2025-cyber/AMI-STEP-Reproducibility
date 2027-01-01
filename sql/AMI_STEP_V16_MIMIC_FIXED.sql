ROLLBACK;
BEGIN;
DO $$ BEGIN
 IF to_regclass('public.ami_step_v2_mimic_gateb_features') IS NULL
 OR to_regclass('public.ami_step_v2_mimic_cohort') IS NULL
 OR to_regclass('public.ami_step_v7_mimic_final') IS NULL
 OR to_regclass('public.ami_step_v4_mimic_readmission_enriched') IS NULL
 OR to_regclass('mimiciv_hosp.labevents') IS NULL
 THEN RAISE EXCEPTION 'AMI-STEP既有MIMIC队列/V7锁定标签/V4临床表或原始labevents不完整'; END IF;
END $$;
DROP TABLE IF EXISTS public.ami_step_v16_mimic_renal_summary;
CREATE TABLE public.ami_step_v16_mimic_renal_summary AS
WITH idx AS (
 SELECT ROW_NUMBER() OVER(ORDER BY f.stay_id)::integer AS study_row_id,
 f.stay_id,f.hadm_id,f.t0,f.age,f.icu_hours_at_t0,
 f.creatinine_last24h,f.urine_sum12h_ml,
 c.deathtime,c.hospital_expire_flag,c.outtime
 FROM public.ami_step_v2_mimic_gateb_features f
 JOIN public.ami_step_v2_mimic_cohort c ON c.stay_id=f.stay_id
), locked AS (
 SELECT i.*,v.death_48h::integer AS death48,
 CASE WHEN i.hospital_expire_flag=1 AND i.deathtime>i.outtime
  AND i.deathtime<=i.outtime+INTERVAL '7 days' THEN 1 ELSE 0 END::integer AS death7d,
 CASE WHEN to_jsonb(x)->>'hf_history_source_specific' IS NULL THEN NULL
 ELSE (to_jsonb(x)->>'hf_history_source_specific')::boolean END AS hf_code,
 CASE WHEN to_jsonb(x)->>'ckd_history_source_specific' IS NULL THEN NULL
 ELSE (to_jsonb(x)->>'ckd_history_source_specific')::boolean END AS ckd_code,
 CASE WHEN to_jsonb(x)->>'diabetes_history_source_specific' IS NULL THEN NULL
 ELSE (to_jsonb(x)->>'diabetes_history_source_specific')::boolean END AS dm_code
 FROM idx i
 JOIN public.ami_step_v7_mimic_final v ON v.study_row_id=i.study_row_id AND v.strict_ward IS TRUE
 LEFT JOIN public.ami_step_v4_mimic_readmission_enriched x ON x.study_row_id=i.study_row_id
), renal AS (
 SELECT k.*,
 CASE WHEN lab.max_increase IS NULL THEN NULL::numeric ELSE GREATEST(0,lab.max_increase)::numeric END AS creatinine_rise48,
 lab.n_meas48::integer AS creatinine_tests48
 FROM locked k
 LEFT JOIN LATERAL (
  WITH samples AS MATERIALIZED (
   SELECT l.charttime,l.valuenum::numeric AS creat
   FROM mimiciv_hosp.labevents l
   WHERE l.hadm_id=k.hadm_id AND l.itemid=50912
    AND l.charttime >= k.t0-INTERVAL '48 hours' AND l.charttime < k.t0
    AND l.storetime<=k.t0 AND l.valuenum BETWEEN 0.1 AND 20
  )
  SELECT (SELECT COUNT(*) FROM samples) AS n_meas48,
         (SELECT MAX(b.creat-a.creat) FROM samples a JOIN samples b ON a.charttime<b.charttime) AS max_increase
 ) lab ON TRUE
), labels AS (
 SELECT r.*,
 CASE WHEN creatinine_last24h IS NULL THEN '缺失'
 WHEN creatinine_last24h<1.2 THEN '<1.2'
 WHEN creatinine_last24h<2 THEN '1.2–<2.0'
 ELSE '>=2.0' END AS creat24_stratum,
 CASE WHEN creatinine_rise48 IS NULL THEN '无法判断'
 WHEN creatinine_rise48>=0.3 THEN '观察到升高>=0.3 mg/dL'
 ELSE '未观察到升高>=0.3 mg/dL' END AS rise48_stratum,
 CASE WHEN urine_sum12h_ml IS NULL THEN '缺失'
 WHEN urine_sum12h_ml<400 THEN '<400mL'
 WHEN urine_sum12h_ml<800 THEN '400–<800mL'
 ELSE '>=800mL' END AS urine12_stratum
 FROM renal r
), long AS (
 SELECT l.study_row_id,l.death48,l.death7d,t.theme,t.category
 FROM labels l CROSS JOIN LATERAL (VALUES
 ('转科前最近24h肌酐',l.creat24_stratum),
 ('转科前48h肌酐时间顺序升高',l.rise48_stratum),
 ('转科前12h尿量',l.urine12_stratum),
 ('心衰编码记录',CASE WHEN l.hf_code IS NULL THEN '未知' WHEN l.hf_code THEN '阳性' ELSE '阴性' END),
 ('CKD编码记录',CASE WHEN l.ckd_code IS NULL THEN '未知' WHEN l.ckd_code THEN '阳性' ELSE '阴性' END),
 ('糖尿病编码记录',CASE WHEN l.dm_code IS NULL THEN '未知' WHEN l.dm_code THEN '阳性' ELSE '阴性' END)
 ) AS t(theme,category)
)
SELECT 'MIMIC-IV'::text AS 数据库,theme AS 分析维度,category AS 分层,
 COUNT(*)::bigint AS 住院数,COUNT(*) FILTER(WHERE death48=1)::bigint AS "48小时死亡数",
 ROUND(100.0*AVG(death48::numeric),3) AS "48小时死亡率百分比",
 COUNT(*) FILTER(WHERE death7d=1)::bigint AS "7天死亡数",
 ROUND(100.0*AVG(death7d::numeric),3) AS "7天死亡率百分比"
FROM long GROUP BY theme,category;
DO $$ DECLARE n bigint; e48 bigint; e7 bigint; BEGIN
 WITH idx AS (SELECT ROW_NUMBER() OVER(ORDER BY stay_id)::integer AS study_row_id FROM public.ami_step_v2_mimic_gateb_features)
 SELECT COUNT(*),SUM(v.death_48h::integer)
 INTO n,e48 FROM idx i JOIN public.ami_step_v7_mimic_final v ON v.study_row_id=i.study_row_id AND v.strict_ward IS TRUE;
 SELECT SUM("7天死亡数") INTO e7 FROM public.ami_step_v16_mimic_renal_summary WHERE "分析维度"='转科前最近24h肌酐';
 IF n<>5057 OR e48<>56 OR e7<>132 THEN RAISE EXCEPTION '锁定队列/死亡标签不匹配：N=%,48h=%,7d=%（预期5057/56/132），不应使用本结果',n,e48,e7; END IF;
END $$;
COMMIT;
SELECT * FROM public.ami_step_v16_mimic_renal_summary ORDER BY "分析维度","分层";
