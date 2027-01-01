-- Original source lines 4931 onward
-- Code review only; do not execute independently
DROP TABLE IF EXISTS pg_temp.ami_step_eicu_sofa_t0;
CREATE TEMP TABLE ami_step_eicu_sofa_t0 ON COMMIT PRESERVE ROWS AS
WITH anchor AS MATERIALIZED (
 SELECT f.study_row_id,f.index_unit_id,p.hospitalid,
        (p.unitdischargeoffset-120)::integer AS t0_min,
        f.index_out_hosp_min,
        (p.unitdischargeoffset-p.hospitaladmitoffset)::integer AS out_hosp_min
 FROM ami_step_frozen AS f
 JOIN public.patient AS p ON p.patientunitstayid=f.index_unit_id
),
lab_raw AS MATERIALIZED (
 SELECT a.study_row_id,l.labresultoffset AS obs_min,LOWER(BTRIM(COALESCE(l.labname,''))) AS name,
        LOWER(COALESCE(l.labmeasurenamesystem,l.labmeasurenameinterface,'')) AS unit,
        l.labtypeid,l.labresult::double precision AS val
 FROM anchor a
 JOIN public.lab l ON l.patientunitstayid=a.index_unit_id
 WHERE l.labresultoffset>a.t0_min-1440 AND l.labresultoffset<=a.t0_min
   AND l.labresultrevisedoffset<=a.t0_min AND l.labresult IS NOT NULL
 UNION ALL
 SELECT a.study_row_id,c.labotheroffset,LOWER(BTRIM(COALESCE(c.labothername,''))),''::text,-1,
 CASE WHEN BTRIM(c.labotherresult) ~ '^[-+]?[0-9]{1,6}([.][0-9]+)?$' THEN BTRIM(c.labotherresult)::double precision END
 FROM anchor a
 JOIN public.customlab c ON c.patientunitstayid=a.index_unit_id
 WHERE c.labotheroffset>a.t0_min-1440 AND c.labotheroffset<=a.t0_min
),
lab_class AS (
 SELECT study_row_id,obs_min,name,unit,labtypeid,
 CASE
  WHEN name ~ '^(platelets?|platelet count|plt|platelets?[[:space:]]*x[[:space:]]*1000)$' THEN 'platelets'
  WHEN name ~ '^(total bilirubin|bilirubin|bili total)$' THEN 'bilirubin'
  WHEN name ~ '^(creatinine|serum creatinine|creat)$' THEN 'creatinine'
  WHEN name ~ '^(pao2|po2|p[[:space:]]*o2|arterial po2|arterial pao2)$' AND labtypeid IN (7,-1) THEN 'pao2'
  WHEN name ~ '^(fio2|fi02|fraction inspired oxygen|fraction of inspired oxygen|fraction of inspired o2|inspired oxygen)$' THEN 'fio2'
 END AS metric,
 CASE
  WHEN name ~ '^(creatinine|serum creatinine|creat)$' AND unit ~ '(umol|µmol|μmol)' THEN val/88.4
  WHEN name ~ '^(total bilirubin|bilirubin|bili total)$' AND unit ~ '(umol|µmol|μmol)' THEN val/17.1
  ELSE val END AS value
 FROM lab_raw WHERE val IS NOT NULL
),
lab_valid AS (
 SELECT study_row_id,obs_min,metric,
 CASE WHEN metric='fio2' AND value BETWEEN 21 AND 100 THEN value/100.0 ELSE value END AS value
 FROM lab_class WHERE metric IS NOT NULL
),
lab_agg AS (
 SELECT study_row_id,
 MIN(value) FILTER(WHERE metric='platelets' AND value BETWEEN 1 AND 1500) AS platelets_min24,
 MAX(value) FILTER(WHERE metric='bilirubin' AND value BETWEEN 0.1 AND 60) AS bilirubin_max24,
 MAX(value) FILTER(WHERE metric='creatinine' AND value BETWEEN 0.1 AND 25) AS creatinine_max24,
 COUNT(*) FILTER(WHERE metric='pao2' AND value BETWEEN 20 AND 600) AS pao2_record_count
 FROM lab_valid GROUP BY study_row_id
),
fi0 AS MATERIALIZED (
 SELECT study_row_id,obs_min,value AS fio2,'lab'::text AS source
 FROM lab_valid WHERE metric='fio2' AND value BETWEEN 0.21 AND 1.0
 UNION ALL
 SELECT a.study_row_id,r.respchartoffset,
 CASE WHEN v.vtxt ~ '^([0-9]{1,3}([.][0-9]+)?|[.][0-9]+)$'
      THEN CASE WHEN v.vtxt::double precision BETWEEN 21 AND 100 THEN v.vtxt::double precision/100.0
                WHEN v.vtxt::double precision BETWEEN 0.21 AND 1.0 THEN v.vtxt::double precision END END,
 'respiratoryCharting'::text
 FROM anchor a
 JOIN public.respiratorycharting r ON r.patientunitstayid=a.index_unit_id
 CROSS JOIN LATERAL (SELECT regexp_replace(BTRIM(COALESCE(r.respchartvalue,'')), '[[:space:]%]', '', 'g') AS vtxt) v
 WHERE r.respchartoffset>a.t0_min-1440 AND r.respchartoffset<=a.t0_min
   AND r.respchartentryoffset<=a.t0_min
   AND LOWER(COALESCE(r.respchartvaluelabel,'')) ~ '(fio2|fi02|inspired oxygen|oxygen concentration)'
 UNION ALL
 SELECT a.study_row_id,n.nursingchartoffset,
 CASE WHEN v.vtxt ~ '^([0-9]{1,3}([.][0-9]+)?|[.][0-9]+)$'
      THEN CASE WHEN v.vtxt::double precision BETWEEN 21 AND 100 THEN v.vtxt::double precision/100.0
                WHEN v.vtxt::double precision BETWEEN 0.21 AND 1.0 THEN v.vtxt::double precision END END,
 'nurseCharting'::text
 FROM anchor a
 JOIN public.nursecharting n ON n.patientunitstayid=a.index_unit_id
 CROSS JOIN LATERAL (SELECT regexp_replace(BTRIM(COALESCE(n.nursingchartvalue,'')), '[[:space:]%]', '', 'g') AS vtxt) v
 WHERE n.nursingchartoffset>a.t0_min-1440 AND n.nursingchartoffset<=a.t0_min
   AND n.nursingchartentryoffset<=a.t0_min
   AND LOWER(COALESCE(n.nursingchartcelltypevallabel,'')||' '||COALESCE(n.nursingchartcelltypevalname,''))
       ~ '(fio2|fi02|fraction.{0,20}inspir|inspired oxygen|oxygen concentration)'
),
fi AS MATERIALIZED (
 SELECT DISTINCT study_row_id,obs_min,fio2,source FROM fi0 WHERE fio2 BETWEEN 0.21 AND 1.00
),
fi_agg AS (
 SELECT study_row_id, COUNT(*)::integer AS fio2_obs_count24,
        COUNT(*) FILTER(WHERE source='nurseCharting')::integer AS fio2_from_nurse_count24,
        COUNT(*) FILTER(WHERE source='respiratoryCharting')::integer AS fio2_from_resp_count24,
        COUNT(*) FILTER(WHERE source='lab')::integer AS fio2_from_lab_count24
 FROM fi GROUP BY study_row_id
),
paired_pao2 AS (
 SELECT p.study_row_id,p.obs_min AS pao2_offset,p.value AS pao2,o.obs_min AS fio2_offset,o.fio2,o.source AS fio2_source,
        ABS(p.obs_min-o.obs_min) AS pair_offset_minutes,
        p.value/o.fio2 AS pf_ratio
 FROM lab_valid p JOIN fi o ON p.study_row_id=o.study_row_id
 WHERE p.metric='pao2' AND p.value BETWEEN 20 AND 600 AND ABS(p.obs_min-o.obs_min)<=360
),
pf_selected AS (
 SELECT DISTINCT ON (study_row_id) study_row_id,pao2_offset,pao2,fio2_offset,fio2,fio2_source,pair_offset_minutes,pf_ratio
 FROM paired_pao2 WHERE pf_ratio BETWEEN 20 AND 1000 AND pair_offset_minutes<=120
 ORDER BY study_row_id,pf_ratio ASC,pair_offset_minutes ASC
),
pf_selected_6h AS (
 SELECT DISTINCT ON (study_row_id) study_row_id,
        pf_ratio AS pf_ratio_6h, pair_offset_minutes AS pair_offset_minutes_6h,
        fio2_source AS fio2_source_6h
 FROM paired_pao2 WHERE pf_ratio BETWEEN 20 AND 1000
 ORDER BY study_row_id,pf_ratio ASC,pair_offset_minutes ASC
),
vent AS (
 SELECT a.study_row_id,COUNT(*) AS ventilation_chart_evidence_24h
 FROM anchor a JOIN public.respiratorycharting r ON r.patientunitstayid=a.index_unit_id
 WHERE r.respchartoffset>a.t0_min-1440 AND r.respchartoffset<=a.t0_min
  AND r.respchartentryoffset<=a.t0_min
  AND (r.respchartvaluelabel ~* '(peep|tidal volume|ventilator mode|vent mode|minute ventilation|set tidal|ventilator rate)')
 GROUP BY a.study_row_id
),
vent_care AS (
 SELECT a.study_row_id, COUNT(*)::integer AS airway_evidence_24h
 FROM anchor a
 JOIN public.respiratorycare c ON c.patientunitstayid=a.index_unit_id
 WHERE c.respcarestatusoffset>a.t0_min-1440 AND c.respcarestatusoffset<=a.t0_min
   AND COALESCE(c.airwaytype,'') ~* '(oral ett|nasal ett|tracheostomy)'
 GROUP BY a.study_row_id
),
nurse_raw AS MATERIALIZED (
 SELECT a.study_row_id,n.nursingchartoffset AS obs_min,
 LOWER(COALESCE(n.nursingchartcelltypevallabel,'')||' '||COALESCE(n.nursingchartcelltypevalname,'')) AS labelling,
 CASE WHEN BTRIM(n.nursingchartvalue) ~ '^[-+]?[0-9]{1,3}([.][0-9]+)?$' THEN BTRIM(n.nursingchartvalue)::double precision END AS val
 FROM anchor a JOIN public.nursecharting n ON n.patientunitstayid=a.index_unit_id
 WHERE n.nursingchartoffset>a.t0_min-1440 AND n.nursingchartoffset<=a.t0_min
  AND n.nursingchartentryoffset<=a.t0_min
  AND (n.nursingchartcelltypevallabel ~* '(glasgow|gcs|mean arterial|map|blood pressure)'
       OR n.nursingchartcelltypevalname ~* '(glasgow|gcs|mean arterial|map)')
),
gcs_parts AS (
 SELECT study_row_id,obs_min,
 MAX(val) FILTER(WHERE labelling ~* '(eye|eyes)' AND val BETWEEN 1 AND 4) AS eyes,
 MAX(val) FILTER(WHERE labelling ~* 'verbal' AND val BETWEEN 1 AND 5) AS verbal,
 MAX(val) FILTER(WHERE labelling ~* 'motor' AND val BETWEEN 1 AND 6) AS motor
 FROM nurse_raw WHERE labelling ~* '(glasgow|gcs)' GROUP BY study_row_id,obs_min
),
gcs_candidates AS (
 SELECT study_row_id,obs_min,val AS gcs FROM nurse_raw
 WHERE labelling ~* '(glasgow|gcs)' AND labelling !~* '(eye|verbal|motor)' AND val BETWEEN 3 AND 15
 UNION ALL
 SELECT study_row_id,obs_min,eyes+verbal+motor FROM gcs_parts
 WHERE eyes IS NOT NULL AND verbal IS NOT NULL AND motor IS NOT NULL
),
pe_raw AS (
 SELECT a.study_row_id,x.physicalexamoffset AS obs_min,LOWER(COALESCE(x.physicalexampath,'')) AS path,
 CASE WHEN BTRIM(COALESCE(x.physicalexamvalue,'')) ~ '^[-+]?[0-9]{1,3}([.][0-9]+)?$'
 THEN BTRIM(x.physicalexamvalue)::double precision
 WHEN BTRIM(COALESCE(x.physicalexamtext,'')) ~ '^[-+]?[0-9]{1,3}([.][0-9]+)?$'
 THEN BTRIM(x.physicalexamtext)::double precision END AS val
 FROM anchor a JOIN public.physicalexam x ON x.patientunitstayid=a.index_unit_id
 WHERE x.physicalexamoffset>a.t0_min-1440 AND x.physicalexamoffset<=a.t0_min
   AND x.physicalexampath ~* '(glasgow|gcs|map current)'
),
gcs24 AS (
 SELECT study_row_id,MIN(gcs) AS worst_gcs24 FROM (
   SELECT study_row_id,gcs FROM gcs_candidates
   UNION ALL
   SELECT study_row_id,val FROM pe_raw WHERE path ~* '(glasgow|gcs)' AND path !~* '(eye|motor|verbal)' AND val BETWEEN 3 AND 15
 ) x GROUP BY study_row_id
),
map_raw AS (
 SELECT a.study_row_id,v.observationoffset AS obs_min,v.systemicmean::double precision AS map
 FROM anchor a JOIN public.vitalperiodic v ON v.patientunitstayid=a.index_unit_id
 WHERE v.observationoffset>a.t0_min-1440 AND v.observationoffset<=a.t0_min
 UNION ALL
 SELECT a.study_row_id,v.observationoffset,v.noninvasivemean::double precision
 FROM anchor a JOIN public.vitalaperiodic v ON v.patientunitstayid=a.index_unit_id
 WHERE v.observationoffset>a.t0_min-1440 AND v.observationoffset<=a.t0_min
 UNION ALL
 SELECT study_row_id,obs_min,val FROM nurse_raw
 WHERE labelling ~* '(mean arterial|[^a-z]map[^a-z])'
 UNION ALL
 SELECT study_row_id,obs_min,val FROM pe_raw WHERE path ~* 'map current'
),
map24 AS (SELECT study_row_id,MIN(map) FILTER(WHERE map BETWEEN 20 AND 200) AS min_map24
 FROM map_raw GROUP BY study_row_id),
