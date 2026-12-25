# Module Design

## 1. Backend modules (`apps/api/app/modules`)

| Module | Trách nhiệm | Phụ thuộc | Giai đoạn |
|---|---|---|---|
| auth | đăng nhập, refresh, đổi mật khẩu, current user | users | P1 |
| users | CRUD user (admin) | — | P1 |
| channels | CRUD channel, members, brand, settings; `ChannelContext` + kiểm quyền | auth | P1 |
| audit | ghi/đọc audit log | — | P1 |
| content | categories, projects, ideas, state machine, script versions, scenes, review decisions | channels | P2 |
| research | sources, claims, claim_sources, kiểm tra nguồn/URL an toàn | content, providers, jobs | P3 |
| jobs | ai_jobs, job_logs, retry/cancel, SSE stream | — | P3 |
| providers | interface + adapter text/image/tts/search/storage; registry; usage recording | — | P3 |
| assets | upload (validate), image/TTS generation, subtitle timing, voice_profiles, library | jobs, providers | P4 |
| video | templates, VideoSpec builder, render_jobs, render_outputs, preview | assets, contracts | P5 |
| review | cổng duyệt script/asset/video, QC checklist | content | P2→P6 |
| publishing | social_accounts, publishing_tasks, published_videos | video | P6/P8 |
| cost | production_costs, báo cáo cost/profit | providers | P3/P7 |
| analytics | video_metrics, snapshots, sync tasks | publishing | P8 |
| monetization | affiliate, sponsor, digital product, revenue | publishing | P9 |
| settings | provider config, storage, system settings (key mã hóa) | — | P3 |

Quy tắc phụ thuộc: module chỉ gọi **service** của module khác (không repository/model trực tiếp); orchestration nhiều module đặt trong `workflows/`. Không phụ thuộc vòng.

## 2. Providers (`app/providers`)

```text
TextProvider.generate(request) -> TextResult{text/json, usage}
ImageProvider.generate(request) -> ImageResult{bytes/url, usage}
TtsProvider.synthesize(request) -> TtsResult{audio, durationMs, alignment?, usage}
ResearchProvider.search(query, filters) -> [SearchHit]; .fetch(url) -> Document
StorageProvider.put/get/delete/signed_url(key)
```
Adapter ban đầu: OpenAI (text, image), ElevenLabs (TTS), `WebResearchProvider` (search + fetch có SSRF guard). Registry chọn adapter theo `channel_settings.ai`. Mỗi adapter trả `usage` chuẩn hóa để ghi chi phí.

## 3. Frontend modules (`apps/web/src`)

| Module (route prefix) | Pages chính | Store |
|---|---|---|
| auth (`/login`) | Login | authStore |
| dashboard (`/`) | Tổng quan kênh, video, chi phí, doanh thu, top video | dashboardStore |
| channels (`/channels`) | Danh sách, tạo/sửa, tab Brand/Voice/Template/Platform | channelStore, channelSettingsStore |
| content (`/c/:channelId/content`) | Ideas, Research+Sources, Script editor, Scenes | projectStore, scriptStore |
| assets (`/c/:channelId/assets`) | Image gallery/generation, Audio, Subtitles | assetStore |
| video (`/c/:channelId/video`) | Render queue, Preview (Player), Review, Download | renderStore |
| publishing (`/c/:channelId/publishing`) | Schedule, Status, History | publishingStore |
| analytics (`/c/:channelId/analytics`) | Views, engagement, completion, platform compare | analyticsStore |
| monetization (`/c/:channelId/monetization`) | Affiliate, Sponsor, Digital, Revenue | monetizationStore |
| cost (`/c/:channelId/cost`) | Chi phí theo loại | costStore |
| settings (`/settings`) | Providers, API keys, Storage, General | settingsStore |

Route nghiệp vụ chứa `:channelId` → nguồn sự thật của channel hiện tại là URL; `ChannelSelector` điều hướng đổi param, store đồng bộ.

Component dùng chung: `AppLayout`, `ChannelSelector`, `DataTable`, `StatusBadge`, `JobStatusPanel`, `EmptyState`, `ErrorState`, `LoadingSkeleton`, `ConfirmDialog`, `FormField`.

## 4. Video engine modules (`apps/video-engine/src`)
- `compositions/` — template (vd `InfographicV1`), nhận `VideoSpec`.
- `components/` — Scene, Caption, InfographicBlock, LogoBadge, DisclaimerBar.
- `layouts/` — layout cho scene (`title-bullets`, `stat-highlight`, `comparison`, `steps`, `image-focus`).
- `lib/` — ms→frame, font loading, safe-area, validate spec (Ajv từ schema).
- `cli/` — render entrypoint, progress emitter.
- Không import từ `apps/api`; chỉ dùng `packages/video-contracts` và `packages/design-tokens`.

## 5. Ranh giới trách nhiệm tóm tắt
| Việc | Nơi làm |
|---|---|
| Validate nghiệp vụ, quyền, state | api/service |
| Gọi AI/TTS, tính chi phí | api/providers + worker |
| Dựng VideoSpec từ scenes/assets | api/video service |
| Vẽ khung hình, encode MP4 | video-engine |
| Hiển thị, tương tác, preview | web |
