DO $$
DECLARE n integer;
BEGIN
 IF to_regclass('public.ami_step_v2_eicu_gateb_features') IS NULL
 OR to_regclass('public.ami_step_v4_eicu_readmission_enriched') IS NULL
 OR to_regclass('public.nursecharting') IS NULL THEN
  RAISE EXCEPTION '缺少eICU V2 GateB、V4患者宽表或public.nursecharting，请连接eicu数据库';
 END IF;
 SELECT COUNT(*) INTO n FROM public.ami_step_v2_eicu_gateb_features;
 IF n <> 4494 THEN RAISE EXCEPTION 'V2 GateB行数不等于锁定的4494：%',n; END IF;
END $$;

DROP TABLE IF EXISTS public.ami_step_v11_eicu_gcs_recovery;
CREATE TABLE public.ami_step_v11_eicu_gcs_recovery AS
WITH cohort AS MATERIALIZED (
 SELECT ROW_NUMBER() OVER(ORDER BY f.patientunitstayid)::integer AS study_row_id,
        f.patientunitstayid, f.t0_offset_minutes
 FROM public.ami_step_v2_eicu_gateb_features f
),
source_rows AS MATERIALIZED (
 SELECT c.study_row_id,n.nursingchartoffset,n.nursingchartentryoffset,
        LOWER(COALESCE(n.nursingchartcelltypevallabel,'')) AS label_text,
        LOWER(COALESCE(n.nursingchartcelltypevalname,'')) AS name_text,
        CASE WHEN TRIM(COALESCE(n.nursingchartvalue,'')) ~ '^[0-9]+([.][0-9]+)?$'
             THEN TRIM(n.nursingchartvalue)::numeric END AS val_numeric
 FROM public.nursecharting n
 JOIN cohort c ON c.patientunitstayid=n.patientunitstayid
 WHERE n.nursingchartoffset >= c.t0_offset_minutes-1440
   AND n.nursingchartoffset < c.t0_offset_minutes
   AND n.nursingchartentryoffset <= c.t0_offset_minutes
   AND (
     n.nursingchartcelltypevallabel ~* '(Glasgow coma|GCS)' OR
     n.nursingchartcelltypevalname ~* '(^GCS|GCS Total|^Eyes$|^Motor$|^Verbal$|Glasgow)' 
   )
),
typed AS (
 SELECT study_row_id,nursingchartoffset,nursingchartentryoffset,val_numeric,
        CASE
         WHEN label_text LIKE '%glasgow%' AND (name_text ~ '(total|value)' OR name_text='gcs') THEN 'total'
         WHEN name_text ~ '(^gcs[ _-]*eyes?$|^eyes?$)' AND label_text LIKE '%glasgow%' THEN 'eyes'
         WHEN name_text ~ '(^gcs[ _-]*motor$|^motor$)' AND label_text LIKE '%glasgow%' THEN 'motor'
         WHEN name_text ~ '(^gcs[ _-]*verbal$|^verbal$)' AND label_text LIKE '%glasgow%' THEN 'verbal'
         ELSE NULL END AS component
 FROM source_rows
),
valid_components AS (
 SELECT study_row_id,nursingchartoffset,nursingchartentryoffset,component,val_numeric,
        ROW_NUMBER() OVER (
          PARTITION BY study_row_id,nursingchartoffset,component
          ORDER BY nursingchartentryoffset DESC
        ) AS same_time_rank
 FROM typed
 WHERE (component='total' AND val_numeric BETWEEN 3 AND 15)
    OR (component='eyes' AND val_numeric BETWEEN 1 AND 4)
    OR (component='motor' AND val_numeric BETWEEN 1 AND 6)
    OR (component='verbal' AND val_numeric BETWEEN 1 AND 5)
),
timepoint AS (
 SELECT study_row_id,nursingchartoffset,
        MAX(val_numeric) FILTER (WHERE component='total') AS total,
        MAX(val_numeric) FILTER (WHERE component='eyes') AS eyes,
        MAX(val_numeric) FILTER (WHERE component='motor') AS motor,
        MAX(val_numeric) FILTER (WHERE component='verbal') AS verbal
 FROM valid_components
 WHERE same_time_rank=1
 GROUP BY study_row_id,nursingchartoffset
),
candidates AS (
 SELECT study_row_id,nursingchartoffset,
        CASE WHEN total IS NOT NULL THEN total
             WHEN eyes IS NOT NULL AND motor IS NOT NULL AND verbal IS NOT NULL
             THEN eyes+motor+verbal END AS gcs_value,
        CASE WHEN total IS NOT NULL THEN 'direct_total'
             WHEN eyes IS NOT NULL AND motor IS NOT NULL AND verbal IS NOT NULL
             THEN 'same_offset_three_components' END AS source_type
 FROM timepoint
),
most_recent AS (
 SELECT DISTINCT ON (study_row_id) study_row_id,nursingchartoffset,gcs_value,source_type
 FROM candidates
 WHERE gcs_value BETWEEN 3 AND 15
 ORDER BY study_row_id,nursingchartoffset DESC,
          CASE WHEN source_type='direct_total' THEN 0 ELSE 1 END
)
SELECT v.study_row_id,v.gcs_last24h AS old_last24h_gcs,
       r.gcs_value::numeric AS recovered_last24h_gcs,
       r.source_type AS recovered_source,
       r.nursingchartoffset AS recovered_offset_minutes,
       CASE WHEN v.gcs_last24h IS NULL AND r.gcs_value BETWEEN 3 AND 15 THEN TRUE ELSE FALSE END AS new_recovery,
       CASE WHEN v.gcs_last24h IS NOT NULL AND r.gcs_value IS NOT NULL
                  AND v.gcs_last24h::numeric<>r.gcs_value THEN TRUE ELSE FALSE END AS original_source_disagreement
