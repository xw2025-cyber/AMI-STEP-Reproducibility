ROLLBACK;
BEGIN;
DO $$ BEGIN
 IF to_regclass('public.ami_step_v2_mimic_gateb_features') IS NULL
 OR to_regclass('public.ami_step_v2_mimic_cohort') IS NULL
 OR to_regclass('public.ami_step_v7_mimic_final') IS NULL
 OR to_regclass('mimiciv_hosp.labevents') IS NULL
 THEN RAISE EXCEPTION 'AMI-STEP MIMIC冻结队列或肌酐原始表不存在'; END IF;
END $$;
DROP TABLE IF EXISTS public.ami_step_v17_mimic_creatinine_summary;
DROP TABLE IF EXISTS public.ami_step_v17_mimic_creatinine_features;
CREATE TABLE public.ami_step_v17_mimic_creatinine_features AS
WITH idx AS (
 SELECT ROW_NUMBER() OVER (ORDER BY f.stay_id)::integer AS study_row_id,
 f.stay_id, f.hadm_id, f.t0, f.creatinine_last24h AS creatinine_original24h,
 c.outtime, c.deathtime, c.hospital_expire_flag
 FROM public.ami_step_v2_mimic_gateb_features f
 JOIN public.ami_step_v2_mimic_cohort c ON c.stay_id=f.stay_id
), locked AS (
 SELECT i.*,v.death_48h::integer AS death48,
 CASE WHEN i.hospital_expire_flag=1 AND i.deathtime>i.outtime
 AND i.deathtime<=i.outtime+INTERVAL '7 days' THEN 1 ELSE 0 END::integer AS death7d
 FROM idx i
 JOIN public.ami_step_v7_mimic_final v ON v.study_row_id=i.study_row_id AND v.strict_ward IS TRUE
), extracted AS (
 SELECT k.*,l.charttime AS last_creat_charttime,l.storetime AS last_creat_storetime,
 l.creat AS last_available_creat,
 ROUND((EXTRACT(EPOCH FROM (k.t0-l.charttime))/3600)::numeric,2) AS last_creat_gap_hours
 FROM locked k
 LEFT JOIN LATERAL (
 SELECT x.charttime,x.storetime,x.valuenum::numeric AS creat
 FROM mimiciv_hosp.labevents x
 WHERE x.hadm_id=k.hadm_id AND x.itemid=50912
 AND x.charttime>=k.t0-INTERVAL '7 days' AND x.charttime<k.t0
 AND x.storetime<=k.t0 AND x.valuenum BETWEEN 0.1 AND 20
 ORDER BY x.charttime DESC,x.storetime DESC
 LIMIT 1
 ) l ON TRUE
)
SELECT study_row_id,stay_id,hadm_id,t0,death48,death7d,
 creatinine_original24h,
 last_available_creat,last_creat_charttime,last_creat_storetime,last_creat_gap_hours,
 COALESCE(creatinine_original24h,
 CASE WHEN last_creat_gap_hours<=72 THEN last_available_creat ELSE NULL::numeric END) AS creatinine_last72h,
 COALESCE(creatinine_original24h,last_available_creat) AS creatinine_last7d,
 CASE WHEN creatinine_original24h IS NOT NULL THEN '原24h已有值'
 WHEN last_available_creat IS NULL THEN '7天内无可用值'
 WHEN last_creat_gap_hours<24 THEN '原24h缺失但源表有可用值'
 WHEN last_creat_gap_hours<48 THEN '补24至48h'
 WHEN last_creat_gap_hours<=72 THEN '补48至72h'
 ELSE '仅7天敏感性可补' END AS 回填来源
FROM extracted;
CREATE TABLE public.ami_step_v17_mimic_creatinine_summary AS
SELECT 'MIMIC-IV'::text AS 数据库,回填来源,
 COUNT(*)::bigint AS 住院数,
 COUNT(*) FILTER (WHERE death48=1)::bigint AS "48小时死亡数",
 ROUND(100.0*AVG(death48::numeric),3) AS "48小时死亡率百分比",
 COUNT(*) FILTER (WHERE death7d=1)::bigint AS "7天死亡数",
 ROUND(100.0*AVG(death7d::numeric),3) AS "7天死亡率百分比",
 COUNT(*) FILTER (WHERE creatinine_original24h IS NULL)::bigint AS 原24h缺失数,
 COUNT(*) FILTER (WHERE creatinine_last72h IS NOT NULL)::bigint AS "72h方案有值数",
 COUNT(*) FILTER (WHERE creatinine_last7d IS NOT NULL)::bigint AS "7天方案有值数"
FROM public.ami_step_v17_mimic_creatinine_features
GROUP BY 回填来源;
DO $$ DECLARE n bigint; d48 bigint; d7 bigint; oldmiss bigint; BEGIN
 SELECT COUNT(*),SUM(death48),SUM(death7d),COUNT(*) FILTER (WHERE creatinine_original24h IS NULL)
 INTO n,d48,d7,oldmiss FROM public.ami_step_v17_mimic_creatinine_features;
 IF n<>5057 OR d48<>56 OR d7<>132 OR oldmiss<>98 THEN
 RAISE EXCEPTION '冻结队列核验不通过: N=%,48h=%,7d=%,24h肌酐缺失=%',n,d48,d7,oldmiss;
 END IF;
END $$;
COMMIT;
SELECT * FROM public.ami_step_v17_mimic_creatinine_summary ORDER BY 回填来源;
SELECT COUNT(*) AS 总住院数,
 COUNT(*) FILTER (WHERE creatinine_original24h IS NULL) AS 旧24h缺失数,
 COUNT(*) FILTER (WHERE creatinine_last72h IS NULL) AS 新72h缺失数,
 COUNT(*) FILTER (WHERE creatinine_last7d IS NULL) AS 新7天缺失数,
 COUNT(*) FILTER (WHERE creatinine_original24h IS NULL AND creatinine_last72h IS NOT NULL) AS "72h实际新增数",
 COUNT(*) FILTER (WHERE creatinine_original24h IS NULL AND creatinine_last7d IS NOT NULL) AS "7天实际新增数"
FROM public.ami_step_v17_mimic_creatinine_features;
