# Tích hợp OCR cache trên tool.igourmet.io.vn

## Server cần triển khai

Hai route này phải được thêm vào backend của `https://tool.igourmet.io.vn`, là
backend đang phục vụ `/v1/training/subtitles`.

Không đặt route này trong desktop app. Không đặt route này trong VPS worker
OCR PostgreSQL hiện tại. Desktop app chỉ gửi cache sau khi OCR đã hoàn tất,
bằng một tiến trình nền riêng.

## API contract

Base URL mặc định của VietDub là:

```text
https://tool.igourmet.io.vn/v1/training/ocr-cache
```

### POST `/lookup`

Request:

```json
{
  "keys": ["sha256-key-1", "sha256-key-2"]
}
```

Response:

```json
{
  "items": {
    "sha256-key-1": {
      "text": ["你好"],
      "regions": [["你好", 0.5, 0.5, 0.2, 0.1]],
      "scores": [0.98]
    }
  }
}
```

Missing keys are omitted from `items`. The endpoint should return HTTP 200 for
an empty list and limit a request to 512 keys.

### POST `/store`

Request:

```json
{
  "items": {
    "sha256-key-1": {
      "text": ["你好"],
      "regions": [["你好", 0.5, 0.5, 0.2, 0.1]],
      "scores": [0.98]
    }
  }
}
```

Response:

```json
{"ok": true, "stored": 1}
```

The operation must be idempotent. An existing key can be updated with the same
payload. Limit a request to 128 items and 1 MiB of JSON.

## Database migration

Apply [ocr_cache_server.sql](../scripts/ocr_cache_server.sql) to the database
used by `tool.igourmet.io.vn`. The cache stores OCR metadata only. It does not
store video files or crop images.

## Backend files to add or modify

The exact paths depend on the server framework, but the server team needs these
changes.

```text
server/routes/ocr_cache.py       route handlers and validation
server/models/ocr_cache.py       database model or SQL helpers
server/migrations/...            apply ocr_cache_server.sql
server/main.py                   register the /v1/training/ocr-cache router
server/tests/test_ocr_cache.py   lookup, store, limits, and idempotency tests
```

The handlers should require the same authentication or abuse protection used by
`/v1/training/subtitles`. Add rate limiting and reject malformed keys. The key
must be 64 lowercase hexadecimal characters.

## VietDub desktop changes already made

```text
app/ocr_cache_server.py    HTTP client for lookup/store
app/ocr_cache_uploader.py  background uploader after OCR completes
app/ocr_batch.py           local cache only during OCR, no network calls
desktop_ui/worker.py       starts the uploader after OCR finishes
```

Set `OCR_IGOURMET_CACHE=0` to disable background upload. The default worker
setting is enabled. If either route returns 404 or is unreachable, the upload
process stops quietly and local OCR continues normally.

## Verification checklist

1. Run the SQL migration on the `tool.igourmet.io.vn` database.
2. Deploy the two routes under HTTPS.
3. Send one `store` request and verify one row exists.
4. Send `lookup` with the same key and verify the payload is returned.
5. Run VietDub OCR and confirm the log says `Đang tải cache lên server ở tiến trình nền`.
6. Run another video with the same crop and verify the uploader does not affect OCR timing.
