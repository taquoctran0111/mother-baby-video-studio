# Architecture

## 1. Tổng quan

```text
┌────────────┐  HTTPS/JSON  ┌──────────────────────────────┐
│ Vue 3 SPA  │ ───────────► │ FastAPI (apps/api)           │
│ (apps/web) │ ◄─── SSE ─── │ Router → Service → Repository│
└────────────┘              └──────┬───────────┬───────────┘
                                   │           │ enqueue
                          SQLAlchemy│           ▼
                                   ▼      ┌─────────┐   ┌──────────────────────┐
                            ┌──────────┐  │ Redis   │◄─►│ Celery workers       │
                            │PostgreSQL│  │(broker) │   │ queues: ai, render,  │
                            └──────────┘  └─────────┘   │ default, sync        │
                                                        └───┬──────────┬───────┘
                          Provider interfaces ◄─────────────┘          │ subprocess (CLI)
                          (OpenAI, ElevenLabs, Search)                 ▼
                                                        ┌──────────────────────────┐
                        Object Storage ◄───────────────►│ Video Engine (Remotion)  │
                        (local filesystem)              │ VideoSpec JSON → MP4     │
                                                        └──────────────────────────┘
```

## 2. Cấu trúc monorepo

```text
mother-baby-video-studio/
├── apps/
│   ├── web/            # Vue 3 + TS + Pinia + Router + Vite
│   ├── api/            # FastAPI, Alembic, Celery tasks (cùng codebase Python)
│   └── video-engine/   # React + Remotion + CLI render
├── packages/
│   ├── shared-types/   # TS types sinh từ OpenAPI của api
│   ├── video-contracts/# JSON Schema VideoSpec + TS types + fixtures
│   └── design-tokens/  # màu, font, spacing dùng chung web + engine
├── infrastructure/{docker,scripts,deployment}/
├── docs/
├── docker-compose.yml
├── .env.example
└── README.md
```

Điều chỉnh so với đề xuất ban đầu (có lý do):
- Celery worker **nằm trong `apps/api`** (cùng package Python, chia sẻ model/service) thay vì app riêng — tránh trùng lặp code; chạy bằng entrypoint khác. Tách ra khi cần scale độc lập.
- JS dùng **pnpm workspaces**; Python dùng **uv** (hoặc pip + pyproject) trong `apps/api`. Không dùng tool monorepo nặng (Nx/Turborepo) ở MVP.

## 3. Quyết định kiến trúc (ADR rút gọn)

| # | Quyết định | Lý do |
|---|---|---|
| A1 | Channel là aggregate root cô lập dữ liệu; mọi bảng nghiệp vụ có `channel_id NOT NULL` | Yêu cầu multi-channel; chống trộn dữ liệu |
| A2 | Route lồng theo channel: `/api/v1/channels/{channelId}/...`; dependency kiểm quyền member | Authorization ở backend, không phụ thuộc UI |
| A3 | Repository **bắt buộc** nhận `ChannelContext` cho bảng channel-scoped | Không thể truy vấn quên lọc channel |
| A4 | FK tổng hợp `(channel_id, id)` giữa các bảng channel-scoped | Chặn tham chiếu chéo channel ở mức DB |
| A5 | OpenAPI là nguồn sự thật của API; sinh TS types sang `shared-types` | Tránh lệch contract Vue ↔ FastAPI |
| A6 | JSON Schema là nguồn sự thật của VideoSpec; sinh TS (engine/web) và validate bằng Pydantic ở backend | Contract FastAPI ↔ Remotion |
| A7 | Remotion chạy qua **CLI subprocess** do Celery render worker gọi; engine không truy cập DB | Tách logic render khỏi nghiệp vụ; dễ scale, cô lập crash |
| A8 | Storage abstraction (`StorageProvider`); DB lưu `storage_key`, không lưu URL tuyệt đối | Đổi local↔S3 không migrate dữ liệu |
| A9 | Provider interface + registry; cấu hình provider/model trong DB theo channel (key mã hóa) | Không hard-code provider/API key |
| A10 | State machine project trong Service, bảng transition tường minh; job có bảng riêng | Không bỏ qua cổng duyệt; audit được |
| A11 | Script version bất biến (append-only) | Truy vết, so sánh, rollback |
| A12 | Text tiếng Việt trên infographic **render bằng Remotion**, ảnh AI không chứa chữ | Model ảnh lỗi dấu tiếng Việt |
| A13 | Realtime trạng thái job qua **SSE** (fallback polling) | Đơn giản hơn WebSocket, đủ cho one-way |
| A14 | Auth: JWT access ngắn hạn + refresh token (hash trong DB); mật khẩu argon2 | Đủ cho MVP, mở rộng OIDC sau |
| A15 | Tiền tệ: `NUMERIC(14,4)` + cột `currency`; quy đổi bằng tỷ giá lưu cùng bản ghi | Tránh sai số float |
| A16 | UUID v4 (hoặc v7) cho ID; soft-delete (`deleted_at`) cho thực thể nghiệp vụ | An toàn, truy vết |
| A17 | Mọi thay đổi schema qua Alembic migration | Quy định dự án |

