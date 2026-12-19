# Shared OCR cache API

The desktop client uses this optional route on the VietDub server.

Base URL

```text
https://tool.igourmet.io.vn/v1/training/ocr-cache
```

The client sends no image bytes. The key is a SHA-256 digest of the crop bytes,
OCR model, detector size, and language. A stored item has this shape.

```json
{
  "text": ["你好"],
  "regions": [["你好", 0.5, 0.5, 0.2, 0.1]],
  "scores": [0.98]
}
```

`POST /lookup` accepts `{ "keys": ["..."] }` and returns
`{ "items": { "key": { ... } } }`.

`POST /store` accepts `{ "items": { "key": { ... } } }` and returns
`{ "ok": true, "stored": 1 }` for one successfully stored item.

Upload is off by default. Create `~/.config/VietDub/ocr-upload.enabled` for
one account or set `VIETDUB_OCR_UPLOAD=1` for the worker. Setting this variable
to 0 overrides the marker and the legacy `OCR_IGOURMET_CACHE` switch.
After a scan the worker sends all valid frame files in batches of up to 128.
Per-server receipts skip unchanged files. Failed batches retry on the next scan.
Older video summaries lack crop hashes and require a rescan.
When the route is absent or unreachable, OCR continues with the local cache.
