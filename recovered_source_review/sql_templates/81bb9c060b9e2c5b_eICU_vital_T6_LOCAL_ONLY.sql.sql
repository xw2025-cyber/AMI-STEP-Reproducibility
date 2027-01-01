WITH ami_step_e_keys_v26_anchor_original AS MATERIALIZED (
SELECT v.study_row_id::bigint AS study_row_id,v.hospital_stay_id::bigint AS hospital_stay_id,v.source_unit_id::bigint AS source_unit_id,v.v26_t0_unit_min::integer AS v26_t0_unit_min,v.source_group::text AS source_group,v.old_death48::integer AS old_death48,v.old_death7::integer AS old_death7
FROM (/*__AMI_STEP_LOCAL_ROWS_0001__*/
) AS v(study_row_id,hospital_stay_id,source_unit_id,v26_t0_unit_min,source_group,old_death48,old_death7)
),
ami_step_e_keys AS (SELECT study_row_id, hospital_stay_id, source_unit_id, v26_t0_unit_min::numeric - 240 AS v26_t0_unit_min, source_group, old_death48, old_death7 FROM ami_step_e_keys_v26_anchor_original),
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
),
ami_step_e_vitals AS MATERIALIZED (
SELECT u.study_row_id,u.t0_hospital_min AS t0,u.unit_start_hospital_min+v.observationoffset AS charttime,
 CASE WHEN v.systemicmean BETWEEN 20 AND 220 THEN v.systemicmean::numeric END AS map,
 CASE WHEN v.heartrate BETWEEN 20 AND 250 THEN v.heartrate::numeric END AS heart_rate,
 CASE WHEN v.respiration BETWEEN 4 AND 65 THEN v.respiration::numeric END AS respiratory_rate,
 CASE WHEN v.sao2 BETWEEN 40 AND 100 THEN v.sao2::numeric END AS spo2,
 CASE WHEN v.systemicsystolic BETWEEN 30 AND 300 THEN v.systemicsystolic::numeric END AS sbp,
 CASE WHEN v.systemicdiastolic BETWEEN 15 AND 200 THEN v.systemicdiastolic::numeric END AS dbp,
 CASE WHEN v.temperature BETWEEN 30 AND 43 THEN v.temperature::numeric END AS temperature_c
FROM ami_step_e_units u JOIN public.vitalperiodic v ON v.patientunitstayid=u.patientunitstayid
WHERE u.unit_start_hospital_min+v.observationoffset>u.t0_hospital_min-360
 AND u.unit_start_hospital_min+v.observationoffset<=u.t0_hospital_min
UNION ALL
SELECT u.study_row_id,u.t0_hospital_min,u.unit_start_hospital_min+v.observationoffset,
 CASE WHEN v.noninvasivemean BETWEEN 20 AND 220 THEN v.noninvasivemean::numeric END,
 NULL::numeric,NULL::numeric,NULL::numeric,
 CASE WHEN v.noninvasivesystolic BETWEEN 30 AND 300 THEN v.noninvasivesystolic::numeric END,
 CASE WHEN v.noninvasivediastolic BETWEEN 15 AND 200 THEN v.noninvasivediastolic::numeric END,
 NULL::numeric
FROM ami_step_e_units u JOIN public.vitalaperiodic v ON v.patientunitstayid=u.patientunitstayid
WHERE u.unit_start_hospital_min+v.observationoffset>u.t0_hospital_min-360
 AND u.unit_start_hospital_min+v.observationoffset<=u.t0_hospital_min
),
ami_step_e_vital_wide AS MATERIALIZED (
SELECT study_row_id,MIN(map) AS map_min6h,AVG(map) AS map_mean6h,STDDEV_SAMP(map) AS map_sd6h,
 AVG(map) FILTER (WHERE charttime>t0-60) AS map_last1h,
 AVG(map) FILTER (WHERE charttime<=t0-300) AS map_first1h,
 AVG(map) FILTER (WHERE charttime>t0-60)-AVG(map) FILTER (WHERE charttime<=t0-300) AS map_delta6h,
 AVG(heart_rate) AS hr_mean6h,STDDEV_SAMP(heart_rate) AS hr_sd6h,
 AVG(respiratory_rate) AS rr_mean6h,MIN(spo2) AS spo2_min6h,
 MIN(sbp) AS sbp_min6h,MAX(sbp) AS sbp_max6h,MIN(dbp) AS dbp_min6h,
 AVG(temperature_c) AS temperature_mean6h,
 COUNT(map) AS map_n6h,COUNT(heart_rate) AS hr_n6h,COUNT(spo2) AS spo2_n6h
FROM ami_step_e_vitals GROUP BY study_row_id
)
SELECT * FROM ami_step_e_vital_wide;