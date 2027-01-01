WITH raw AS MATERIALIZED (
SELECT 'V26_正式队列'::text AS src, to_jsonb(t) AS j FROM public.ami_step_v26_eicu_30d_model t
UNION ALL
SELECT 'V17_历史基础队列'::text AS src, to_jsonb(t) AS j FROM public.ami_step_v17_eicu_creatinine_features t
UNION ALL
SELECT 'V26_新增候选'::text AS src, to_jsonb(t) AS j FROM public.ami_step_v26_eicu_new_features t
),
normalized AS (
 SELECT src, j, COALESCE(NULLIF(j->>'patienthealthsystemstayid',''),p.patienthealthsystemstayid::text) AS hospital_key
 FROM raw r
 LEFT JOIN public.patient p ON p.patientunitstayid = CASE WHEN r.j->>'patientunitstayid' ~ '^[0-9]+$' THEN (r.j->>'patientunitstayid')::bigint ELSE NULL END
),
flagged AS (
 SELECT n.*,
        COUNT(*) OVER(PARTITION BY src) AS exact_source_rows,
        CASE WHEN hospital_key IS NOT NULL THEN COUNT(*) OVER(PARTITION BY src,hospital_key) ELSE NULL END AS hospital_key_repeat_count
 FROM normalized n
)
SELECT 'eICU-CRD' AS "数据库",
       src AS "来源表",
       exact_source_rows AS "来源表精确记录数",
       hospital_key AS "统一住院ID_待核对",
       hospital_key_repeat_count AS "相同住院ID记录数_空值不判断",
       NULLIF(j->>'uniquepid','') AS "患者ID", NULL::text AS "住院ID_hadm_id", NULL::text AS "ICU记录ID", hospital_key AS "住院ID_patienthealthsystemstayid", NULLIF(j->>'patientunitstayid','') AS "ICU记录ID_patientunitstayid",
       NULLIF(j->>'study_row_id','') AS "study_row_id",
       NULLIF(j->>'legacy_study_row_id','') AS "legacy_study_row_id",
       COALESCE(NULLIF(j->>'ward_destination',''),NULLIF(j->>'strict_ward_destination',''),NULLIF(j->>'strict_ward','')) AS "转出病区",
       NULLIF(j->>'unitdischargelocation','') AS "ICU离院去向原始值",
       NULLIF(j->>'icu_outtime','') AS "ICU转出时间_如有",
       NULLIF(j->>'unitdischargeoffset','') AS "ICU转出偏移_如有",
       NULLIF(j->>'hospitaldischargeoffset','') AS "住院离院偏移_如有",
       j::text AS "原始记录JSON_保留全部字段"
FROM flagged
ORDER BY CASE src WHEN 'V26_正式队列' THEN 1 WHEN 'V17_历史基础队列' THEN 2 ELSE 3 END, hospital_key NULLS LAST, "study_row_id" NULLS LAST;
