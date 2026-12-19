CREATE TABLE IF NOT EXISTS vietdub_ocr_frame_cache (
    cache_key char(64) PRIMARY KEY,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    last_hit_at timestamptz,
    hit_count bigint NOT NULL DEFAULT 0,
    CHECK (cache_key ~ '^[0-9a-f]{64}$'),
    CHECK (jsonb_typeof(payload) = 'object')
);

CREATE INDEX IF NOT EXISTS vietdub_ocr_frame_cache_updated_idx
    ON vietdub_ocr_frame_cache (updated_at);
