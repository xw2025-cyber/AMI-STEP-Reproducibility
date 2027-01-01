WITH idx AS (
 SELECT ROW_NUMBER() OVER (ORDER BY f.patientunitstayid)::integer AS study_row_id,
        f.patientunitstayid, f.t0_offset_minutes, f.creatinine_last24h,
        c.unitdischargeoffset, c.hospitaldischargeoffset, c.hospitaldischargestatus
 FROM public.ami_step_v2_eicu_gateb_features f
 JOIN public.ami_step_v2_eicu_cohort c ON c.patientunitstayid=f.patientunitstayid
), eligible AS (
 SELECT i.*, v.death_48h::integer AS death48,
        CASE WHEN LOWER(TRIM(i.hospitaldischargestatus))='expired'
                       AND i.hospitaldischargeoffset>i.unitdischargeoffset
                       AND i.hospitaldischargeoffset<=i.unitdischargeoffset+10080
             THEN 1 ELSE 0 END::integer AS death7d
 FROM idx i
 JOIN public.ami_step_v7_eicu_final v ON v.study_row_id=i.study_row_id
 WHERE i.creatinine_last24h IS NULL
), checked AS (
 SELECT k.*,
        s.last_draw_offset, s.last_available_offset,
        COALESCE(s.n_raw24,0) AS n_raw24,
        COALESCE(s.n_available24,0) AS n_available24,
        (k.unitdischargeoffset-k.t0_offset_minutes)/60.0 AS t0_to_exit_hours,
        (k.t0_offset_minutes-s.last_draw_offset)/60.0 AS last_draw_gap_hours
 FROM eligible k
 LEFT JOIN LATERAL (
  SELECT MAX(l.labresultoffset) AS last_draw_offset,
         MAX(l.labresultoffset) FILTER (WHERE l.labresultrevisedoffset<=k.t0_offset_minutes) AS last_available_offset,
         COUNT(*) FILTER (WHERE l.labresultoffset>=k.t0_offset_minutes-1440) AS n_raw24,
         COUNT(*) FILTER (WHERE l.labresultoffset>=k.t0_offset_minutes-1440
                           AND l.labresultrevisedoffset<=k.t0_offset_minutes) AS n_available24
  FROM public.lab l
  WHERE l.patientunitstayid=k.patientunitstayid
    AND LOWER(TRIM(l.labname))='creatinine'
    AND l.labresultoffset<k.t0_offset_minutes
    AND l.labresult BETWEEN 0.1 AND 20
 ) s ON TRUE
), classified AS (
 SELECT *,
        CASE
         WHEN n_raw24>0 AND n_available24=0 THEN '05_24h内检测但T0前结果不可用'
         WHEN n_raw24>0 AND n_available24>0 THEN '06_需检查宽表提取'
         WHEN last_draw_offset IS NULL THEN '01_当前ICU记录中T0前无有效肌酐'
         WHEN last_draw_gap_hours<48 THEN '02_最近肌酐距T0为24至48h'
         WHEN last_draw_gap_hours<72 THEN '03_最近肌酐距T0为48至72h'
         ELSE '04_最近肌酐距T0超过72h'
        END AS category
 FROM checked
)
SELECT 'eICU' AS "数据库", category AS "核查分层",
       COUNT(*)::bigint AS "住院数",
       SUM(death48)::bigint AS "48小时死亡数",
       SUM(death7d)::bigint AS "7天死亡数",
       ROUND(100.0*AVG(death48::numeric),3) AS "48小时死亡率百分比",
       COUNT(*) FILTER (WHERE last_available_offset IS NOT NULL)::bigint AS "T0前曾有可用肌酐数",
       COUNT(*) FILTER (WHERE ABS(t0_to_exit_hours-2)>0.5)::bigint AS "T0距ICU转出非约2h数",
       COUNT(*) FILTER (WHERE death48=1 AND hospitaldischargeoffset<=unitdischargeoffset)::bigint AS "48h死亡但出院偏移不晚于ICU转出数",
       ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY last_draw_gap_hours))::numeric,1) AS "最近原始肌酐距T0中位小时"
FROM classified
GROUP BY category
ORDER BY category;
