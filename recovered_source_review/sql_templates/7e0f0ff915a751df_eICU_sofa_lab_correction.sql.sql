BEGIN READ ONLY;
SET LOCAL statement_timeout='900s';
SET LOCAL lock_timeout='15s';
SET LOCAL enable_nestloop=off;
WITH ami_step_e_keys AS MATERIALIZED (
SELECT v.study_row_id::bigint AS study_row_id,v.hospital_stay_id::bigint AS hospital_stay_id,v.source_unit_id::bigint AS source_unit_id,v.v26_t0_unit_min::integer AS v26_t0_unit_min,v.source_group::text AS source_group,v.old_death48::integer AS old_death48,v.old_death7::integer AS old_death7
FROM (/*__AMI_STEP_LOCAL_ROWS_0001__*/
) AS v(study_row_id,hospital_stay_id,source_unit_id,v26_t0_unit_min,source_group,old_death48,old_death7)
),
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
), l AS (SELECT b.study_row_id,lower(trim(x.labname)) AS label,x.labresult::numeric AS v,lower(regexp_replace(trim(coalesce(nullif(x.labmeasurenamesystem,''),x.labmeasurenameinterface,'')), '[[:space:]]','','g')) AS u,lower(regexp_replace(trim(coalesce(x.labmeasurenamesystem,'')), '[[:space:]]','','g')) AS sysu FROM ami_step_e_base b JOIN public.lab x ON x.patientunitstayid=b.source_unit_id AND x.labresultoffset>=GREATEST(0,b.t0_unit_min-1440) AND x.labresultoffset<b.t0_unit_min AND x.labresultrevisedoffset<=b.t0_unit_min WHERE lower(trim(x.labname)) ~ '^platelets?([[:space:]]|$)' OR lower(trim(x.labname)) IN ('total bilirubin','bilirubin total','creatinine')),
 agg AS (SELECT study_row_id,MIN(v) FILTER(WHERE label IN ('platelet','platelets') AND v BETWEEN 1 AND 1500 AND u IN ('k/ul','k/mcl','k/µl','10^3/ul','10^9/l','x10^3/ul','x10^9/l')) AS platelet_old,MIN(v) FILTER(WHERE label ~ '^platelets?([[:space:]]|$)' AND v BETWEEN 1 AND 1500) AS platelet_any_unit,MIN(v) FILTER(WHERE label ~ '^platelets?([[:space:]]|$)' AND v BETWEEN 1 AND 1500 AND sysu IN ('k/ul','k/mcl','k/µl','10^3/ul','10^9/l','x10^3/ul','x10^9/l')) AS platelet_system_unit,MAX(v) FILTER(WHERE label IN ('total bilirubin','bilirubin total') AND v BETWEEN 0.1 AND 60 AND u='mg/dl') AS bilirubin,MAX(v) FILTER(WHERE label='creatinine' AND v BETWEEN 0.1 AND 25 AND u='mg/dl') AS creatinine FROM l GROUP BY study_row_id) SELECT b.study_row_id,b.hospital_stay_id AS hid,b.source_unit_id AS uid,b.patient_group_id AS pid,(b.t0_unit_min=b.icu_out_offset_min-120) AS anchor_ok,b.icu_hours_at_t0,a.platelet_old,a.platelet_any_unit,a.platelet_system_unit,a.bilirubin,a.creatinine FROM ami_step_e_base b LEFT JOIN agg a USING(study_row_id);
COMMIT;
