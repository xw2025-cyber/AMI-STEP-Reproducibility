WITH fixed (study_row_id, hadm_id, stay_id, old_t0_text, old_ward, old_death48, old_death7, row_origin, match_method, diff_group) AS (
/*__AMI_STEP_LOCAL_ROWS_0001__*/
),
base AS MATERIALIZED (
 SELECT f.*, i.subject_id, i.intime AS icu_intime, i.outtime AS icu_outtime,
        i.first_careunit, i.last_careunit, a.admittime, a.dischtime, a.deathtime, a.hospital_expire_flag,
        p.anchor_age+EXTRACT(YEAR FROM i.intime)::int-p.anchor_year AS age_at_icu
 FROM fixed f
 LEFT JOIN mimiciv_icu.icustays i ON i.stay_id=f.stay_id AND i.hadm_id=f.hadm_id
 LEFT JOIN mimiciv_hosp.admissions a ON a.hadm_id=f.hadm_id
 LEFT JOIN mimiciv_hosp.patients p ON p.subject_id=i.subject_id
),
audit AS (
 SELECT b.*,
        fo.first_stay_id,fo.first_icu_intime,
        t.transfer_id AS nearest_transfer_id,t.careunit AS nearest_careunit,t.intime AS nearest_careunit_intime,t.eventtype AS nearest_eventtype,
        nxt.stay_id AS next_icu_stay_id,nxt.intime AS next_icu_intime,
        tr.nearby_transfer_json,
        EXTRACT(EPOCH FROM(t.intime-b.icu_outtime))/60.0 AS ward_gap_min,
        EXTRACT(EPOCH FROM(nxt.intime-b.icu_outtime))/60.0 AS next_icu_gap_min,
        EXTRACT(EPOCH FROM(b.icu_outtime-b.icu_intime))/3600.0 AS icu_hours,
        EXTRACT(EPOCH FROM(b.icu_outtime-b.admittime))/3600.0 AS icu_exit_from_admission_hr,
        CASE WHEN b.old_t0_text IS NOT NULL AND b.old_t0_text<>''
          THEN EXTRACT(EPOCH FROM ((b.old_t0_text::timestamp)-(b.icu_outtime-INTERVAL '2 hours')))/60.0
          ELSE NULL END AS old_t0_gap_min
 FROM base b
 LEFT JOIN LATERAL (
    SELECT q.stay_id AS first_stay_id,q.intime AS first_icu_intime
    FROM mimiciv_icu.icustays q WHERE q.hadm_id=b.hadm_id
    ORDER BY q.intime NULLS LAST,q.stay_id LIMIT 1
 ) fo ON TRUE
 LEFT JOIN LATERAL (
    SELECT q.transfer_id,q.careunit,q.intime,q.eventtype
    FROM mimiciv_hosp.transfers q
    WHERE q.hadm_id=b.hadm_id
      AND q.intime >= b.icu_outtime-INTERVAL '15 minutes'
      AND q.intime <= b.icu_outtime+INTERVAL '6 hours'
      AND LOWER(COALESCE(q.eventtype,'')) NOT IN ('discharge','ed')
    ORDER BY CASE WHEN q.intime>=b.icu_outtime THEN 0 ELSE 1 END,
             ABS(EXTRACT(EPOCH FROM(q.intime-b.icu_outtime))),q.transfer_id
    LIMIT 1
 ) t ON TRUE
 LEFT JOIN LATERAL (
    SELECT q.stay_id,q.intime
    FROM mimiciv_icu.icustays q
    WHERE q.hadm_id=b.hadm_id AND q.stay_id<>b.stay_id
      AND q.intime BETWEEN b.icu_outtime-INTERVAL '30 minutes' AND b.icu_outtime+INTERVAL '6 hours'
    ORDER BY ABS(EXTRACT(EPOCH FROM(q.intime-b.icu_outtime))),q.stay_id LIMIT 1
 ) nxt ON TRUE
 LEFT JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object('transfer_id',w.transfer_id,'eventtype',w.eventtype,
      'careunit',w.careunit,'intime',w.intime,'outtime',w.outtime)
      ORDER BY w.intime,w.transfer_id) AS nearby_transfer_json
    FROM mimiciv_hosp.transfers w
    WHERE w.hadm_id=b.hadm_id AND w.intime BETWEEN b.icu_outtime-INTERVAL '30 minutes' AND b.icu_outtime+INTERVAL '6 hours'
 ) tr ON TRUE
),
classified AS (
 SELECT a.*,
  CASE WHEN a.nearest_careunit IS NULL THEN '缺少接收病区'
       WHEN a.nearest_careunit ~* 'Intermediate|Step[ -]?down|SDU' THEN '过渡病区_待统一定义'
       WHEN a.nearest_careunit ~* '(^|[^[:alpha:]])(ICU|CCU|MICU|SICU|NICU|PICU|CSRU|CVICU)([^[:alpha:]]|$)|Intensive Care|Critical Care' THEN 'ICU相关_需复核'
       WHEN a.nearest_careunit ~* '(^|[^[:alpha:]])(ED|OR)([^[:alpha:]]|$)|Emergency|PACU|Operating|Recovery|Discharge Lounge|Nursery|Obstetrics' THEN '非普通住院病区_需复核'
       ELSE '普通住院病区候选' END AS ward_class,
  CASE WHEN a.icu_outtime IS NULL OR a.dischtime IS NULL OR a.hospital_expire_flag IS NULL THEN '无法核验'
       WHEN a.dischtime<=a.icu_outtime THEN '无法核验'
       WHEN a.hospital_expire_flag=1 AND a.deathtime IS NOT NULL
        AND a.deathtime>a.icu_outtime AND a.deathtime<=a.dischtime+INTERVAL '24 hours' THEN '死亡'
       WHEN a.hospital_expire_flag=0 AND a.deathtime IS NULL THEN '存活出院'
       ELSE '无法核验' END AS derived_event_type,
  CASE WHEN a.icu_outtime IS NULL OR a.dischtime IS NULL OR a.hospital_expire_flag IS NULL THEN NULL
       WHEN a.dischtime<=a.icu_outtime THEN NULL
       WHEN a.hospital_expire_flag=1 AND a.deathtime IS NOT NULL
        AND a.deathtime>a.icu_outtime AND a.deathtime<=a.dischtime+INTERVAL '24 hours'
           THEN EXTRACT(EPOCH FROM(a.deathtime-a.icu_outtime))/3600.0
       WHEN a.hospital_expire_flag=0 AND a.deathtime IS NULL
           THEN EXTRACT(EPOCH FROM(a.dischtime-a.icu_outtime))/3600.0
       ELSE NULL END AS event_hours
 FROM audit a
),
calculated AS (
 SELECT c.*,
    CASE WHEN c.derived_event_type='无法核验' THEN NULL
         WHEN c.derived_event_type='死亡' AND c.event_hours>0 AND c.event_hours<=48 THEN 1 ELSE 0 END AS new_death48,
    CASE WHEN c.derived_event_type='无法核验' THEN NULL
         WHEN c.derived_event_type='死亡' AND c.event_hours>0 AND c.event_hours<=168 THEN 1 ELSE 0 END AS new_death7,
    CONCAT_WS('；',
      CASE WHEN c.subject_id IS NULL THEN 'ICU原始记录未匹配' END,
      CASE WHEN c.age_at_icu IS NULL OR c.age_at_icu<18 THEN '年龄不合纳排' END,
      CASE WHEN c.admittime IS NULL THEN 'admissions记录未匹配' END,
      CASE WHEN c.stay_id IS DISTINCT FROM c.first_stay_id THEN '非本次住院最早ICU记录' END,
      CASE WHEN c.icu_hours<=24 OR c.icu_hours>720 THEN 'ICU时长不合纳排' END,
      CASE WHEN c.old_t0_gap_min IS NOT NULL AND ABS(c.old_t0_gap_min)>1 THEN '历史T0与实际转出前2h不一致' END,
      CASE WHEN c.ward_gap_min IS NULL OR c.ward_gap_min>120 OR c.ward_gap_min< -15 THEN '接收病区时间需复核' END,
      CASE WHEN c.old_ward IS DISTINCT FROM c.nearest_careunit THEN '旧转出病区与原始记录不一致' END,
      CASE WHEN c.next_icu_gap_min BETWEEN -30 AND 120 THEN '转出前后2h邻近ICU记录' END,
      CASE WHEN c.ward_class<>'普通住院病区候选' THEN '需审核接收病区归属' END,
      CASE WHEN c.hospital_expire_flag=1 AND c.deathtime IS NOT NULL AND c.dischtime IS NOT NULL
       AND ABS(EXTRACT(EPOCH FROM(c.deathtime-c.dischtime)))>7200 THEN '院内死亡时刻与出院时刻相差超2h' END,
      CASE WHEN c.derived_event_type='无法核验' THEN '死亡出院时间或状态不可核验' END
    ) AS audit_issues
 FROM classified c
)
SELECT 'MIMIC-IV' AS "数据库", z.study_row_id AS "V26正式study_row_id",
 z.hadm_id AS "研究住院ID",z.stay_id AS "V26锚定ICU记录ID",z.subject_id AS "患者ID",
 z.row_origin AS "原队列来源",z.match_method AS "原ID恢复方法",z.diff_group AS "与新SQL差异类别",
 z.old_ward AS "V26旧版接收病区",z.nearest_careunit AS "原始transfers最近接收病区",
 z.nearest_eventtype AS "接收事件类别",z.nearest_transfer_id AS "接收transfer_id",
 z.ward_class AS "临床病区分类_待审核",z.ward_gap_min AS "接收病区时间差分钟",
 z.first_stay_id AS "本次住院最早ICU记录ID",z.next_icu_stay_id AS "邻近后续ICU记录ID",
 z.next_icu_gap_min AS "邻近ICU间隔分钟",z.nearby_transfer_json AS "转出附近所有转科原始记录_JSON",
 z.icu_intime AS "锚定ICU入科时刻",z.icu_outtime AS "实际ICU转出时刻",
 z.icu_outtime-INTERVAL '2 hours' AS "原始数据库重建T0时刻",z.old_t0_text AS "V26已存T0",
 z.old_t0_gap_min AS "历史T0与重建T0差_分钟",z.icu_hours AS "锚定ICU停留时长_小时",z.age_at_icu AS "研究入ICU年龄",
 z.admittime AS "医院入院时刻",z.dischtime AS "医院离院时刻",z.deathtime AS "医院院内死亡时刻",
 z.hospital_expire_flag AS "医院院内死亡标志",z.derived_event_type AS "重建互斥事件类型",
 z.event_hours AS "事件距ICU转出小时",z.old_death48 AS "V26旧48h死亡",
 z.new_death48 AS "新48h死亡",z.old_death7 AS "V26旧7d死亡",z.new_death7 AS "新7d死亡",
 CASE WHEN z.new_death48 IS NULL THEN '无法核验' WHEN z.new_death48=z.old_death48 THEN '一致' ELSE '不一致' END AS "48h旧新核对",
 CASE WHEN z.new_death7 IS NULL THEN '无法核验' WHEN z.new_death7=z.old_death7 THEN '一致' ELSE '不一致' END AS "7d旧新核对",
 z.audit_issues AS "需人工复核问题",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>0 AND z.event_hours<=24 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours>0 AND z.event_hours<=24 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D1当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=24 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours<=24 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D1截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>24 AND z.event_hours<=48 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours>24 AND z.event_hours<=48 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D2当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=48 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours<=48 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D2截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>48 AND z.event_hours<=72 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours>48 AND z.event_hours<=72 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D3当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=72 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours<=72 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D3截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>72 AND z.event_hours<=96 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours>72 AND z.event_hours<=96 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D4当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=96 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours<=96 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D4截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>96 AND z.event_hours<=120 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours>96 AND z.event_hours<=120 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D5当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=120 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours<=120 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D5截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>120 AND z.event_hours<=144 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours>120 AND z.event_hours<=144 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D6当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=144 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours<=144 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D6截至24时累计状态_1死亡2出院0未发生",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours>144 AND z.event_hours<=168 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours>144 AND z.event_hours<=168 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D7当日互斥事件_1死亡2出院0无",
CASE WHEN z.derived_event_type='无法核验' OR z.study_row_id IS NULL THEN NULL
       WHEN z.event_hours<=168 AND z.derived_event_type='死亡' THEN 1
       WHEN z.event_hours<=168 AND z.derived_event_type='存活出院' THEN 2 ELSE 0 END AS "D7截至24时累计状态_1死亡2出院0未发生"
FROM calculated z ORDER BY z.study_row_id;
