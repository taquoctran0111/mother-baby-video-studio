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
- `GET /projects/{p}/video-spec` trả spec preview với asset ID, khác spec lưu cho render;
  web tải file có xác thực thành blob URL.
- `RenderJob` DTO gồm `id, status, progressPct, errorCode, errorMessage,
  output?{durationMs, sizeBytes, checksumSha256}, createdAt`.
- Trạng thái realtime qua SSE `job.updated`.

## 4. Preview (Vue)
- `@remotion/player` với cùng composition và spec (assets tải qua API có xác thực).
- Preview là gần đúng; kết quả cuối là MP4 render server-side (Chromium). Có snapshot
  regression chữ tiếng Việt cho template `infographic-v1` trong CI.

## 5. Quản lý template
- Mục tiêu quản lý nhiều template: `video_templates.engine_template_key` ↔ composition
  id trong engine và descriptor cho từng template. Hiện P5 chỉ nhận `infographic-v1`
  qua cấu hình video của channel; chưa tích hợp descriptor hay chọn template từ bảng.
- Fixture mẫu hợp lệ/không hợp lệ cho từng schemaVersion nằm trong `packages/video-contracts/fixtures`, dùng cho test cả 3 phía.

## 6. Kiểm thử contract
- Python: test mọi fixture hợp lệ parse được, fixture lỗi bị từ chối.
- Engine: test render 1 fixture ngắn (smoke) trong CI.
- CI kiểm tra types sinh từ JSON Schema; OpenAPI → shared types thuộc phần còn lại của P1.

## 7. P5: triển khai hiện tại

- Schema v1 nằm tại `packages/video-contracts/video-spec.schema.json`. TypeScript kiểm
  tra schema bằng Ajv; Python dùng Pydantic và JSON Schema, cùng kiểm tra timing,
  tham chiếu asset, cues và narration. Validator hiện chỉ nhận tối đa một visual ảnh
  mỗi scene. TypeScript được sinh từ schema bằng `pnpm --filter
  @mother-baby/video-contracts generate`; `check:generated` và CI phát hiện drift.
- `kind`, `animation`, `content.cta` và `scene.narration` là các trường tùy chọn.
  `scene.narration` tham chiếu audio bắt đầu tại đầu scene; không kết hợp với
  `audio.voiceover` toàn video. Nhạc được lặp; ducking theo subtitle cue khi có cue,
  nếu không thì theo khoảng narration.
- Chạy `pnpm --filter @mother-baby/video-engine dev` để preview demo trong Remotion
  Studio; `pnpm render:demo` render demo 63 giây. Demo là nội dung minh họa tiếng Anh,
  dùng âm thanh tổng hợp và hình nền tạo sẵn, không phải nội dung y khoa đã duyệt.
- Build bằng `pnpm --filter @mother-baby/video-engine build`, sau đó gọi CLI như mục 2.
  Với CLI hiện tại asset phải là file cục bộ **tương đối với thư mục chứa spec**,
  không phải URL hoặc storage key; CLI copy vào thư mục tạm trước khi render. Worker
  phải materialize asset đã được xác thực và duyệt trước khi gọi CLI.
- `GET /api/v1/channels/{channel}/projects/{project}/video-spec` trả spec preview
  với asset ID, không trả storage key. Vue tải asset có xác thực thành blob URL và dùng
  cùng composition trong `@remotion/player`; không cần signed URL. Preview là gần đúng.
- `POST .../render-jobs` tạo snapshot spec, checksum asset, fingerprint source engine,
  phiên bản và đơn giá. `GET .../render-jobs` liệt kê job; `GET .../render-jobs/{id}/events`
  phát SSE `job.updated` (Vue dùng fetch có xác thực và kết nối lại nếu gián đoạn);
  `GET .../render-jobs/{id}/file` tải MP4.
  Các POST `.../{id}/retry`, `.../{id}/rerender`, `.../{id}/approve` lần lượt thử lại
  lỗi 4/5, render lại snapshot, và ghi quyết định duyệt của reviewer.
  `POST .../{id}/cancel` yêu cầu hủy job đang chờ hoặc đang chạy; worker dừng tiến trình
  render và dọn thư mục tạm trước khi chuyển `cancelling → cancelled`. POST render nhận
  `Idempotency-Key` tùy chọn. Retry tạo job mới và giữ lịch sử lần trước.
- Worker `worker-render` xác minh quyền sở hữu/approval và checksum asset trước và sau
  render, chạy engine với timeout, kiểm tra MP4 bằng ffprobe, lưu output, thời gian,
  checksum và chi phí. Worker từ chối render lại nếu fingerprint engine hoặc nguồn
  asset không còn khớp. Chi phí là thời gian wall-clock của worker nhân đơn giá USD/phút
  đã snapshot; không cấu hình đơn giá thì chi phí là `null`. Beat đánh dấu job chạy quá
  timeout là thất bại. CLI độc lập vẫn chưa tự thực thi timeout tổng thể; worker chịu trách
  nhiệm timeout và ánh xạ exit code 5.
- Worker Docker/Linux dừng cả process group. Trên Windows, việc dừng process con của
  Chromium chưa được bảo đảm trong mọi trường hợp; dùng worker Docker để triển khai.
- Fingerprint bảo vệ version source và dependency lockfile, không cố định phiên bản
  Chromium/FFmpeg hay bảo đảm MP4 render lại giống từng byte.
- `GET .../video-status` cho trạng thái video suy ra từ job mới nhất. Trạng thái
  `approved` chỉ được trả khi reviewer đã duyệt, script/asset vẫn hợp lệ và checksum MP4
  còn khớp; nếu không còn hợp lệ thì trạng thái là `stale`.
- Khi triển khai P6, service tạo publishing task **phải** gọi
  `VideoService.require_publishable(project_id, job_id)` trong cùng transaction,
  đồng thời kiểm tra quyền publishing riêng. Gate khóa project/job/assets và từ chối
  job chưa duyệt, dữ liệu nguồn không còn hợp lệ hoặc MP4 bị mất/thay đổi. Không có
  publishing API trong P5; chỉ gọi `GET video-status` không thay thế gate này.
- Brand lấy từ channel `colors.primary`, `secondary`, `background`, `text` và
  `fonts.body`; disclaimer lấy từ brand. Có thể đặt trong object `video` của channel:
  `{"logoAssetId":"<uuid>","logoPosition":"top-right","musicAssetId":"<uuid>",
  "musicVolume":0.12,"musicDucking":true,"cta":"...","templateKey":"infographic-v1"}`.
  Logo và nhạc phải là asset đã duyệt thuộc cùng project/channel. Các field đều tùy chọn.
- Project vẫn giữ trạng thái `assets`; trạng thái video được suy ra, không ghi đè trạng
  thái duyệt script hiện tại. Các file nguồn phải còn tồn tại để render lại.
