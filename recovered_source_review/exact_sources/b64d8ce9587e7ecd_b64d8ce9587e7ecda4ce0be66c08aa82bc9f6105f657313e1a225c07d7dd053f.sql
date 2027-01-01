SELECT study_row_id,
       old_last24h_gcs,
       recovered_last24h_gcs,
       gcs_last24h_final,
       recovered_source,
       recovered_offset_minutes,
       recovered_entry_offset_minutes,
       new_recovery,
       review_required,
       original_source_disagreement
FROM public.ami_step_v12_eicu_gcs_recovery
WHERE new_recovery OR review_required OR original_source_disagreement
ORDER BY study_row_id;
