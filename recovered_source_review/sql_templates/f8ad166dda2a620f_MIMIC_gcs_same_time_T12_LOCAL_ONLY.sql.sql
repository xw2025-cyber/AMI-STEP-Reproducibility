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
)
 , raw AS (SELECT c.study_row_id,ce.charttime,ce.itemid,ce.valuenum FROM ami_step_m_base c JOIN mimiciv_icu.chartevents ce ON ce.stay_id=c.stay_id AND ce.charttime>c.t0-interval '24 hours' AND ce.charttime<=c.t0 AND ce.storetime<=c.t0 WHERE (ce.itemid=220739 AND ce.valuenum BETWEEN 1 AND 4) OR (ce.itemid=223900 AND ce.valuenum BETWEEN 1 AND 5) OR (ce.itemid=223901 AND ce.valuenum BETWEEN 1 AND 6)), tp AS (SELECT study_row_id,charttime,sum(v) AS score FROM (SELECT study_row_id,charttime,itemid,min(valuenum) AS v FROM raw GROUP BY study_row_id,charttime,itemid HAVING count(DISTINCT valuenum)=1) x GROUP BY study_row_id,charttime HAVING count(*)=3), latest AS (SELECT DISTINCT ON(study_row_id) study_row_id,score FROM tp ORDER BY study_row_id,charttime DESC) SELECT * FROM latest;