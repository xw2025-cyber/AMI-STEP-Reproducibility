WITH ami_step_m_keys_v26_anchor_original AS MATERIALIZED (
SELECT v.study_row_id::bigint AS study_row_id,v.hadm_id::bigint AS hadm_id,v.stay_id::bigint AS stay_id,v.v26_t0_text::timestamp AS v26_t0,v.source_group::text AS source_group,v.old_death48::integer AS old_death48,v.old_death7::integer AS old_death7
FROM (/*__AMI_STEP_LOCAL_ROWS_0001__*/
) AS v(study_row_id,hadm_id,stay_id,v26_t0_text,source_group,old_death48,old_death7)
),
ami_step_m_keys AS (SELECT study_row_id, hadm_id, stay_id, v26_t0::timestamp - interval '10 hours' AS v26_t0, source_group, old_death48, old_death7 FROM ami_step_m_keys_v26_anchor_original),
ami_step_m_base AS MATERIALIZED (
SELECT k.study_row_id,k.hadm_id,k.stay_id,
       i.subject_id,i.intime AS icu_intime,i.outtime AS icu_outtime,
       k.v26_t0 AS t0,i.outtime-INTERVAL '2 hours' AS t0_reconstructed,
       EXTRACT(EPOCH FROM (i.outtime-i.intime))/3600.0 AS icu_los_hours,
       EXTRACT(EPOCH FROM (k.v26_t0-i.intime))/3600.0 AS icu_hours_at_t0,
       p.anchor_age+(EXTRACT(YEAR FROM i.intime)::int-p.anchor_year) AS age,
       p.gender,
       COALESCE(NULLIF(j->>'ward_destination',''),NULLIF(j->>'strict_ward_destination',''),NULLIF(j->>'strict_ward','')) AS ward_destination,
       a.admittime,a.dischtime,a.deathtime,a.hospital_expire_flag,
       k.source_group,k.old_death48,k.old_death7,
       j AS v26_original_json
FROM ami_step_m_keys k
LEFT JOIN public.ami_step_v26_mimic_30d_model v ON (to_jsonb(v)->>'study_row_id')=k.study_row_id::text
LEFT JOIN mimiciv_icu.icustays i ON i.stay_id=k.stay_id AND i.hadm_id=k.hadm_id
LEFT JOIN mimiciv_hosp.patients p ON p.subject_id=i.subject_id
LEFT JOIN mimiciv_hosp.admissions a ON a.hadm_id=k.hadm_id
CROSS JOIN LATERAL (SELECT to_jsonb(v) AS j) s
), gate_hour AS MATERIALIZED (SELECT b.study_row_id,FLOOR(EXTRACT(EPOCH FROM (b.t0-ce.charttime))/3600.0)::integer AS h,
  AVG(ce.valuenum) FILTER (WHERE ce.itemid IN (220052,225312) AND ce.valuenum BETWEEN 25 AND 220) AS map_inv,
  AVG(ce.valuenum) FILTER (WHERE ce.itemid=220181 AND ce.valuenum BETWEEN 25 AND 220) AS map_non,
  AVG(ce.valuenum) FILTER (WHERE ce.itemid=220045 AND ce.valuenum BETWEEN 30 AND 250) AS hr,
  AVG(ce.valuenum) FILTER (WHERE ce.itemid=220210 AND ce.valuenum BETWEEN 4 AND 80) AS rr,
  AVG(ce.valuenum) FILTER (WHERE ce.itemid=220277 AND ce.valuenum BETWEEN 40 AND 100) AS spo2
  FROM ami_step_m_base b JOIN mimiciv_icu.chartevents ce ON ce.stay_id=b.stay_id
  AND ce.charttime>=b.t0-INTERVAL '12 hours' AND ce.charttime<b.t0 AND ce.storetime<=b.t0
  AND ce.itemid IN (220052,225312,220181,220045,220210,220277,220050,220179)
  GROUP BY 1,2), gate_agg AS (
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
 FROM ami_step_m_base b LEFT JOIN gate_agg g USING(study_row_id);