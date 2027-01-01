WITH ami_step_e_keys_v26_anchor_original AS MATERIALIZED (
SELECT v.study_row_id::bigint AS study_row_id,v.hospital_stay_id::bigint AS hospital_stay_id,v.source_unit_id::bigint AS source_unit_id,v.v26_t0_unit_min::integer AS v26_t0_unit_min,v.source_group::text AS source_group,v.old_death48::integer AS old_death48,v.old_death7::integer AS old_death7
FROM (/*__AMI_STEP_LOCAL_ROWS_0001__*/
) AS v(study_row_id,hospital_stay_id,source_unit_id,v26_t0_unit_min,source_group,old_death48,old_death7)
),
ami_step_e_keys AS (SELECT study_row_id, hospital_stay_id, source_unit_id, v26_t0_unit_min::numeric - 600 AS v26_t0_unit_min, source_group, old_death48, old_death7 FROM ami_step_e_keys_v26_anchor_original),
ami_step_e_base AS MATERIALIZED (
SELECT k.study_row_id,p.patientunitstayid AS source_unit_id,
 p.patienthealthsystemstayid AS hospital_stay_id,p.uniquepid AS patient_group_id,p.hospitalid,
 CASE WHEN BTRIM(p.age) ~ '^[0-9]+$' THEN BTRIM(p.age)::int WHEN BTRIM(p.age) ~ '^>\s*89$' THEN 90 END AS age,
 p.gender,
 p.unitdischargeoffset AS icu_out_offset_min,k.v26_t0_unit_min AS t0_unit_min,
 -p.hospitaladmitoffset+k.v26_t0_unit_min AS t0_hospital_min,
 -p.hospitaladmitoffset+p.unitdischargeoffset AS icu_exit_hospital_min,
 p.unitdischargeoffset/60.0 AS icu_los_hours,
 k.v26_t0_unit_min/60.0 AS icu_hours_at_t0,
 COALESCE(NULLIF(j->>'ward_destination',''),NULLIF(j->>'strict_ward_destination',''),p.unitdischargelocation) AS ward_destination,
 p.hospitaldischargeoffset,p.hospitaldischargestatus,
 k.source_group,k.old_death48,k.old_death7,
 j AS v26_original_json
FROM ami_step_e_keys k
LEFT JOIN public.ami_step_v26_eicu_30d_model v ON (to_jsonb(v)->>'study_row_id')=k.study_row_id::text
LEFT JOIN public.patient p ON p.patientunitstayid=k.source_unit_id AND p.patienthealthsystemstayid=k.hospital_stay_id
CROSS JOIN LATERAL (SELECT to_jsonb(v) AS j) s
), l AS MATERIALIZED (SELECT b.study_row_id,CASE WHEN LOWER(TRIM(x.labname))='creatinine' THEN 50912 ELSE 50971 END AS test,
  x.labresultoffset AS tm,x.labresultrevisedoffset AS avail,x.labid AS eventid,x.labresult::numeric AS val,(b.t0_unit_min-x.labresultoffset)::numeric/60 AS lag_h,
  x.labresultoffset>=b.t0_unit_min-1440 AS is24
  FROM ami_step_e_base b JOIN public.lab x ON x.patientunitstayid=b.source_unit_id AND x.labresultoffset>=b.t0_unit_min-10080 AND x.labresultoffset<b.t0_unit_min AND x.labresultrevisedoffset<=b.t0_unit_min
  WHERE (LOWER(TRIM(x.labname))='creatinine' AND x.labresult BETWEEN 0.1 AND 20) OR (LOWER(TRIM(x.labname))='potassium' AND x.labresult BETWEEN 1 AND 10)), recent AS (
 SELECT study_row_id,ROUND((ARRAY_AGG(val ORDER BY tm DESC,eventid DESC) FILTER(WHERE test=50912 AND is24))[1],3) AS crea24,
 ROUND((ARRAY_AGG(val ORDER BY tm DESC,eventid DESC) FILTER(WHERE test=51222 AND is24))[1],3) AS hemoglobin_last24h,
 ROUND((ARRAY_AGG(val ORDER BY tm DESC,eventid DESC) FILTER(WHERE test=50971 AND is24))[1],3) AS potassium_last24h FROM l GROUP BY study_row_id),
 latest AS (SELECT *,DENSE_RANK() OVER(PARTITION BY study_row_id ORDER BY tm DESC,avail DESC) AS rnk FROM l WHERE test=50912),
 fallback AS (SELECT study_row_id,CASE WHEN MIN(val)=MAX(val) THEN MIN(val) END AS val,MIN(ROUND(lag_h::numeric,2)) AS gap,COUNT(DISTINCT val)>1 AS conflict FROM latest WHERE rnk=1 GROUP BY study_row_id)
 SELECT b.study_row_id,r.hemoglobin_last24h,r.potassium_last24h,
 COALESCE(r.crea24,CASE WHEN f.gap<=72 THEN f.val END) AS creatinine_last72h,
 COALESCE(r.crea24 IS NULL AND f.gap<=72 AND f.conflict,FALSE) AS ambiguous_backfill
 FROM ami_step_e_base b LEFT JOIN recent r USING(study_row_id) LEFT JOIN fallback f USING(study_row_id);