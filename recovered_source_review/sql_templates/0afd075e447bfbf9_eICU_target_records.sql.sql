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
),
ami_step_e_units AS MATERIALIZED (
SELECT c.study_row_id,c.t0_hospital_min,p.patientunitstayid,
       -p.hospitaladmitoffset AS unit_start_hospital_min,
       (-p.hospitaladmitoffset+p.unitdischargeoffset) AS unit_exit_hospital_min
FROM ami_step_e_base c JOIN public.patient p ON p.patienthealthsystemstayid=c.hospital_stay_id
WHERE -p.hospitaladmitoffset<=c.t0_hospital_min
)
SELECT u.study_row_id,(u.patientunitstayid=b.source_unit_id) AS index_unit,
    'nursing' AS source,lower(trim(coalesce(n.nursingchartcelltypevallabel,'')||' '||coalesce(n.nursingchartcelltypevalname,''))) AS label,
    u.t0_hospital_min-u.unit_start_hospital_min-n.nursingchartoffset AS lag_min,
    u.t0_hospital_min-u.unit_start_hospital_min-n.nursingchartentryoffset AS avail_lag_min,
    CASE WHEN trim(n.nursingchartvalue) ~ '^[-+]?[0-9]+([.][0-9]+)?$' THEN trim(n.nursingchartvalue)::double precision END AS value
    FROM ami_step_e_units u JOIN ami_step_e_base b USING(study_row_id) JOIN public.nursecharting n ON n.patientunitstayid=u.patientunitstayid
    WHERE u.unit_start_hospital_min+n.nursingchartoffset BETWEEN u.t0_hospital_min-360 AND u.t0_hospital_min
    AND (lower(coalesce(n.nursingchartcelltypevallabel,'')||' '||coalesce(n.nursingchartcelltypevalname,'')) LIKE '%temperature%' OR lower(trim(n.nursingchartcelltypevalname)) IN ('temp','temp c','temp f'))
    UNION ALL
    SELECT u.study_row_id,(u.patientunitstayid=b.source_unit_id),'periodic','temperature c',
    u.t0_hospital_min-u.unit_start_hospital_min-v.observationoffset,NULL::numeric,v.temperature::double precision
    FROM ami_step_e_units u JOIN ami_step_e_base b USING(study_row_id) JOIN public.vitalperiodic v ON v.patientunitstayid=u.patientunitstayid
    WHERE u.unit_start_hospital_min+v.observationoffset BETWEEN u.t0_hospital_min-360 AND u.t0_hospital_min AND v.temperature IS NOT NULL;
COMMIT;
