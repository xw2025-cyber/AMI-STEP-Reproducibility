SELECT study_row_id, death48, death7d, creatinine_original24h, creatinine_last72h, creatinine_last7d
FROM public.ami_step_v17_mimic_creatinine_features
ORDER BY study_row_id;
