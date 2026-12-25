# Roadmap

Mỗi giai đoạn: phạm vi nhỏ, kiểm chứng được, có acceptance criteria (AC). Không chuyển giai đoạn khi AC chưa đạt và chưa được review.

## P0 — Foundation
**Phạm vi:** monorepo (pnpm + uv), skeleton web/api/video-engine, docker-compose (postgres, redis), lint/format/typecheck, CI, `.env.example`, README, health endpoint, logging, error handler, Alembic init.
**AC:**
- `docker compose up` chạy postgres, redis, api (`/health/ready` OK), web (trang trống).
- CI chạy lint + typecheck + test mẫu pass.
- Không có `any`; ESLint/ruff/mypy cấu hình và pass.
- Quyết định sync/async SQLAlchemy được ghi vào docs.

## P1 — Core & Multi-channel
**Phạm vi:** users/auth, channels, members, brand_profiles, channel_settings, audit_logs; `ChannelContext`, `require_channel_role`; web: login, layout (sidebar + header + ChannelSelector), Channel Management, seed kênh Mother & Baby.
**AC:**
- Migration 0001 up/down pass.
- Test: user không phải member bị chặn trên mọi route channel; repository không rò rỉ chéo channel.
- Đổi channel trên UI làm mọi dữ liệu hiển thị thuộc channel mới (test store/composable).
- Audit log ghi tạo/sửa channel, đổi member.
- Loading/empty/error state có ở các page.

## P2 — Content Studio (thủ công)
**Phạm vi:** categories, projects, state machine đầy đủ (chưa AI), script_versions bất biến, scenes, review_decisions; UI ideas, script editor, scenes.
**AC:**
- Test toàn bộ bảng chuyển trạng thái (hợp lệ/không hợp lệ); không thể nhảy qua cổng duyệt.
- Script version approved không sửa được; sửa tạo version mới.
- FK tổng hợp chặn tham chiếu chéo channel (test DB).

## P3 — AI backbone, Research & Script
**Phạm vi:** provider interfaces + OpenAI text + Fake adapter; Celery/Redis; ai_jobs/job_logs/SSE; retry/cancel; research (SafeHttpClient, crawl allowlist nguồn uy tín, không dùng search API; sources, claims); Script Agent; QC rule-based; provider_usage_records; prompt_templates; settings providers (key mã hóa).
**AC:**
- Job: queued→running→succeeded/failed, retry/cancel, idempotency hoạt động (test với Fake provider).
- SSRF guard có test (IP nội bộ, redirect, DNS rebinding giả lập).
- Script sinh ra chỉ qua khi mọi claim có nguồn; claim không nguồn chặn duyệt.
- Usage + chi phí ghi cho mỗi lần gọi provider.
- API key không lộ trong response/log (test).

## P4 — Asset Studio
**Phạm vi:** StorageProvider (local filesystem), upload an toàn, Image Agent (OpenAI), Voice Agent (ElevenLabs), voice_profiles, Subtitle Timing, asset library/tái sử dụng, Asset review.
**AC:**
- Upload: từ chối sai magic bytes/quá dung lượng (test).
- Mỗi scene sinh được ảnh + audio + cues; retry theo scene.
- Giọng đọc miền Bắc được kiểm thử mẫu và duyệt thủ công (ghi vào status).
- Chi phí image/TTS được ghi.

## P5 — Video Engine & Render
**Phạm vi:** `video-contracts` (JSON Schema, fixtures), `design-tokens`, template `infographic-v1` (5 layout), CLI, VideoSpecBuilder, render_jobs/outputs, render worker, preview Player, Video review.
**AC:**
- Fixture hợp lệ render được MP4 1080×1920 @30fps; ffprobe xác nhận (smoke test).
- Spec không hợp lệ bị từ chối ở cả Pydantic và engine.
- Progress hiển thị realtime; retry/cancel render hoạt động; thư mục tạm được dọn.
- Dấu tiếng Việt hiển thị đúng (snapshot frame).

## P6 — Publishing thủ công & Approval
**Phạm vi:** publishing_tasks, published_videos (manual), export/download, caption/hashtags, social_accounts (không tự đăng), lịch đăng (nhắc).
**AC:**
- Chỉ project APPROVED mới tạo được publishing task (test).
- Đánh dấu đã đăng → project PUBLISHED; lịch sử hiển thị đúng channel.

