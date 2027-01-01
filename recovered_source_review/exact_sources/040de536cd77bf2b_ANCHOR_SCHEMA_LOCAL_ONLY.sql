WITH anchor AS MATERIALIZED (
 SELECT f.study_row_id,f.hospital_stay_id,f.index_unit_id,f.index_out_hosp_min,f.death_h,f.alive_h,
 p.patientunitstayid,p.patienthealthsystemstayid,p.hospitalid,p.unitvisitnumber,p.unitstaytype,p.unitdischargeoffset,p.unitdischargelocation,p.unitdischargestatus,p.hospitaldischargeoffset,p.hospitaldischargestatus,p.hospitaladmitoffset,
 (p.unitdischargeoffset-120)::integer AS t0_min,
 (p.unitdischargeoffset-p.hospitaladmitoffset)::double precision AS out_hosp_min,
 ((p.hospitaldischargeoffset-p.unitdischargeoffset)/60.0)::double precision AS hospital_discharge_after_out_h
 FROM ami_step_frozen f LEFT JOIN public.patient p ON p.patientunitstayid=f.index_unit_id
) SELECT * FROM anchor LIMIT 0;