FROM public.ami_step_v4_eicu_readmission_enriched v
LEFT JOIN most_recent r ON r.study_row_id=v.study_row_id;
CREATE UNIQUE INDEX ami_step_v11_eicu_gcs_recovery_uidx
 ON public.ami_step_v11_eicu_gcs_recovery(study_row_id);
ANALYZE public.ami_step_v11_eicu_gcs_recovery;

DO $$
DECLARE n integer;
BEGIN
 SELECT COUNT(*) INTO n FROM public.ami_step_v11_eicu_gcs_recovery;
 IF n<>4494 THEN RAISE EXCEPTION 'GCS输出队列不等于4494：%',n; END IF;
END $$;

DROP TABLE IF EXISTS public.ami_step_v11_eicu_gcs_recovery_qc;
CREATE TABLE public.ami_step_v11_eicu_gcs_recovery_qc AS
SELECT '全部主队列'::text AS "指标",COUNT(*)::bigint AS "住院数" FROM public.ami_step_v11_eicu_gcs_recovery
UNION ALL
SELECT '原始24h GCS有效',COUNT(*) FROM public.ami_step_v11_eicu_gcs_recovery WHERE old_last24h_gcs IS NOT NULL
UNION ALL
SELECT '原GCS缺失且成功新增',COUNT(*) FROM public.ami_step_v11_eicu_gcs_recovery WHERE new_recovery
UNION ALL
SELECT '仍缺失GCS',COUNT(*) FROM public.ami_step_v11_eicu_gcs_recovery WHERE old_last24h_gcs IS NULL AND NOT new_recovery
UNION ALL
SELECT '新来源为三分项同一时刻相加',COUNT(*) FROM public.ami_step_v11_eicu_gcs_recovery WHERE recovered_source='same_offset_three_components'
UNION ALL
SELECT '新来源与原总分不一致待复核',COUNT(*) FROM public.ami_step_v11_eicu_gcs_recovery WHERE original_source_disagreement;

SELECT * FROM public.ami_step_v11_eicu_gcs_recovery_qc ORDER BY "指标";
