WITH idx AS (
 SELECT ROW_NUMBER() OVER (ORDER BY f.stay_id)::integer AS study_row_id,
        f.stay_id, f.hadm_id, f.t0, f.creatinine_last24h,
        c.outtime, c.deathtime, c.hospital_expire_flag
 FROM public.ami_step_v2_mimic_gateb_features f
 JOIN public.ami_step_v2_mimic_cohort c ON c.stay_id=f.stay_id
), eligible AS (
 SELECT i.*, v.death_48h::integer AS death48,
        CASE WHEN i.hospital_expire_flag=1 AND i.deathtime>i.outtime
                       AND i.deathtime<=i.outtime+INTERVAL '7 days'
             THEN 1 ELSE 0 END::integer AS death7d
 FROM idx i
 JOIN public.ami_step_v7_mimic_final v ON v.study_row_id=i.study_row_id AND v.strict_ward IS TRUE
 WHERE i.creatinine_last24h IS NULL
), checked AS (
 SELECT k.*,
        s.last_draw_time, s.last_available_time,
        COALESCE(s.n_raw24,0) AS n_raw24,
        COALESCE(s.n_available24,0) AS n_available24,
        EXTRACT(EPOCH FROM (k.outtime-k.t0))/3600.0 AS t0_to_exit_hours,
        EXTRACT(EPOCH FROM (k.t0-s.last_draw_time))/3600.0 AS last_draw_gap_hours
 FROM eligible k
 LEFT JOIN LATERAL (
  SELECT MAX(l.charttime) AS last_draw_time,
         MAX(l.charttime) FILTER (WHERE l.storetime<=k.t0) AS last_available_time,
         COUNT(*) FILTER (WHERE l.charttime>=k.t0-INTERVAL '24 hours') AS n_raw24,
         COUNT(*) FILTER (WHERE l.charttime>=k.t0-INTERVAL '24 hours'
                           AND l.storetime<=k.t0) AS n_available24
  FROM mimiciv_hosp.labevents l
  WHERE l.hadm_id=k.hadm_id AND l.itemid=50912
    AND l.charttime<k.t0 AND l.valuenum BETWEEN 0.1 AND 20
 ) s ON TRUE
), classified AS (
 SELECT *,
        CASE
         WHEN n_raw24>0 AND n_available24=0 THEN '05_24h内检测但T0前结果不可用'
         WHEN n_raw24>0 AND n_available24>0 THEN '06_需检查宽表提取'
         WHEN last_draw_time IS NULL THEN '01_本次住院T0前无有效肌酐'
         WHEN last_draw_gap_hours<48 THEN '02_最近肌酐距T0为24至48h'
         WHEN last_draw_gap_hours<72 THEN '03_最近肌酐距T0为48至72h'
         ELSE '04_最近肌酐距T0超过72h'
        END AS category
 FROM checked
)
SELECT 'MIMIC-IV' AS "数据库", category AS "核查分层",
       COUNT(*)::bigint AS "住院数",
       SUM(death48)::bigint AS "48小时死亡数",
       SUM(death7d)::bigint AS "7天死亡数",
       ROUND(100.0*AVG(death48::numeric),3) AS "48小时死亡率百分比",
       COUNT(*) FILTER (WHERE last_available_time IS NOT NULL)::bigint AS "T0前曾有可用肌酐数",
       COUNT(*) FILTER (WHERE ABS(t0_to_exit_hours-2)>0.5)::bigint AS "T0距ICU转出非约2h数",
       COUNT(*) FILTER (WHERE death48=1 AND deathtime<=outtime)::bigint AS "48h死亡但死亡时间未晚于ICU转出数",
       ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY last_draw_gap_hours))::numeric,1) AS "最近原始肌酐距T0中位小时"
FROM classified
GROUP BY category
ORDER BY category;
