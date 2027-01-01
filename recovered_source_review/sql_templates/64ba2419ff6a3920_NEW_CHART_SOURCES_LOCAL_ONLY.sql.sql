WITH frozen(row_no,unit_key,hospital_key,need_height,need_weight) AS (/*__AMI_STEP_LOCAL_ROWS_0001__*/
), z AS (
SELECT f.*,i.intime,i.outtime-interval '2 hours' AS t0
FROM frozen f JOIN mimiciv_icu.icustays i ON i.stay_id=f.unit_key AND i.hadm_id=f.hospital_key
), raw AS (
SELECT z.row_no,c.charttime,c.storetime,c.itemid,c.valuenum,
lower(trim(coalesce(c.valueuom,''))) AS u,
lower(trim(coalesce(di.unitname,''))) AS du,
c.charttime<z.intime AS preicu
FROM z JOIN mimiciv_icu.chartevents c
ON c.stay_id=z.unit_key AND c.hadm_id=z.hospital_key
AND c.charttime>=z.intime-interval '6 hours' AND c.charttime<=z.t0
AND c.storetime>=c.charttime AND c.storetime<=z.t0
JOIN mimiciv_icu.d_items di ON di.itemid=c.itemid
WHERE c.itemid IN (226707,226730,226512,224639,226531)
AND c.valuenum IS NOT NULL
AND ((z.need_height AND c.itemid IN (226707,226730))
OR (z.need_weight AND c.itemid IN (226512,224639,226531)))
AND (c.charttime<z.intime OR nullif(trim(c.valueuom),'') IS NULL OR c.itemid=226531)
), converted AS (
SELECT *,
CASE WHEN itemid=226707 AND (u IN ('inch','inches','in') OR (u='' AND du IN ('inch','inches','in'))) THEN valuenum*2.54
WHEN itemid=226730 AND (u IN ('cm','centimeter','centimeters') OR (u='' AND du IN ('cm','centimeter','centimeters'))) THEN valuenum END AS h,
CASE WHEN itemid IN (226512,224639) AND (u IN ('kg','kgs','kilogram','kilograms') OR (u='' AND du IN ('kg','kgs','kilogram','kilograms'))) THEN valuenum
WHEN itemid=226531 AND (u IN ('lb','lbs','lb.','lbs.','pound','pounds') OR (u='' AND du IN ('lb','lbs','lb.','lbs.','pound','pounds'))) THEN valuenum*0.45359237 END AS w,
CASE WHEN u='' THEN 'dictionary_unit_missing_row' WHEN itemid=226531 THEN 'admission_weight_lb' ELSE 'preICU_6h' END AS source
FROM raw
), ag AS (
SELECT row_no,
(array_agg(h ORDER BY charttime,storetime,itemid,h) FILTER(WHERE h>120 AND h<230))[1] AS height_candidate,
(array_agg(source ORDER BY charttime,storetime,itemid,h) FILTER(WHERE h>120 AND h<230))[1] AS height_source,
(array_agg(charttime ORDER BY charttime,storetime,itemid,h) FILTER(WHERE h>120 AND h<230))[1] AS height_charttime,
(array_agg(w ORDER BY CASE WHEN itemid IN (226512,226531) THEN 0 ELSE 1 END,charttime,storetime,itemid,w) FILTER(WHERE w BETWEEN 25 AND 350))[1] AS weight_candidate,
(array_agg(source ORDER BY CASE WHEN itemid IN (226512,226531) THEN 0 ELSE 1 END,charttime,storetime,itemid,w) FILTER(WHERE w BETWEEN 25 AND 350))[1] AS weight_source,
(array_agg(charttime ORDER BY CASE WHEN itemid IN (226512,226531) THEN 0 ELSE 1 END,charttime,storetime,itemid,w) FILTER(WHERE w BETWEEN 25 AND 350))[1] AS weight_charttime
FROM converted GROUP BY row_no
)
SELECT z.row_no,ag.height_candidate,ag.height_source,ag.height_charttime,ag.weight_candidate,ag.weight_source,ag.weight_charttime
FROM z LEFT JOIN ag USING(row_no) ORDER BY row_no
