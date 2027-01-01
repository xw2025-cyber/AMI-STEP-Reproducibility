BEGIN READ ONLY;
SET LOCAL statement_timeout='900s';
SET LOCAL lock_timeout='15s';
SET LOCAL enable_nestloop=off;
WITH ami_step_m_keys AS MATERIALIZED (
SELECT v.study_row_id::bigint AS study_row_id,v.hadm_id::bigint AS hadm_id,v.stay_id::bigint AS stay_id,v.v26_t0_text::timestamp AS v26_t0,v.source_group::text AS source_group,v.old_death48::integer AS old_death48,v.old_death7::integer AS old_death7
FROM (/*__AMI_STEP_LOCAL_ROWS_0001__*/
) AS v(study_row_id,hadm_id,stay_id,v26_t0_text,source_group,old_death48,old_death7)
),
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
), a AS (SELECT b.study_row_id,t.careunit,t.eventtype,t.outtime,DENSE_RANK() OVER(PARTITION BY b.study_row_id ORDER BY t.outtime DESC) AS rn FROM ami_step_m_base b JOIN mimiciv_icu.icustays i ON i.stay_id=b.stay_id AND i.hadm_id=b.hadm_id AND i.subject_id=b.subject_id JOIN mimiciv_hosp.transfers t ON t.hadm_id=b.hadm_id AND t.subject_id=b.subject_id AND t.intime<i.intime AND t.outtime BETWEEN i.intime-interval '6 hours' AND i.intime), r AS (SELECT study_row_id,CASE WHEN COUNT(DISTINCT coalesce(careunit,'')||'|'||coalesce(eventtype,''))=1 THEN MIN(coalesce(careunit,'')||'|'||coalesce(eventtype,'')) END AS source FROM a WHERE rn=1 GROUP BY study_row_id) SELECT b.study_row_id,r.source FROM ami_step_m_base b LEFT JOIN r USING(study_row_id);
COMMIT;
