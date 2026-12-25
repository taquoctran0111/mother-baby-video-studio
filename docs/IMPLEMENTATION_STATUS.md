# Implementation Status

> Đọc file này ĐẦU TIÊN mỗi task. Cập nhật sau mỗi task/giai đoạn.

## Giai đoạn hiện tại
**P0 — Foundation** (hoàn thành; không chuyển sang P1).

## Module đã hoàn thành
| Hạng mục | Trạng thái |
|---|---|
| Bộ tài liệu kiến trúc (12 file trong `docs/`) | Hoàn thành |
| Skeleton monorepo và cấu hình dev | Hoàn thành |
| Docker Compose: PostgreSQL, Redis, API, Web, Celery, Beat | Hoàn thành |
| FastAPI health check và test mẫu | Hoàn thành |
| Remotion video demo | Hoàn thành |

Chưa hoàn thành P1 trở đi.

## Module chưa làm
Toàn bộ: Foundation (P0), Core/Channels (P1), Content (P2), AI backbone/Research/Script (P3), Assets (P4), Video Engine/Render (P5), Publishing thủ công (P6), Cost (P7), Analytics/Publishing tự động (P8), Monetization (P9), Hardening (P10).

## Quyết định kiến trúc (chi tiết: ARCHITECTURE.md §3)
- Monorepo: `apps/{web,api,video-engine}`, `packages/{shared-types,video-contracts,design-tokens}`; JS dùng pnpm workspaces, Python dùng uv.
- Celery worker nằm trong `apps/api` (điều chỉnh so với đề xuất ban đầu; lý do: dùng chung model/service).
- Channel là biên cô lập: `channel_id` bắt buộc + FK tổng hợp + `ChannelContext` + route `/channels/{channelId}/...`.
- Contract: OpenAPI → `shared-types`; JSON Schema → `VideoSpec`.
- Remotion chạy qua CLI subprocess từ render worker; engine không truy cập DB/mạng.
- State machine project + cổng duyệt bắt buộc (script, asset, video); không auto-approve.
- Ảnh AI không chứa chữ; chữ tiếng Việt render bằng Remotion.
- SSE cho trạng thái job; JWT + refresh xoay vòng; tiền `NUMERIC` + currency.
- MVP đăng bài thủ công; tự động đăng ở P8.

## Quyết định đã chốt (2026-12-25)
| # | Vấn đề | Quyết định |
|---|---|---|
| 1 | SQLAlchemy | Async cho API; Celery dùng session sync riêng |
| 2 | Refresh token | Cookie HttpOnly + Secure + SameSite (cần xử lý CSRF) |
| 3 | Giấy phép Remotion | Chủ dự án xác nhận không cần license thương mại với quy mô hiện tại; xem lại nếu quy mô/điều khoản thay đổi (R7) |
| 4 | Voice miền Bắc | Thử nghiệm vài voice ElevenLabs ở P4 rồi chọn |
| 5 | Research | Crawl allowlist nguồn uy tín (WHO, UNICEF, Bộ Y tế…), **không dùng search API**; `ResearchProvider.search` thành tìm trong allowlist/sitemap/danh sách URL seed |
| 6 | Triển khai | Chạy local trên máy cá nhân (docker-compose); không cần TLS/secret manager ở giai đoạn này |
| 7 | Storage | Local filesystem; giữ `StorageProvider` interface, **không** dựng MinIO/S3 |
| 8 | Ngôn ngữ UI | Chỉ tiếng Việt (không i18n) |

## Vấn đề còn mở
Không còn vấn đề chặn P0. Lưu ý theo dõi: chất lượng giọng miền Bắc (P4), độ phủ của crawl allowlist (P3).

## Kết quả kiểm tra P0
| Kiểm tra | Kết quả |
|---|---|
| `docker compose config` | Pass |
| Docker: PostgreSQL | Healthy |
| Docker: Redis | Healthy |
| Docker: API `/health/live` và `/health/ready` | Pass, trả `{"status":"ok","database":"ok","redis":"ok"}` |
| Docker: Web | HTTP 200 tại `http://localhost:4173` |
| Celery worker `inspect ping` | Pass, trả `pong` |
| API pytest | 2 tests passed |
| API ruff | Pass |
| API mypy strict | Pass |
| pnpm typecheck/build | Pass |
| pnpm lint | Pass |
| Remotion demo | Pass, `out/demo.mp4` đã render bằng 90 frame |

## Vấn đề đang tồn tại
- Máy phát triển không có `ffprobe` trong `PATH`, nên chưa thể dùng lệnh ffprobe ngoài Docker để xác nhận codec/kích thước MP4. Remotion đã render MP4 thành công với composition cấu hình 1080×1920 @30fps.

## Bước tiếp theo
1. Bạn review bộ tài liệu lần cuối.
2. Sau khi duyệt: thực hiện **P0 — Foundation** (task nhỏ đầu tiên: khởi tạo monorepo + docker-compose + health endpoint + CI lint/typecheck).

## Nhật ký
| Ngày | Thay đổi |
|---|---|
| 2026-12-25 | Tạo bộ tài liệu thiết kế ban đầu (chưa có code) |
