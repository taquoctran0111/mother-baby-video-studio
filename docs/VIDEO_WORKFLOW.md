# Video Workflow

## 1. State machine của Project

```text
IDEA → RESEARCHING → SCRIPT_GENERATING → SCRIPT_REVIEW → SCRIPT_APPROVED
     → ASSET_GENERATING → ASSET_REVIEW → READY_TO_RENDER → RENDERING
     → VIDEO_REVIEW → APPROVED → PUBLISHED
```
Trạng thái phụ: `FAILED`, `CANCELLED`, `NEEDS_REVISION`.

## 2. Bảng chuyển trạng thái (nguồn sự thật cho service)

| Từ | Đến | Kích hoạt | Điều kiện |
|---|---|---|---|
| IDEA | RESEARCHING | user/start research | có topic; channel active |
| RESEARCHING | SCRIPT_GENERATING | research job thành công | ≥ N nguồn tin cậy (cấu hình, mặc định 2); fact list có |
| RESEARCHING | NEEDS_REVISION | research job xong nhưng thiếu nguồn | — |
| SCRIPT_GENERATING | SCRIPT_REVIEW | script job thành công | tạo `script_version` + scenes; QC tự động chạy |
| SCRIPT_REVIEW | SCRIPT_APPROVED | **reviewer** approve | không còn claim `unsupported`/`high risk` chưa xử lý; người duyệt ≠ hệ thống |
| SCRIPT_REVIEW | NEEDS_REVISION | reviewer reject/yêu cầu sửa | bắt buộc có comment |
| SCRIPT_APPROVED | ASSET_GENERATING | user/start assets | `current_script_version_id` đã approved |
| ASSET_GENERATING | ASSET_REVIEW | tất cả job asset (ảnh, TTS, subtitle) xong | mỗi scene có visual + audio + cues |
| ASSET_REVIEW | READY_TO_RENDER | reviewer approve asset | tất cả asset bắt buộc `approved` |
| ASSET_REVIEW | NEEDS_REVISION | reject | — |
| READY_TO_RENDER | RENDERING | user/start render | VideoSpec validate pass; snapshot vào `render_jobs` |
| RENDERING | VIDEO_REVIEW | render job thành công | output tồn tại, thông số khớp (1080×1920, 30fps, 60–90s) |
| VIDEO_REVIEW | APPROVED | reviewer approve | xem preview/final đầy đủ; checklist QC |
| VIDEO_REVIEW | NEEDS_REVISION | reject | — |
| APPROVED | PUBLISHED | có `published_video` (thủ công hoặc API) | chỉ từ APPROVED |
| NEEDS_REVISION | SCRIPT_GENERATING / SCRIPT_REVIEW / ASSET_GENERATING / READY_TO_RENDER | user chọn bước quay lại | quay về bước phù hợp với đối tượng bị reject |
| bất kỳ (trừ PUBLISHED) | CANCELLED | user | hủy job đang chạy |
| bất kỳ trạng thái *_ING | FAILED | job hết retry | lưu `failure_reason`; cho phép retry → về trạng thái *_ING |

Không có chuyển `SCRIPT_GENERATING → SCRIPT_APPROVED`, `ASSET_* → APPROVED`, v.v. Triển khai: bảng `ALLOWED_TRANSITIONS` + `ProjectWorkflowService.transition()`; chuyển không hợp lệ → `InvalidTransition` (409). Mỗi chuyển ghi `project_status_history` + audit log.

## 3. Cổng duyệt bắt buộc (không được bỏ qua)
1. **Script gate**: reviewer xác nhận kịch bản + claim/nguồn.
2. **Asset gate**: duyệt ảnh/âm thanh/phụ đề.
3. **Video gate**: duyệt video render trước khi APPROVED.
4. **Publish gate**: chỉ project APPROVED được đưa vào `publishing_tasks`.

Mọi quyết định lưu `review_decisions` (ai, lúc nào, comment). Không có cờ "auto-approve" cho nội dung sức khỏe; `approved_by` bắt buộc là user thật có role reviewer/owner.

## 4. Job lifecycle (ai_jobs, render_jobs)

```text
queued → running → succeeded
                 ↘ failed → (retry) → queued
queued/running → cancelled
```
- `attempt`/`max_attempts`; retry backoff mũ (Celery `autoretry_for` chỉ với lỗi tạm thời: timeout, 429, 5xx). Lỗi vĩnh viễn (validation, content policy) → `failed` ngay.
- Retry thủ công qua API tạo **attempt mới** (giữ log cũ).
- Idempotency: `idempotency_key` + khóa `(project_id, type)` ngăn 2 job cùng loại đang chạy.
- Job log: mỗi bước ghi `job_logs` (level, message, data).
- Task `acks_late`, `reject_on_worker_lost`; job `running` quá timeout được beat đánh dấu `failed` (stale reaper).
- Thay đổi trạng thái job phát sự kiện SSE `job.updated`.

## 5. Quy tắc phiên bản & bất biến
- Script chỉnh sửa → tạo `script_version` mới; version đã approved không sửa được. Đổi script sau approve → project về `NEEDS_REVISION`/`SCRIPT_REVIEW` và vô hiệu asset phụ thuộc (đánh dấu `stale`).
- `render_jobs.video_spec` là snapshot; render lại cần tạo job mới.
- Asset đã `approved` bị thay → trở về `generated`, project quay lại `ASSET_REVIEW`.

## 6. Pipeline render (chi tiết)
1. Service dựng `VideoSpec` từ script_version, scenes, assets, voice, subtitle, template, brand.
2. Validate theo JSON Schema; kiểm tra tất cả asset tồn tại và thuộc cùng channel.
3. Tạo `render_jobs` (queued) → Celery `render` queue.
4. Worker tải asset vào thư mục tạm, ghi `spec.json`, gọi CLI engine, đọc progress → cập nhật `progress_pct`.
5. Upload MP4 vào storage → `assets` + `render_outputs`; ffprobe kiểm tra thông số.
6. Ghi `production_costs` (render), chuyển `VIDEO_REVIEW`.
7. Dọn thư mục tạm (cả khi lỗi).

## 7. Publishing workflow
`publishing_tasks`: `draft → scheduled → publishing → published | failed | cancelled`.
- MVP: xuất MP4 + metadata (caption/hashtags), người dùng đăng thủ công, nhập URL → `published_videos(mode=manual)` → project `PUBLISHED`.
- Sau: adapter nền tảng (TikTok/Meta/YouTube), beat quét tác vụ đến hạn.
