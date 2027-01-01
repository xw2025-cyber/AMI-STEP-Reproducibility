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
), l AS MATERIALIZED (SELECT b.study_row_id,x.itemid AS test,x.charttime AS tm,x.storetime AS avail,x.labevent_id AS eventid,x.valuenum::numeric AS val,EXTRACT(EPOCH FROM (b.t0-x.charttime))/3600.0 AS lag_h,
  x.charttime>=b.t0-INTERVAL '24 hours' AS is24
  FROM ami_step_m_base b JOIN mimiciv_hosp.labevents x ON x.hadm_id=b.hadm_id AND x.charttime>=b.t0-INTERVAL '7 days' AND x.charttime<b.t0 AND x.storetime<=b.t0
  WHERE (x.itemid=50912 AND x.valuenum BETWEEN 0.1 AND 20) OR (x.itemid=51222 AND x.valuenum BETWEEN 2 AND 25) OR (x.itemid=50971 AND x.valuenum BETWEEN 1 AND 10)), recent AS (
 SELECT study_row_id,ROUND((ARRAY_AGG(val ORDER BY tm DESC,eventid DESC) FILTER(WHERE test=50912 AND is24))[1],3) AS crea24,
 ROUND((ARRAY_AGG(val ORDER BY tm DESC,eventid DESC) FILTER(WHERE test=51222 AND is24))[1],3) AS hemoglobin_last24h,
 ROUND((ARRAY_AGG(val ORDER BY tm DESC,eventid DESC) FILTER(WHERE test=50971 AND is24))[1],3) AS potassium_last24h FROM l GROUP BY study_row_id),
 latest AS (SELECT *,DENSE_RANK() OVER(PARTITION BY study_row_id ORDER BY tm DESC,avail DESC) AS rnk FROM l WHERE test=50912),
 fallback AS (SELECT study_row_id,CASE WHEN MIN(val)=MAX(val) THEN MIN(val) END AS val,MIN(ROUND(lag_h::numeric,2)) AS gap,COUNT(DISTINCT val)>1 AS conflict FROM latest WHERE rnk=1 GROUP BY study_row_id)
 SELECT b.study_row_id,r.hemoglobin_last24h,r.potassium_last24h,
 COALESCE(r.crea24,CASE WHEN f.gap<=72 THEN f.val END) AS creatinine_last72h,
 COALESCE(r.crea24 IS NULL AND f.gap<=72 AND f.conflict,FALSE) AS ambiguous_backfill
 FROM ami_step_m_base b LEFT JOIN recent r USING(study_row_id) LEFT JOIN fallback f USING(study_row_id);