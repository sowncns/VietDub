CREATE TABLE IF NOT EXISTS vietdub_usage (
    month date PRIMARY KEY, bytes bigint NOT NULL, jobs bigint NOT NULL
);
CREATE TABLE IF NOT EXISTS vietdub_jobs (
    id uuid PRIMARY KEY, created timestamptz NOT NULL DEFAULT now(),
    size integer NOT NULL CHECK (size BETWEEN 1 AND 4194304),
    images bytea[], params jsonb, result jsonb
);
CREATE TABLE IF NOT EXISTS vietdub_ocr_cache (
    key text PRIMARY KEY,
    result jsonb NOT NULL,
    created timestamptz NOT NULL DEFAULT now()
);

-- Reserve before sending any images. Serialize admission across all clients.
CREATE OR REPLACE FUNCTION vietdub_reserve(job uuid, amount integer)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    m date := date_trunc('month', now() AT TIME ZONE 'UTC')::date;
BEGIN
    PERFORM pg_advisory_xact_lock(82349105);
    DELETE FROM vietdub_jobs WHERE created < now() - interval '5 minutes';
    IF (SELECT coalesce(sum(size),0) + amount > 33554432 OR count(*) >= 32 FROM vietdub_jobs)
       OR pg_database_size(current_database()) >= 1073741824 THEN
        RAISE EXCEPTION 'VietDub queue or database limit reached';
    END IF;
    INSERT INTO vietdub_usage VALUES (m, amount, 1)
    ON CONFLICT (month) DO UPDATE SET bytes = vietdub_usage.bytes + amount,
                                     jobs = vietdub_usage.jobs + 1;
    IF EXISTS (SELECT FROM vietdub_usage WHERE month=m AND (bytes > 20000000000 OR jobs > 100000)) THEN
        RAISE EXCEPTION 'VietDub monthly OCR limit reached';
    END IF;
    INSERT INTO vietdub_jobs(id,size) VALUES(job,amount);
END $$;
