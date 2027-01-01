WITH idx AS (
 SELECT ROW_NUMBER() OVER (ORDER BY f.stay_id)::integer AS study_row_id,
        f.stay_id, f.hadm_id, f.t0, f.creatinine_last24h,
        c.deathtime, c.hospital_expire_flag, c.outtime
 FROM public.ami_step_v2_mimic_gateb_features f
 JOIN public.ami_step_v2_mimic_cohort c ON c.stay_id=f.stay_id
), locked AS (
 SELECT i.*,
        v.death_48h::integer AS death48,
        CASE WHEN i.hospital_expire_flag=1 AND i.deathtime>i.outtime
                   AND i.deathtime<=i.outtime+INTERVAL '7 days'
             THEN 1 ELSE 0 END AS death7d
 FROM idx i
 JOIN public.ami_step_v7_mimic_final v
   ON v.study_row_id=i.study_row_id AND v.strict_ward IS TRUE
 WHERE i.creatinine_last24h IS NULL
), source_check AS (
 SELECT k.*, COALESCE(lab.n_raw24,0) AS n_raw24,
        COALESCE(lab.n_available24,0) AS n_available24
 FROM locked k
 LEFT JOIN LATERAL (
  SELECT COUNT(*) AS n_raw24,
         COUNT(*) FILTER (WHERE l.storetime<=k.t0) AS n_available24
  FROM mimiciv_hosp.labevents l
  WHERE l.hadm_id=k.hadm_id AND l.itemid=50912
    AND l.charttime>=k.t0-INTERVAL '24 hours'
    AND l.charttime<k.t0
    AND l.valuenum BETWEEN 0.1 AND 20
 ) lab ON TRUE
), classified AS (
 SELECT *, CASE
   WHEN n_raw24=0 THEN '原始源表24小时无有效肌酐'
   WHEN n_available24=0 THEN '存在原始记录但T0前尚不可用'
   ELSE '源表T0前有记录但特征表为缺失'
  END AS reason
 FROM source_check
)
SELECT reason AS "缺失来源类型",
       COUNT(*)::bigint AS "住院数",
       SUM(death48)::bigint AS "48小时死亡数",
       SUM(death7d)::bigint AS "7天死亡数",
       ROUND(100.0*AVG(death48::numeric),3) AS "48小时死亡率百分比",
       COUNT(*) FILTER (WHERE n_raw24>0)::bigint AS "原始24小时存在记录数",
       COUNT(*) FILTER (WHERE n_available24>0)::bigint AS "T0前可见记录数"
FROM classified GROUP BY reason ORDER BY "住院数" DESC;
