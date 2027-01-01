SELECT
    study_row_id,
    old_last24h_gcs AS 原GCS,
    recovered_last24h_gcs AS 追加来源GCS,
    gcs_last24h_final AS 冻结保留GCS,
    recovered_source AS 来源类型,
    recovered_offset_minutes AS 测量时间偏移分钟,
    recovered_entry_offset_minutes AS 录入时间偏移分钟,
    t0_offset_minutes AS T0偏移分钟,
    t0_offset_minutes - recovered_offset_minutes AS 距T0分钟数,
    review_required AS 同时点冲突,
    original_source_disagreement AS 与原值不一致
FROM public.ami_step_v12_eicu_gcs_recovery
WHERE original_source_disagreement = TRUE
ORDER BY study_row_id;
