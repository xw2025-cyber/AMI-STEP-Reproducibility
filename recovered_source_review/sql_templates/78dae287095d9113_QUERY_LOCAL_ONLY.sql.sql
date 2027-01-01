WITH frozen(rid,uid,hid,max_min) AS (/*__AMI_STEP_LOCAL_ROWS_0001__*/),
idx AS MATERIALIZED (
 SELECT f.*,p.uniquepid,p.hospitalid,p.unitdischargeoffset-p.hospitaladmitoffset AS transfer_clock,
 p.hospitaldischargeoffset-p.unitdischargeoffset AS followup_min,
 lower(trim(p.hospitaldischargestatus)) IN ('alive','expired') AS valid_status
 FROM frozen f JOIN public.patient p ON p.patientunitstayid=f.uid AND p.patienthealthsystemstayid=f.hid
), linked AS MATERIALIZED (
 SELECT i.rid,i.transfer_clock,i.max_min,p.patientunitstayid AS source_uid,p.hospitaladmitoffset AS src_offset,
 (p.uniquepid=i.uniquepid AND p.uniquepid IS NOT NULL AND trim(p.uniquepid)<>'') AS same_subject
 FROM idx i JOIN public.patient p ON p.patienthealthsystemstayid=i.hid AND p.hospitalid=i.hospitalid
), source_ids AS MATERIALIZED (SELECT DISTINCT source_uid FROM linked),
labs AS MATERIALIZED (
 SELECT l.labid,l.patientunitstayid,l.labresultoffset,l.labresultrevisedoffset,l.labresult,l.labmeasurenamesystem,l.labmeasurenameinterface
 FROM public.lab l JOIN source_ids s ON s.source_uid=l.patientunitstayid
 WHERE lower(trim(l.labname))='creatinine' AND l.labresult IS NOT NULL AND l.labresult>0
), records AS MATERIALIZED (
 SELECT u.rid,u.source_uid,l.labid,
 (l.labresultoffset-u.src_offset-u.transfer_clock) AS measured_min,
 (l.labresultrevisedoffset-u.src_offset-u.transfer_clock) AS known_min,
 l.labresult AS value,l.labmeasurenamesystem AS system_unit,l.labmeasurenameinterface AS interface_unit,u.same_subject
 FROM linked u JOIN labs l ON l.patientunitstayid=u.source_uid
 WHERE l.labresultoffset-u.src_offset>u.transfer_clock
 AND l.labresultoffset-u.src_offset<=u.transfer_clock+u.max_min
)
SELECT i.rid,i.uid,i.hid,i.hospitalid,i.followup_min,i.valid_status,r.source_uid,r.labid AS labevent_id,
 r.measured_min/60.0 AS measured_h,r.known_min/60.0 AS known_h,r.value,r.system_unit,r.interface_unit,r.same_subject
 FROM idx i LEFT JOIN records r ON r.rid=i.rid ORDER BY i.rid,r.measured_min,r.known_min,r.labid;