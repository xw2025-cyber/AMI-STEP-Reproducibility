WITH idx AS (
 SELECT ROW_NUMBER() OVER (ORDER BY f.patientunitstayid)::integer AS study_row_id,
        f.patientunitstayid, f.t0_offset_minutes, f.creatinine_last24h,
        c.hospitaldischargeoffset, c.unitdischargeoffset, c.hospitaldischargestatus
 FROM public.ami_step_v2_eicu_gateb_features f
 JOIN public.ami_step_v2_eicu_cohort c
   ON c.patientunitstayid=f.patientunitstayid
), locked AS (
 SELECT i.*,
        v.death_48h::integer AS death48,
        CASE WHEN LOWER(TRIM(i.hospitaldischargestatus))='expired'
                   AND i.hospitaldischargeoffset>i.unitdischargeoffset
                   AND i.hospitaldischargeoffset<=i.unitdischargeoffset+10080
             THEN 1 ELSE 0 END AS death7d
 FROM idx i
 JOIN public.ami_step_v7_eicu_final v ON v.study_row_id=i.study_row_id
 WHERE i.creatinine_last24h IS NULL
), source_check AS (
 SELECT k.*, COALESCE(lab.n_raw24,0) AS n_raw24,
        COALESCE(lab.n_available24,0) AS n_available24
 FROM locked k
 LEFT JOIN LATERAL (
  SELECT COUNT(*) AS n_raw24,
         COUNT(*) FILTER (WHERE l.labresultrevisedoffset<=k.t0_offset_minutes) AS n_available24
  FROM public.lab l
  WHERE l.patientunitstayid=k.patientunitstayid
    AND LOWER(TRIM(l.labname))='creatinine'
    AND l.labresultoffset>=k.t0_offset_minutes-1440
    AND l.labresultoffset<k.t0_offset_minutes
    AND l.labresult BETWEEN 0.1 AND 20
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
