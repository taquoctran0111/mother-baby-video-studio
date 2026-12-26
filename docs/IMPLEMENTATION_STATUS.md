# Implementation Status

> Đọc file này ĐẦU TIÊN mỗi task. Cập nhật sau mỗi task/giai đoạn.

## Giai đoạn hiện tại
**P1 — Core & Multi-channel** (đang triển khai, chưa hoàn thành).

## Module đã hoàn thành
| Hạng mục | Trạng thái |
|---|---|
| Bộ tài liệu kiến trúc (12 file trong `docs/`) | Hoàn thành |
| Skeleton monorepo và cấu hình dev | Hoàn thành |
| Docker Compose: PostgreSQL, Redis, API, Web, Celery, Beat | Hoàn thành |
| FastAPI health check và test mẫu | Hoàn thành |
| Remotion video demo | Hoàn thành |

Chưa hoàn thành P1 trở đi.

## Tiến độ multi-channel
- Có migrations, models, CRUD API, validate Pydantic, kiểm tra membership/role và audit
  thay đổi channel/cấu hình/thành viên.
- Bootstrap CLI tạo một owner và kênh Mother & Baby Health trên database trống; có
  đăng nhập, JWT ngắn hạn, refresh token xoay vòng, CSRF và giới hạn đăng nhập bằng Redis.
  Chưa mở đăng ký công khai hay quản trị user; lựa chọn hiện tại là một user.
- Web có danh sách, selector, dashboard, tạo/sửa channel và cài đặt brand/content/voice/
  template/social. URL là nguồn channel hiện tại; đổi channel không dùng lại form cũ.
- Có thể sao chép cấu hình từ channel được phép đọc, không sao chép members/social.
  Social account chỉ lưu metadata đăng thủ công, chưa nhận token hoặc kết nối OAuth.
  Chưa có system video template; template thuộc riêng một channel.
- Có unit/integration test cho xác thực, role, hai channel và chống tham chiếu chéo.
  P1 chưa đóng: cần review acceptance criteria, audit đăng nhập/thất bại và sinh contract
  OpenAPI/shared types tự động theo thiết kế trước khi coi giai đoạn hoàn tất.

## Module chưa làm
Core/Channels (P1) chưa hoàn thành; các giai đoạn P2–P10 chưa triển khai.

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
1. Review và hoàn thiện acceptance criteria còn thiếu của P1, gồm audit đăng nhập và contract.
2. Sau khi duyệt P1, tiếp tục các module ở P2.

## Nhật ký
| Ngày | Thay đổi |
|---|---|
| 2026-12-25 | Tạo bộ tài liệu thiết kế ban đầu (chưa có code) |
| 2026-12-26 | Bắt đầu multi-channel: schema, migration và kiểm thử cô lập ở tầng dữ liệu; chưa hoàn thành API/UI |
| 2026-12-26 | Thêm auth, bootstrap, channel CRUD, phân quyền, sao chép cấu hình và giao diện multi-channel |
