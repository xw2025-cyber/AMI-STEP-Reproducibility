WITH fixed (study_row_id, hospital_stay_id, source_unit_id, old_t0_offset, old_ward, old_death48, old_death7, row_origin, match_method, diff_group) AS (
/*__AMI_STEP_LOCAL_ROWS_0001__*/
),
target_stays AS (SELECT DISTINCT hospital_stay_id FROM fixed),
units AS MATERIALIZED (
 SELECT p.* FROM public.patient p JOIN target_stays h ON h.hospital_stay_id=p.patienthealthsystemstayid
),
base AS MATERIALIZED (
 SELECT f.*,p.patientunitstayid AS inspected_unit_id,p.uniquepid,p.hospitalid,p.age,p.unitvisitnumber,
 p.hospitaladmitoffset,p.unitdischargeoffset,p.hospitaldischargeoffset,p.unitdischargelocation,p.unitdischargestatus,
 p.hospitaldischargestatus,
 -p.hospitaladmitoffset::bigint AS anchor_unit_start_hospital_min,
 p.unitdischargeoffset::bigint-p.hospitaladmitoffset::bigint AS anchor_unit_end_hospital_min,
 p.hospitaldischargeoffset::bigint-p.hospitaladmitoffset::bigint AS anchor_hospital_end_hospital_min
 FROM fixed f
 LEFT JOIN LATERAL (
  SELECT p.* FROM units p WHERE p.patienthealthsystemstayid=f.hospital_stay_id
  ORDER BY CASE WHEN p.patientunitstayid=f.source_unit_id THEN 0 ELSE 1 END,
    -p.hospitaladmitoffset NULLS LAST,p.unitvisitnumber NULLS LAST,p.patientunitstayid
  LIMIT 1
 ) p ON TRUE
),
audit AS (
 SELECT b.*,
  q.n_units,q.n_status_values,q.n_discharge_time_values,q.n_missing_discharge_time,q.n_missing_discharge_status,
  q.hospital_status_consensus,q.hospital_end_consensus_min,q.hospital_end_min,q.hospital_end_max,
  q.first_unit_id,q.first_unit_start_hospital_min,q.all_unit_timeline_json,
  nxt.next_icu_id,nxt.next_icu_start_hospital_min,
  nxt.next_icu_start_hospital_min-b.anchor_unit_end_hospital_min AS next_icu_gap_min,
  CASE WHEN b.unitdischargeoffset IS NOT NULL THEN (b.old_t0_offset - (b.unitdischargeoffset-120)) ELSE NULL END AS old_t0_gap_min
 FROM base b
 LEFT JOIN LATERAL (
   SELECT COUNT(*) AS n_units,
     COUNT(DISTINCT NULLIF(LOWER(BTRIM(p.hospitaldischargestatus)),'')) AS n_status_values,
     COUNT(DISTINCT (p.hospitaldischargeoffset::bigint-p.hospitaladmitoffset::bigint)) AS n_discharge_time_values,
     COUNT(*) FILTER(WHERE p.hospitaldischargeoffset IS NULL OR p.hospitaladmitoffset IS NULL) AS n_missing_discharge_time,
     COUNT(*) FILTER(WHERE p.hospitaldischargestatus IS NULL OR BTRIM(p.hospitaldischargestatus)='') AS n_missing_discharge_status,
     MIN(NULLIF(LOWER(BTRIM(p.hospitaldischargestatus)),'')) AS hospital_status_consensus,
     MIN(p.hospitaldischargeoffset::bigint-p.hospitaladmitoffset::bigint) AS hospital_end_consensus_min,
     MIN(p.hospitaldischargeoffset::bigint-p.hospitaladmitoffset::bigint) AS hospital_end_min,
     MAX(p.hospitaldischargeoffset::bigint-p.hospitaladmitoffset::bigint) AS hospital_end_max,
     (ARRAY_AGG(p.patientunitstayid ORDER BY -p.hospitaladmitoffset NULLS LAST,p.unitvisitnumber NULLS LAST,p.patientunitstayid))[1] AS first_unit_id,
     MIN(-p.hospitaladmitoffset::bigint) AS first_unit_start_hospital_min,
     JSONB_AGG(JSONB_BUILD_OBJECT('unit_id',p.patientunitstayid,'unit_visit',p.unitvisitnumber,
      'unit_type',p.unittype,'unit_start_hospital_min',-p.hospitaladmitoffset::bigint,
      'unit_end_hospital_min',p.unitdischargeoffset::bigint-p.hospitaladmitoffset::bigint,
      'unit_location',p.unitdischargelocation,'unit_status',p.unitdischargestatus,
      'hospital_end_hospital_min',p.hospitaldischargeoffset::bigint-p.hospitaladmitoffset::bigint,
      'hospital_status',p.hospitaldischargestatus)
      ORDER BY -p.hospitaladmitoffset NULLS LAST,p.unitvisitnumber NULLS LAST,p.patientunitstayid) AS all_unit_timeline_json
   FROM units p WHERE p.patienthealthsystemstayid=b.hospital_stay_id
 ) q ON TRUE
 LEFT JOIN LATERAL (
   SELECT p.patientunitstayid AS next_icu_id,-p.hospitaladmitoffset::bigint AS next_icu_start_hospital_min
   FROM units p
   WHERE p.patienthealthsystemstayid=b.hospital_stay_id AND p.patientunitstayid<>b.inspected_unit_id
     AND -p.hospitaladmitoffset::bigint>=b.anchor_unit_start_hospital_min
     AND -p.hospitaladmitoffset::bigint-b.anchor_unit_end_hospital_min BETWEEN -30 AND 360
   ORDER BY ABS(-p.hospitaladmitoffset::bigint-b.anchor_unit_end_hospital_min),p.patientunitstayid
   LIMIT 1
 ) nxt ON TRUE
),
classified AS (
 SELECT a.*,
  CASE WHEN a.unitdischargelocation IS NULL THEN '缺失出科去向'
       WHEN a.unitdischargelocation ~* '^Step[ -]?Down|SDU' THEN '过渡病区_待统一定义'
       WHEN a.unitdischargelocation ~* '^(Floor|Telemetry|Acute Care/Floor)$' THEN '普通住院病区候选'
       WHEN a.unitdischargelocation ~* 'ICU|CCU|Other Hospital' THEN '其他ICU或外院_需复核'
       ELSE '其他地点_需复核' END AS ward_class,
  CASE WHEN a.study_row_id IS NULL THEN '无法核验'
       WHEN a.source_unit_id IS DISTINCT FROM a.inspected_unit_id THEN '无法核验'
       WHEN a.unitdischargestatus IS NULL OR LOWER(BTRIM(a.unitdischargestatus))<>'alive' THEN '无法核验'
       WHEN a.n_status_values<>1 OR a.n_discharge_time_values<>1 OR a.n_missing_discharge_time>0 OR a.n_missing_discharge_status>0 THEN '无法核验'
       WHEN a.hospital_status_consensus NOT IN ('alive','expired') THEN '无法核验'
       WHEN a.anchor_unit_end_hospital_min IS NULL OR a.hospital_end_consensus_min<=a.anchor_unit_end_hospital_min THEN '无法核验'
       WHEN a.hospital_status_consensus='expired' THEN '死亡代理'
       WHEN a.hospital_status_consensus='alive' THEN '存活出院'
       ELSE '无法核验' END AS derived_event_type,
  CASE WHEN a.study_row_id IS NULL THEN NULL
       WHEN a.source_unit_id IS DISTINCT FROM a.inspected_unit_id THEN NULL
       WHEN a.unitdischargestatus IS NULL OR LOWER(BTRIM(a.unitdischargestatus))<>'alive' THEN NULL
       WHEN a.n_status_values<>1 OR a.n_discharge_time_values<>1 OR a.n_missing_discharge_time>0 OR a.n_missing_discharge_status>0 THEN NULL
       WHEN a.hospital_status_consensus NOT IN ('alive','expired') THEN NULL
       WHEN a.anchor_unit_end_hospital_min IS NULL OR a.hospital_end_consensus_min<=a.anchor_unit_end_hospital_min THEN NULL
       ELSE (a.hospital_end_consensus_min-a.anchor_unit_end_hospital_min)/60.0 END AS event_hours
 FROM audit a
),
calculated AS (
 SELECT c.*,
  CASE WHEN c.derived_event_type='无法核验' THEN NULL
       WHEN c.derived_event_type='死亡代理' AND c.event_hours>0 AND c.event_hours<=48 THEN 1 ELSE 0 END AS new_death48,
  CASE WHEN c.derived_event_type='无法核验' THEN NULL
       WHEN c.derived_event_type='死亡代理' AND c.event_hours>0 AND c.event_hours<=168 THEN 1 ELSE 0 END AS new_death7,
  CONCAT_WS('；',
    CASE WHEN c.inspected_unit_id IS NULL THEN 'patient原始记录未匹配' END,
    CASE WHEN c.study_row_id IS NULL THEN '非正式V26患者_仅辅助审核_缺原新SQL锚点ID' END,
    CASE WHEN c.source_unit_id IS DISTINCT FROM c.inspected_unit_id AND c.study_row_id IS NOT NULL THEN '恢复的原ICU ID无法对应原始patient记录' END,
    CASE WHEN c.inspected_unit_id IS DISTINCT FROM c.first_unit_id THEN 'V26锚定ICU不是住院最早单元' END,
    CASE WHEN c.unitdischargeoffset<=1440 OR c.unitdischargeoffset>43200 THEN '单元ICU时长不合纳排_需要核对连续段' END,
    CASE WHEN c.age IS NULL OR (BTRIM(c.age) !~ '^[0-9]+$' AND BTRIM(c.age) !~ '^>[[:space:]]*89$') THEN '年龄缺失或编码异常'
         WHEN (CASE WHEN BTRIM(c.age) ~ '^[0-9]+$' THEN BTRIM(c.age)::integer ELSE NULL END)<18 THEN '年龄不合纳排' END,
    CASE WHEN c.old_t0_gap_min IS NOT NULL AND ABS(c.old_t0_gap_min)>1 THEN '历史T0与原始出科前2h不一致' END,
    CASE WHEN c.next_icu_gap_min BETWEEN -30 AND 120 THEN '转出前后2h邻近ICU单元' END,
    CASE WHEN c.n_units>1 THEN '同次住院存在多个ICU单元' END,
    CASE WHEN c.n_status_values<>1 OR c.n_discharge_time_values<>1 OR c.n_missing_discharge_time>0 OR c.n_missing_discharge_status>0 THEN '同次住院结局记录不一致或缺失' END,
    CASE WHEN c.anchor_unit_end_hospital_min>=c.hospital_end_consensus_min THEN '住院出院不晚于ICU转出' END,
    CASE WHEN c.ward_class<>'普通住院病区候选' THEN '需审核接收病区归属' END,
    CASE WHEN c.old_ward IS DISTINCT FROM c.unitdischargelocation AND c.study_row_id IS NOT NULL THEN 'V26病区与原始patient出科地点不一致' END,
    CASE WHEN c.derived_event_type='无法核验' THEN '事件时间或生存状态无法核验' END
  ) AS audit_issues
 FROM classified c
)
SELECT 'eICU-CRD' AS "数据库",z.study_row_id AS "V26正式study_row_id",
 z.hospital_stay_id AS "研究住院ID",z.source_unit_id AS "V26来源ICU记录ID",z.inspected_unit_id AS "实际查询ICU记录ID",z.uniquepid AS "患者跨住院分组ID",z.hospitalid AS "医院ID",z.age AS "原始年龄",
 z.row_origin AS "原队列来源",z.match_method AS "原ID恢复方法",z.diff_group AS "与新SQL差异类别",
 z.old_ward AS "V26旧版接收病区",z.unitdischargelocation AS "原始patient出科地点",z.ward_class AS "临床病区分类_待审核",
 z.unitdischargestatus AS "ICU单元出科状态",z.hospitaldischargestatus AS "锚点记录医院离院状态",
 z.n_units AS "同住院ICU单元记录数",z.first_unit_id AS "同住院最早ICU单元ID",
 z.next_icu_id AS "邻近后续ICU单元ID",z.next_icu_gap_min AS "邻近ICU间隔分钟",
 z.all_unit_timeline_json AS "同住院全部ICU时间轴_JSON",
 z.anchor_unit_start_hospital_min AS "入ICU距入院分钟",z.anchor_unit_end_hospital_min AS "实际ICU出科距入院分钟",
 z.unitdischargeoffset AS "原始单位出科偏移_分钟",z.unitdischargeoffset-120 AS "重建T0相对锚定单元分钟",
 z.old_t0_offset AS "V26历史T0相对单元分钟",z.old_t0_gap_min AS "历史T0与原始出科前2h差分钟",
 z.hospital_end_consensus_min AS "医院离院距入院分钟",z.hospital_end_min AS "医院离院最早记录分钟",
 z.hospital_end_max AS "医院离院最晚记录分钟",z.n_status_values AS "医院离院状态不同版本数",
 z.n_discharge_time_values AS "医院离院时间不同版本数",z.n_missing_discharge_time AS "医院离院时间缺失单元数",
 z.n_missing_discharge_status AS "医院离院状态缺失单元数",
 z.hospital_status_consensus AS "同住院医院离院状态一致值",
 z.derived_event_type AS "重建互斥事件类型_死亡为代理",z.event_hours AS "出院或死亡代理距ICU转出小时",
 z.old_death48 AS "V26旧48h死亡代理",z.new_death48 AS "新48h死亡代理",
 z.old_death7 AS "V26旧7d死亡代理",z.new_death7 AS "新7d死亡代理",
 CASE WHEN z.study_row_id IS NULL THEN '不适用_额外候选' WHEN z.new_death48 IS NULL THEN '无法核验' WHEN z.new_death48=z.old_death48 THEN '一致' ELSE '不一致' END AS "48h旧新核对",
 CASE WHEN z.study_row_id IS NULL THEN '不适用_额外候选' WHEN z.new_death7 IS NULL THEN '无法核验' WHEN z.new_death7=z.old_death7 THEN '一致' ELSE '不一致' END AS "7d旧新核对",
 z.audit_issues AS "需人工复核问题",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>0 AND z.event_hours<=24 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours>0 AND z.event_hours<=24 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D1当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=24 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours<=24 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D1截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>24 AND z.event_hours<=48 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours>24 AND z.event_hours<=48 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D2当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=48 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours<=48 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D2截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>48 AND z.event_hours<=72 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours>48 AND z.event_hours<=72 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D3当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=72 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours<=72 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D3截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>72 AND z.event_hours<=96 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours>72 AND z.event_hours<=96 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D4当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=96 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours<=96 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D4截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>96 AND z.event_hours<=120 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours>96 AND z.event_hours<=120 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D5当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=120 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours<=120 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D5截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>120 AND z.event_hours<=144 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours>120 AND z.event_hours<=144 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D6当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=144 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours<=144 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D6截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>144 AND z.event_hours<=168 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours>144 AND z.event_hours<=168 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D7当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=168 AND z.derived_event_type='死亡代理' THEN 1
       WHEN z.event_hours<=168 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D7截至24时累计状态_1死亡2出院0未发生"
FROM calculated z ORDER BY CASE WHEN z.study_row_id IS NOT NULL THEN 0 ELSE 1 END,z.study_row_id,z.hospital_stay_id;
