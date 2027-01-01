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
), gate_hour AS MATERIALIZED (SELECT study_row_id,h,AVG(map_inv) FILTER (WHERE map_inv BETWEEN 25 AND 220) AS map_inv,
  AVG(map_non) FILTER (WHERE map_non BETWEEN 25 AND 220) AS map_non,
  AVG(hr) FILTER (WHERE hr BETWEEN 30 AND 250) AS hr,AVG(rr) FILTER (WHERE rr BETWEEN 4 AND 80) AS rr,
  AVG(spo2) FILTER (WHERE spo2 BETWEEN 40 AND 100) AS spo2
  FROM (SELECT b.study_row_id,FLOOR((b.t0_unit_min-v.observationoffset)/60.0)::integer AS h,
  v.systemicmean::numeric AS map_inv,NULL::numeric AS map_non,v.heartrate::numeric AS hr,v.respiration::numeric AS rr,v.sao2::numeric AS spo2
  FROM ami_step_e_base b JOIN public.vitalperiodic v ON v.patientunitstayid=b.source_unit_id
  AND v.observationoffset>=b.t0_unit_min-720 AND v.observationoffset<b.t0_unit_min
  UNION ALL SELECT b.study_row_id,FLOOR((b.t0_unit_min-v.observationoffset)/60.0)::integer,NULL::numeric,v.noninvasivemean::numeric,NULL::numeric,NULL::numeric,NULL::numeric
  FROM ami_step_e_base b JOIN public.vitalaperiodic v ON v.patientunitstayid=b.source_unit_id
  AND v.observationoffset>=b.t0_unit_min-720 AND v.observationoffset<b.t0_unit_min) x GROUP BY 1,2), gate_agg AS (
 SELECT study_row_id,
 ROUND(MIN(COALESCE(map_inv,map_non)) FILTER(WHERE h BETWEEN 0 AND 5)::numeric,2) AS map_min6_hourly,
 ROUND(AVG(COALESCE(map_inv,map_non)) FILTER(WHERE h BETWEEN 0 AND 5)::numeric,2) AS map_mean_recent,
 ROUND(AVG(COALESCE(map_inv,map_non)) FILTER(WHERE h BETWEEN 6 AND 11)::numeric,2) AS map_mean_prev,
 ROUND(AVG(hr) FILTER(WHERE h BETWEEN 0 AND 5)::numeric,2) AS hr_mean6_hourly,
 ROUND(AVG(rr) FILTER(WHERE h BETWEEN 0 AND 5)::numeric,2) AS rr_mean6_hourly,
 ROUND(MIN(spo2) FILTER(WHERE h BETWEEN 0 AND 5)::numeric,2) AS spo2_min6_hourly
 FROM gate_hour GROUP BY study_row_id)
 SELECT b.study_row_id,g.map_min6_hourly,g.hr_mean6_hourly,g.rr_mean6_hourly,g.spo2_min6_hourly,
 ROUND(g.map_mean_recent-g.map_mean_prev,2) AS map_delta6_hourly,g.map_mean_recent,g.map_mean_prev
 FROM ami_step_e_base b LEFT JOIN gate_agg g USING(study_row_id);