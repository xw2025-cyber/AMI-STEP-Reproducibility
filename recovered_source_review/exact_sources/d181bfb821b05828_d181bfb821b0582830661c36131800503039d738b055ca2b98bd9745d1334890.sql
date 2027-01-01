BEGIN;
DO $$
DECLARE n bigint; old_n bigint; new_n bigint; d48 bigint; d7 bigint;
        old_hb bigint; new_hb bigint; hospital_n bigint; unique_n bigint;
BEGIN
  IF to_regclass('public.ami_step_v26_eicu_30d_model') IS NULL THEN
    RAISE EXCEPTION '找不到 public.ami_step_v26_eicu_30d_model';
  END IF;
  SELECT COUNT(*),COUNT(*) FILTER(WHERE original_7d),COUNT(*) FILTER(WHERE NOT original_7d),
         SUM(death48),SUM(death7d),
         COUNT(*) FILTER(WHERE original_7d AND hemoglobin_last24h IS NOT NULL),
         COUNT(*) FILTER(WHERE NOT original_7d AND hemoglobin_last24h IS NOT NULL),
         COUNT(DISTINCT hospital_group_id),COUNT(DISTINCT study_row_id)
  INTO n,old_n,new_n,d48,d7,old_hb,new_hb,hospital_n,unique_n
  FROM public.ami_step_v26_eicu_30d_model;
  IF (n,old_n,new_n,d48,d7,old_hb,new_hb) IS DISTINCT FROM
     (4923::bigint,4494::bigint,429::bigint,98::bigint,156::bigint,3722::bigint,361::bigint) THEN
     RAISE EXCEPTION '队列/死亡/血红蛋白不满足锁定条件：n=%, old=%, new=%, d48=%, d7=%, old_Hb=%, new_Hb=%',
       n,old_n,new_n,d48,d7,old_hb,new_hb;
  END IF;
  IF unique_n<>n OR hospital_n<2 THEN
     RAISE EXCEPTION '匿名行号或医院分组异常';
  END IF;
  IF EXISTS (
    SELECT 1 FROM public.ami_step_v26_eicu_30d_model
    WHERE death48 NOT IN(0,1) OR death7d NOT IN(0,1)
       OR death48 IS NULL OR death7d IS NULL
       OR death48>death7d OR icu_days<=1 OR icu_days>30
  ) THEN RAISE EXCEPTION '死亡标签或ICU停留时间不合法'; END IF;
  RAISE NOTICE '审查通过: 总%, 原7天%, 新增%, 血红蛋白有效%, 医院数%', n,old_n,new_n,old_hb+new_hb,hospital_n;
END $$;
COMMIT;

SELECT original_7d,COUNT(*) AS n,COUNT(hemoglobin_last24h) AS available_hemoglobin,
       SUM(death48) AS death48, SUM(death7d) AS death7d
FROM public.ami_step_v26_eicu_30d_model
GROUP BY original_7d ORDER BY original_7d DESC;

\copy (SELECT study_row_id,hospital_group_id,original_7d,legacy_study_row_id,icu_days,ward_destination,death48,death7d,age,icu_hours_at_t0,map_min6_hourly,hr_mean6_hourly,rr_mean6_hourly,urine_sum12h_ml,creatinine_last72h,vaso6_documented,map_delta6_hourly,spo2_min6_hourly,hemoglobin_last24h,potassium_last24h,gcs_last24h,female,ami_primary,full_therapy FROM public.ami_step_v26_eicu_30d_model ORDER BY study_row_id) TO 'eicu_30d_hgb_fixed.csv' WITH CSV HEADER;
