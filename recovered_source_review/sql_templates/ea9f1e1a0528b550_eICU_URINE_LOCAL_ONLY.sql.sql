WITH f(row_no,unit_key,hospital_key,t0) AS (/*__AMI_STEP_LOCAL_ROWS_0001__*/)
SELECT f.row_no, f.t0-o.intakeoutputoffset AS lag_min, f.t0-o.intakeoutputentryoffset AS entry_lag_min,
o.cellpath AS label, o.cellvaluenumeric AS volume, 'ml' AS unit, 'ml' AS dictionary_unit
FROM f JOIN public.intakeoutput o ON o.patientunitstayid=f.unit_key
WHERE o.intakeoutputoffset>f.t0-1440 AND o.intakeoutputoffset<=f.t0 AND o.intakeoutputoffset>=0
AND lower(o.cellpath) LIKE 'flowsheet|flowsheet cell labels|i&o|output (ml)|%';