## P7 — Cost Management
**Phạm vi:** production_costs, fx_rates, chi phí render/storage/manual review, báo cáo cost/video, cost/channel, ngân sách.
**AC:**
- Test tính cost per video/channel khớp dữ liệu mẫu (kể cả nhiều tiền tệ).
- Vượt ngân sách chặn job mới (`BUDGET_EXCEEDED`).

## P8 — Analytics & Publishing tự động
**Phạm vi:** video_metrics, snapshots, sync tasks (beat), adapter YouTube trước (API dễ hơn), sau đó Meta/TikTok tùy duyệt API; dashboard analytics.
**AC:**
- Sync metrics idempotent; token social mã hóa; lỗi nền tảng có retry/log.
- So sánh nền tảng, tỷ lệ xem hết hiển thị đúng.

## P9 — Monetization
**Phạm vi:** affiliate, sponsor, digital products, revenue_transactions, profit per video/channel.
**AC:** Test profit = revenue − cost; dashboard tổng hợp đúng; quyền xem doanh thu chỉ owner.

## P10 — Hardening & Production
RLS tùy chọn, rate limit, backup/restore, observability, security review, tối ưu render, tài liệu deployment, e2e Playwright.
**AC:** checklist SECURITY.md đạt; deploy thử từ đầu theo tài liệu; load test render song song.

## Phụ thuộc giai đoạn
`P0 → P1 → P2 → P3 → P4 → P5 → P6 → (P7, P8) → P9 → P10`. P7 có thể làm song song một phần với P5–P6 (usage đã ghi từ P3).

## Rủi ro kỹ thuật & phương án

| # | Rủi ro | Mức | Xử lý |
|---|---|---|---|
| R1 | Rò rỉ dữ liệu chéo channel | Cao | `channel_id` bắt buộc, `ChannelContext`, FK tổng hợp, test IDOR tự động, RLS (P10) |
| R2 | AI bịa thông tin/nguồn y tế | Cao | Chỉ trích từ văn bản đã fetch, claim↔source bắt buộc, QC, cổng duyệt người, disclaimer |
| R3 | Ảnh AI lỗi chữ tiếng Việt | Cao | Ảnh không chứa chữ; chữ render bằng Remotion |
| R4 | TTS giọng miền Bắc không đạt / sai phát âm thuật ngữ y tế | Trung bình | Thử nhiều voice, từ điển phát âm/SSML, duyệt mẫu, provider thay thế qua interface |
| R5 | Lệch phụ đề–audio | Trung bình | Alignment từ TTS/forced alignment; TTS theo scene; chỉnh tay |
| R6 | Render nặng, chậm, hao RAM; Chromium trong Docker | Trung bình | Queue riêng + concurrency thấp, timeout, image Docker chuẩn Remotion, tối ưu asset; scale worker ngang |
| R7 | Giấy phép Remotion | Thấp | Chủ dự án xác nhận không cần license ở quy mô hiện tại; xem lại nếu quy mô thay đổi; engine cô lập sau CLI để thay thế được |
| R8 | API đăng bài (TikTok/Meta) cần duyệt/giới hạn | Trung bình | MVP đăng thủ công; adapter tách; bắt đầu từ YouTube |
| R9 | Chi phí AI vượt kiểm soát | Trung bình | Usage record từ P3, ngân sách, cache, tái sử dụng asset, Fake provider cho dev/test |
| R10 | SSRF / prompt injection từ nguồn web | Cao | SafeHttpClient, allowlist, tách dữ liệu khỏi chỉ thị, validate schema output |
| R11 | Lộ API key/token | Cao | Mã hóa, không log, masked, secret manager, gitleaks |
| R12 | Job treo / chạy trùng | Trung bình | Idempotency, `acks_late`, stale reaper, timeout, trạng thái DB là nguồn sự thật |
| R13 | Lệch contract Vue–API–Remotion | Trung bình | Sinh types từ OpenAPI/JSON Schema, CI kiểm diff, fixtures dùng chung |
| R14 | Bản quyền ảnh/nhạc | Trung bình | Chỉ ảnh AI/own upload, nhạc license rõ, `license_note` trên asset |
| R15 | Over-engineering làm chậm MVP | Trung bình | Chia giai đoạn, YAGNI, mỗi giai đoạn có AC; tách service/queue khi thật cần |
| R16 | Thay đổi policy nền tảng với nội dung AI/sức khỏe | Thấp–TB | Nhãn AI-assisted, tuân thủ guideline, duyệt thủ công |