## 4. Phân lớp backend (`apps/api/app`)

```text
app/
├── core/          # config, security, logging, errors, db session, deps
├── modules/<name>/{router,service,repository,models,schemas}.py
├── providers/     # text, image, tts, research, storage (interface + adapters)
├── workers/       # celery app, tasks (mỏng, gọi service)
├── workflows/     # state machine, orchestration giữa module
└── main.py
alembic/  tests/
```

Quy tắc:
- **Router**: parse/validate input, gọi service, map response. Không logic nghiệp vụ, không truy cập DB.
- **Service**: nghiệp vụ, quản lý **transaction** (Unit of Work: 1 request = 1 transaction; commit ở service/boundary), phát audit log.
- **Repository**: truy vấn SQLAlchemy; không commit.
- **Celery task**: mỏng — nạp job, gọi service/provider, cập nhật trạng thái, ghi usage. Idempotent.
- Lỗi: exception domain (`DomainError`, `NotFound`, `Forbidden`, `InvalidTransition`…) → handler tập trung → JSON lỗi thống nhất (xem API_DESIGN).
- Logging có cấu trúc (JSON) kèm `requestId`, `channelId`, `jobId`.

## 5. Phân lớp frontend (`apps/web/src`)

```text
api/          # axios instance + module client (typed), interceptor auth/error
stores/       # Pinia: auth, channel (kênh hiện tại), + store theo module
composables/  # useAsyncState, useJobStatus (SSE), usePagination...
components/   # base/ (UI chung), domain/ (theo module)
pages/        # route-level, mỏng
layouts/      # AppLayout: sidebar + header + ChannelSelector
router/  types/  utils/
```

- Component chỉ trình bày; logic ở composable/store; I/O ở `api/`.
- Mọi page có 3 trạng thái: loading / empty / error.
- **Đổi channel**: `channelStore.currentChannelId` thay đổi → router giữ route con, mọi store dữ liệu theo channel được **reset** và refetch (cơ chế `resetOnChannelChange` đăng ký tập trung). Request luôn mang `channelId` trong URL; response cũ của channel trước bị bỏ (AbortController + kiểm tra channelId).

## 6. Video Engine

- `apps/video-engine`: Composition 9:16 1080×1920 30fps; mỗi template là một React composition nhận `VideoSpec`.
- CLI: `render --spec <path> --out <path> [--progress json]` → emit JSON-lines tiến độ ra stdout, exit code chuẩn.
- Asset nhận qua đường dẫn cục bộ đã được worker tải về thư mục tạm (không để engine gọi mạng/DB).
- Preview: web dùng `@remotion/player` với cùng VideoSpec + cùng template package (xem VIDEO_CONTRACTS).

## 7. Hạ tầng (docker-compose)
Chạy local trên máy cá nhân. Services: `web`, `api`, `worker-ai`, `worker-render` (có Chromium + Node), `beat` (Celery beat), `postgres`, `redis`. Storage dùng local filesystem (volume), không dựng MinIO. Biến môi trường qua `.env` (mẫu `.env.example`); secret production qua secret manager.

## 8. Cross-cutting
- **Observability**: log JSON, `requestId`, job log trong DB (`ai_jobs.logs` / bảng log nhẹ), health endpoints `/health/live|ready`.
- **Idempotency**: tạo job nhận `Idempotency-Key`; task có `jobId` + trạng thái để tránh chạy trùng.
- **Cost**: mọi gọi provider ghi `provider_usage_records` (tokens/ký tự/giây/ảnh + chi phí ước tính).
- **Extensibility**: thêm provider = thêm adapter + đăng ký; thêm template = thêm composition + descriptor; thêm kênh = dữ liệu, không đổi code.

## 9. Mở rộng tương lai (không làm MVP, không được cản trở)
Multi-tenant (thêm `organization_id` bao ngoài channel), RLS PostgreSQL, OIDC/SSO, nhiều worker render phân tán, CDN cho asset, webhooks nền tảng.