pressor_raw AS MATERIALIZED (
 SELECT a.study_row_id,i.infusionoffset AS obs_min,LOWER(i.drugname) AS drug_name,
 CASE WHEN BTRIM(i.drugrate) ~ '^[-+]?[0-9]{1,6}([.][0-9]+)?$' THEN BTRIM(i.drugrate)::double precision END AS rate_value,
 CASE WHEN BTRIM(i.patientweight) ~ '^[0-9]{1,3}([.][0-9]+)?$' THEN BTRIM(i.patientweight)::double precision END AS weight_kg
 FROM anchor a JOIN public.infusiondrug i ON i.patientunitstayid=a.index_unit_id
 WHERE i.infusionoffset>a.t0_min-1440 AND i.infusionoffset<=a.t0_min
   AND i.drugname ~* '(norepinephrine|noradrenaline|levophed|epinephrine|adrenaline|adrenalin|dopamine|dobutamine|vasopressin|phenylephrine)'
),
pressor_norm AS (
 SELECT study_row_id,obs_min,drug_name,
 CASE WHEN drug_name ~ '(norepinephrine|noradrenaline|levophed)' THEN 'norepinephrine'
      WHEN drug_name ~ '(epinephrine|adrenaline|adrenalin)' THEN 'epinephrine'
      WHEN drug_name ~ 'dopamine' THEN 'dopamine'
      WHEN drug_name ~ 'dobutamine' THEN 'dobutamine'
      ELSE 'other_vaso' END AS drug,
 CASE WHEN rate_value IS NOT NULL AND rate_value>=0 AND drug_name ~ '(mcg/kg/min|mcg/kg/minute)' THEN rate_value
      WHEN rate_value IS NOT NULL AND rate_value>=0 AND drug_name ~ 'mg/kg/min' THEN rate_value*1000.0
      WHEN rate_value IS NOT NULL AND rate_value>=0 AND drug_name ~ '(mcg/min|mcg/minute)' AND weight_kg BETWEEN 30 AND 300
      THEN rate_value/weight_kg
      WHEN rate_value IS NOT NULL AND rate_value>=0 AND drug_name ~ 'mg/min' AND weight_kg BETWEEN 30 AND 300
      THEN rate_value*1000.0/weight_kg
      ELSE NULL END AS dose_mcg_kg_min,
 rate_value
 FROM pressor_raw
),
press AS (
 SELECT study_row_id,
 MAX(dose_mcg_kg_min) FILTER(WHERE drug='norepinephrine') AS norepinephrine_max_mcg_kg_min,
 MAX(dose_mcg_kg_min) FILTER(WHERE drug='epinephrine') AS epinephrine_max_mcg_kg_min,
 MAX(dose_mcg_kg_min) FILTER(WHERE drug='dopamine') AS dopamine_max_mcg_kg_min,
 MAX(dose_mcg_kg_min) FILTER(WHERE drug='dobutamine') AS dobutamine_max_mcg_kg_min,
 COUNT(*) FILTER(WHERE rate_value>0 AND dose_mcg_kg_min IS NULL AND drug<>'other_vaso') AS unconvertible_vaso_records,
 COUNT(*) FILTER(WHERE rate_value>0) AS positive_vaso_records
 FROM pressor_norm GROUP BY study_row_id
),
urine AS (
 SELECT a.study_row_id,SUM(i.cellvaluenumeric::double precision) AS urine_documented_sum24_ml,
 COUNT(*) AS urine_records24,MIN(i.intakeoutputoffset) AS first_urine_offset,MAX(i.intakeoutputoffset) AS last_urine_offset
 FROM anchor a JOIN public.intakeoutput i ON i.patientunitstayid=a.index_unit_id
 WHERE i.intakeoutputoffset>a.t0_min-1440 AND i.intakeoutputoffset<=a.t0_min
  AND i.intakeoutputentryoffset<=a.t0_min
  AND (COALESCE(i.cellpath,'')||' '||COALESCE(i.celllabel,'')) ~* '(urine|foley|void)'
  AND i.cellvaluenumeric BETWEEN 0 AND 2000
 GROUP BY a.study_row_id
),
joined AS (
 SELECT a.*,l.platelets_min24,l.bilirubin_max24,l.creatinine_max24,l.pao2_record_count,
 p.pao2,p.fio2,p.pf_ratio,p.pao2_offset,p.fio2_offset,p.pair_offset_minutes,p.fio2_source,
 p6.pf_ratio_6h,p6.fio2_source_6h,p6.pair_offset_minutes_6h,
 COALESCE(fa.fio2_obs_count24,0) AS fio2_obs_count24,
 COALESCE(fa.fio2_from_nurse_count24,0) AS fio2_from_nurse_count24,
 COALESCE(fa.fio2_from_resp_count24,0) AS fio2_from_resp_count24,
 COALESCE(fa.fio2_from_lab_count24,0) AS fio2_from_lab_count24,
 COALESCE(v.ventilation_chart_evidence_24h,0)+COALESCE(vc.airway_evidence_24h,0)
 AS ventilation_chart_evidence_24h,
 COALESCE(vc.airway_evidence_24h,0) AS airway_evidence_24h,
 g.worst_gcs24,m.min_map24,
 pr.norepinephrine_max_mcg_kg_min,pr.epinephrine_max_mcg_kg_min,
 pr.dopamine_max_mcg_kg_min,pr.dobutamine_max_mcg_kg_min,
 COALESCE(pr.unconvertible_vaso_records,0) AS unconvertible_vaso_records,
 COALESCE(pr.positive_vaso_records,0) AS positive_vaso_records,
 u.urine_documented_sum24_ml,u.urine_records24,u.first_urine_offset,u.last_urine_offset
 FROM anchor a LEFT JOIN lab_agg l USING(study_row_id)
 LEFT JOIN pf_selected p USING(study_row_id)
 LEFT JOIN pf_selected_6h p6 USING(study_row_id)
 LEFT JOIN fi_agg fa USING(study_row_id)
 LEFT JOIN vent v USING(study_row_id)
 LEFT JOIN vent_care vc USING(study_row_id)
 LEFT JOIN gcs24 g USING(study_row_id)
 LEFT JOIN map24 m USING(study_row_id)
 LEFT JOIN press pr USING(study_row_id)
 LEFT JOIN urine u USING(study_row_id)
),
score AS (
 SELECT j.*,
 CASE WHEN pf_ratio IS NULL THEN NULL
      WHEN pf_ratio<100 AND ventilation_chart_evidence_24h>0 THEN 4
      WHEN pf_ratio<200 AND ventilation_chart_evidence_24h>0 THEN 3
      WHEN pf_ratio<300 THEN 2 WHEN pf_ratio<400 THEN 1 ELSE 0 END AS sofa_respiration_t0,
 CASE WHEN pf_ratio_6h IS NULL THEN NULL
      WHEN pf_ratio_6h<100 AND ventilation_chart_evidence_24h>0 THEN 4
      WHEN pf_ratio_6h<200 AND ventilation_chart_evidence_24h>0 THEN 3
      WHEN pf_ratio_6h<300 THEN 2 WHEN pf_ratio_6h<400 THEN 1 ELSE 0 END AS sofa_respiration_t0_6h_sensitivity,
 CASE WHEN platelets_min24 IS NULL THEN NULL WHEN platelets_min24<20 THEN 4
      WHEN platelets_min24<50 THEN 3 WHEN platelets_min24<100 THEN 2
      WHEN platelets_min24<150 THEN 1 ELSE 0 END AS sofa_coagulation_t0,
 CASE WHEN bilirubin_max24 IS NULL THEN NULL WHEN bilirubin_max24>=12 THEN 4
      WHEN bilirubin_max24>=6 THEN 3 WHEN bilirubin_max24>=2 THEN 2
      WHEN bilirubin_max24>=1.2 THEN 1 ELSE 0 END AS sofa_liver_t0,
 CASE WHEN min_map24 IS NULL AND positive_vaso_records=0 THEN NULL
      WHEN GREATEST(COALESCE(norepinephrine_max_mcg_kg_min,0),COALESCE(epinephrine_max_mcg_kg_min,0))>0.1
           OR COALESCE(dopamine_max_mcg_kg_min,0)>15 THEN 4
      WHEN GREATEST(COALESCE(norepinephrine_max_mcg_kg_min,0),COALESCE(epinephrine_max_mcg_kg_min,0))>0
           OR COALESCE(dopamine_max_mcg_kg_min,0)>5 THEN 3
      WHEN COALESCE(dopamine_max_mcg_kg_min,0)>0 OR COALESCE(dobutamine_max_mcg_kg_min,0)>0 THEN 2
      WHEN min_map24<70 THEN 1 ELSE 0 END AS sofa_cardiovascular_t0,
 CASE WHEN worst_gcs24 IS NULL THEN NULL WHEN worst_gcs24<6 THEN 4
      WHEN worst_gcs24<10 THEN 3 WHEN worst_gcs24<13 THEN 2
      WHEN worst_gcs24<15 THEN 1 ELSE 0 END AS sofa_cns_t0,
 CASE WHEN creatinine_max24 IS NULL THEN NULL WHEN creatinine_max24>=5 THEN 4
      WHEN creatinine_max24>=3.5 THEN 3 WHEN creatinine_max24>=2 THEN 2
      WHEN creatinine_max24>=1.2 THEN 1 ELSE 0 END AS sofa_renal_creatinine_only_t0
 FROM joined j
),
final_calc AS (
 SELECT s.*,
 ((sofa_respiration_t0 IS NOT NULL)::int+(sofa_coagulation_t0 IS NOT NULL)::int+
  (sofa_liver_t0 IS NOT NULL)::int+(sofa_cardiovascular_t0 IS NOT NULL)::int+
  (sofa_cns_t0 IS NOT NULL)::int+(sofa_renal_creatinine_only_t0 IS NOT NULL)::int) AS observed_component_count,
 COALESCE(sofa_respiration_t0,0)+COALESCE(sofa_coagulation_t0,0)+COALESCE(sofa_liver_t0,0)+
 COALESCE(sofa_cardiovascular_t0,0)+COALESCE(sofa_cns_t0,0)+COALESCE(sofa_renal_creatinine_only_t0,0)
 AS sofa_zero_filled_sensitivity,
 COALESCE(sofa_respiration_t0_6h_sensitivity,0)+COALESCE(sofa_coagulation_t0,0)+COALESCE(sofa_liver_t0,0)+
 COALESCE(sofa_cardiovascular_t0,0)+COALESCE(sofa_cns_t0,0)+COALESCE(sofa_renal_creatinine_only_t0,0)
 AS sofa_zero_filled_6h_sensitivity,
 CASE WHEN sofa_respiration_t0 IS NOT NULL AND sofa_coagulation_t0 IS NOT NULL
 AND sofa_liver_t0 IS NOT NULL AND sofa_cardiovascular_t0 IS NOT NULL
 AND sofa_cns_t0 IS NOT NULL AND sofa_renal_creatinine_only_t0 IS NOT NULL
 AND unconvertible_vaso_records=0 AND (pf_ratio>=200 OR ventilation_chart_evidence_24h>0)
 THEN (sofa_respiration_t0+sofa_coagulation_t0+sofa_liver_t0+
       sofa_cardiovascular_t0+sofa_cns_t0+sofa_renal_creatinine_only_t0)::integer
 ELSE NULL END AS sofa_observed_complete6_operational
 FROM score s
)
SELECT study_row_id,index_unit_id,hospitalid,t0_min,out_hosp_min,index_out_hosp_min,
       out_hosp_min-index_out_hosp_min AS frozen_anchor_diff_minutes,
       sofa_respiration_t0,sofa_coagulation_t0,sofa_liver_t0,sofa_cardiovascular_t0,
       sofa_cns_t0,sofa_renal_creatinine_only_t0,
       observed_component_count,sofa_observed_complete6_operational,sofa_zero_filled_sensitivity,
       sofa_respiration_t0_6h_sensitivity,sofa_zero_filled_6h_sensitivity,
       pf_ratio,pao2,fio2,pao2_offset,fio2_offset,pair_offset_minutes,fio2_source,
       pf_ratio_6h,fio2_source_6h,pair_offset_minutes_6h,
       fio2_obs_count24,fio2_from_nurse_count24,fio2_from_resp_count24,fio2_from_lab_count24,
       ventilation_chart_evidence_24h,airway_evidence_24h,pao2_record_count,platelets_min24,bilirubin_max24,
       creatinine_max24,worst_gcs24,min_map24,
       norepinephrine_max_mcg_kg_min,epinephrine_max_mcg_kg_min,dopamine_max_mcg_kg_min,
       dobutamine_max_mcg_kg_min,unconvertible_vaso_records,positive_vaso_records,
       urine_documented_sum24_ml,urine_records24,first_urine_offset,last_urine_offset,
       CASE WHEN observed_component_count=6 AND unconvertible_vaso_records=0
        AND (pf_ratio>=200 OR ventilation_chart_evidence_24h>0)
        THEN 'SIX_OBSERVED_OPERATIONAL_COMPONENTS'
        WHEN observed_component_count>=4 THEN 'FOUR_OR_FIVE_COMPONENTS_NOT_FULL_SOFA'
        ELSE 'INSUFFICIENT_COMPONENTS' END AS sofa_quality_flag,
       'eICU T0前24h；原始PaO2-FiO2配对<=120分钟；6小时配对单独作敏感性；肾分项仅肌酐；尿量另列'::text AS method_scope
FROM final_calc;
DO $$ BEGIN
 IF (SELECT COUNT(*) FROM ami_step_eicu_sofa_t0)<>4923
 OR EXISTS (SELECT 1 FROM ami_step_eicu_sofa_t0 GROUP BY study_row_id HAVING COUNT(*)<>1)
 THEN RAISE EXCEPTION 'eICU T0 SOFA output mismatch'; END IF;
END $$;
SELECT * FROM ami_step_eicu_sofa_t0 ORDER BY study_row_id;
