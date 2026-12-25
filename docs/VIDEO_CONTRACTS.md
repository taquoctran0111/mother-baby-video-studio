# Video Contracts

Ba contract chính giữa Vue ↔ FastAPI ↔ Remotion.

| Contract | Nguồn sự thật | Sinh/Dùng |
|---|---|---|
| Vue ↔ FastAPI | OpenAPI của FastAPI | sinh TS types → `packages/shared-types` |
| FastAPI ↔ Remotion | JSON Schema `VideoSpec` trong `packages/video-contracts` | TS types (engine/web), Pydantic model (api) sinh/đối chiếu từ schema; CI kiểm tra đồng bộ |
| Vue ↔ Remotion (preview) | cùng `VideoSpec` + `@remotion/player` | web import composition từ package engine dùng chung |

## 1. VideoSpec (schemaVersion 1)

```json
{
  "schemaVersion": 1,
  "templateKey": "infographic-v1",
  "meta": { "channelId": "uuid", "projectId": "uuid", "scriptVersionId": "uuid", "title": "..." },
  "output": { "width": 1080, "height": 1920, "fps": 30, "format": "mp4", "durationMs": 72000 },
  "theme": {
    "colors": { "primary": "#...", "secondary": "#...", "background": "#...", "text": "#..." },
    "fontFamily": "BeVietnamPro",
    "logo": { "assetRef": "a1", "position": "top-right" }
  },
  "audio": {
    "voiceover": { "assetRef": "a2", "volume": 1.0 },
    "music": { "assetRef": "a3", "volume": 0.12, "ducking": true }
  },
  "scenes": [
    {
      "id": "uuid",
      "order": 1,
      "startMs": 0,
      "durationMs": 8000,
      "layout": "title-bullets",
      "narrationText": "...",
      "content": {
        "title": "...",
        "bullets": ["...", "..."],
        "highlight": { "value": "6 tháng", "label": "Bú mẹ hoàn toàn" }
      },
      "visuals": [ { "type": "image", "assetRef": "a4", "fit": "cover", "motion": "kenburns" } ],
      "transition": { "type": "fade", "durationMs": 300 }
    }
  ],
  "subtitles": { "style": "default", "cues": [ { "startMs": 0, "endMs": 2400, "text": "..." } ] },
  "disclaimer": { "text": "Thông tin tham khảo, không thay thế tư vấn y tế.", "showAtMs": 66000, "durationMs": 6000 },
  "assets": {
    "a1": { "kind": "image", "path": "assets/logo.png" },
    "a2": { "kind": "audio", "path": "assets/voice.mp3", "durationMs": 72000 }
  }
}
```

Quy tắc:
- Thời gian dùng **ms** (số nguyên); engine quy đổi `frame = round(ms * fps / 1000)`.
- `scenes` liên tục, không chồng, tổng khớp `output.durationMs`; `durationMs` scene lấy từ audio thật.
- Chữ hiển thị nằm trong `content`/`subtitles`, ảnh AI không chứa chữ.
- `assets` là bảng tham chiếu; ở backend `path` là `storage_key`, worker thay bằng đường dẫn cục bộ trước khi gọi engine.
- Không có secret, URL nội bộ, hay ID nhạy cảm không cần thiết trong spec; không `any` — mọi layout/visual là union có discriminator (`layout`, `type`).
- Mở rộng: thêm field tùy chọn → giữ `schemaVersion`; thay đổi breaking → tăng `schemaVersion` và engine hỗ trợ N-1.
- Layout hỗ trợ ban đầu: `title-bullets`, `stat-highlight`, `comparison`, `steps`, `image-focus`, `outro-disclaimer`.

## 2. FastAPI → Remotion (render)
1. `VideoSpecBuilder` (api/video service) dựng spec, validate bằng Pydantic + JSON Schema.
2. Worker: tải asset → thư mục tạm; ghi `spec.json` (path cục bộ).
3. Gọi: `node apps/video-engine/dist/cli.js render --spec spec.json --out out.mp4 --progress jsonl`.
4. Engine tự validate spec (Ajv). Thất bại → exit code ≠ 0.

**Progress (stdout JSON lines):** `{"type":"progress","pct":42,"frame":1000,"total":2160}`; `{"type":"log","level":"info","message":"..."}`; kết thúc `{"type":"done","output":"out.mp4","durationMs":72000}` hoặc `{"type":"error","code":"...","message":"..."}`.

**Exit codes:** 0 ok · 2 spec invalid · 3 asset missing · 4 render failed · 5 timeout. Worker map sang `render_jobs.error_code`; chỉ 4/5 có thể retry.

**Hậu kiểm** (backend, ffprobe): 1080×1920, 30fps, duration trong dải 60–90s (cấu hình), có audio track.

## 3. FastAPI ↔ Vue (video)
- `GET /projects/{p}/video-spec` trả spec dùng cho preview (asset trả dưới dạng signed URL; **khác** spec lưu cho render).
- `RenderJob` DTO: `id, status, progressPct, errorCode, errorMessage, output?{assetId, durationMs, sizeBytes}, createdAt`.
- Trạng thái realtime qua SSE `job.updated`.

## 4. Preview (Vue)
- `@remotion/player` với cùng composition và spec (assets qua signed URL, same-origin/CORS hợp lệ).
- Preview là gần đúng; kết quả cuối là MP4 render server-side (Chromium) — có kiểm tra regression bằng snapshot frame cho mỗi template.

## 5. Quản lý template
- `video_templates.engine_template_key` ↔ composition id trong engine; mỗi template có `descriptor.json` (layouts hỗ trợ, tham số, version) trong `packages/video-contracts`.
- Fixture mẫu hợp lệ/không hợp lệ cho từng schemaVersion nằm trong `packages/video-contracts/fixtures`, dùng cho test cả 3 phía.

## 6. Kiểm thử contract
- Python: test mọi fixture hợp lệ parse được, fixture lỗi bị từ chối.
- Engine: test render 1 fixture ngắn (smoke) trong CI.
- CI: sinh lại types từ OpenAPI/JSON Schema; fail nếu có diff chưa commit.
