# Implementation Status

> Đọc file này ĐẦU TIÊN mỗi task. Cập nhật sau mỗi task/giai đoạn.

## Giai đoạn hiện tại
**P3–P5 MVP** (P3/P4 vẫn cần nghiệm thu database tích hợp và
provider live theo [test plan P3/P4](TEST_CASES_P3_P4.md)).

## Module đã hoàn thành
| Hạng mục | Trạng thái |
|---|---|
| Bộ tài liệu kiến trúc (12 file trong `docs/`) | Hoàn thành |
| Skeleton monorepo và cấu hình dev | Hoàn thành |
| Docker Compose: PostgreSQL, Redis, API, Web, Celery, Beat | Hoàn thành |
| FastAPI health check và test mẫu | Hoàn thành |
| Video Rendering Engine: spec, preview, render worker, metadata/cost, review | MVP |
| Content Studio: projects/ideas, research sources, claims, immutable scripts/scenes, review gate | MVP |
| AI jobs qua Celery và provider contracts | MVP |
| Asset/Voice Studio: scene assets, audio, subtitles, usage/cost, review | MVP |

P1 còn các hạng mục audit/contract được ghi bên dưới; P2 project/idea và P3 content workflow
đã có phần triển khai nền tảng để mở Content Studio.

## Tiến độ multi-channel
- Có migrations, models, CRUD API, validate Pydantic, kiểm tra membership/role và audit
  thay đổi channel/cấu hình/thành viên.
- Bootstrap CLI tạo một owner và kênh Mother & Baby Health trên database trống; có
  đăng nhập, JWT ngắn hạn, refresh token xoay vòng, CSRF và giới hạn đăng nhập bằng Redis.
  Chưa mở đăng ký công khai hay quản trị user; lựa chọn hiện tại là một user.
- Script seed riêng tạo owner và cấu hình channel thử nghiệm qua ChannelService, chỉ trên
  database trống; yêu cầu cấu hình voice profile ElevenLabs thật trước khi tạo audio.
- Web có danh sách, selector, dashboard, tạo/sửa channel và cài đặt brand/content/voice/
  template/social. URL là nguồn channel hiện tại; đổi channel không dùng lại form cũ.
- Có thể sao chép cấu hình từ channel được phép đọc, không sao chép members/social.
  Social account chỉ lưu metadata đăng thủ công, chưa nhận token hoặc kết nối OAuth.
  Chưa có system video template; template thuộc riêng một channel.
- Có unit/integration test cho xác thực, role, hai channel và chống tham chiếu chéo.
  P1 chưa đóng: cần review acceptance criteria, audit đăng nhập/thất bại và sinh contract
  OpenAPI/shared types tự động theo thiết kế trước khi coi giai đoạn hoàn tất.

## Module chưa làm
- P1: audit đăng nhập/thất bại và sinh contract OpenAPI/shared-types chưa hoàn tất.
- P3: chưa cấu hình LLM provider ngoài; script provider mặc định chỉ lắp ghép claims đã duyệt.
- P4: code path và test mock đã triển khai; live provider/DB acceptance còn chờ.
- P5: đã có trạng thái video suy ra và gate kiểm tra video được duyệt; project state
  machine/publishing task hoàn chỉnh thuộc P6. Cần nghiệm thu với dữ liệu, provider
  và cấu hình triển khai thực tế trước khi dùng sản xuất.
- P6–P10: chưa triển khai.

## Quyết định kiến trúc (chi tiết: ARCHITECTURE.md §3)
- Monorepo: `apps/{web,api,video-engine}`, `packages/{shared-types,video-contracts,design-tokens}`; JS dùng pnpm workspaces, Python dùng uv.
- Celery worker nằm trong `apps/api`; content tasks dùng asyncio + AsyncSession để tái sử dụng service cùng API.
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
| 1 | SQLAlchemy | API async; worker task đồng bộ gọi service qua `asyncio.run` và AsyncSession dùng chung |
| 2 | Refresh token | Cookie HttpOnly + Secure + SameSite (cần xử lý CSRF) |
| 3 | Giấy phép Remotion | Chủ dự án xác nhận không cần license thương mại với quy mô hiện tại; xem lại nếu quy mô/điều khoản thay đổi (R7) |
| 4 | Voice miền Bắc | Thử nghiệm vài voice ElevenLabs ở P4 rồi chọn |
| 5 | Research | Crawl allowlist 4 nguồn Việt Nam (Viện Dinh dưỡng, UNICEF Việt Nam, WHO Việt Nam, Bệnh viện Nhi Trung ương), **không dùng search API**; `ResearchProvider.search` thành tìm trong allowlist/sitemap/danh sách URL seed |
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

## Content Studio MVP — giới hạn hiện tại
- Research crawl URL seed từ Viện Dinh dưỡng, UNICEF Việt Nam, WHO Việt Nam và Bệnh viện Nhi Trung ương,
  kiểm tra HTTPS/allowlist/public DNS, chặn redirect,
  chỉ nhận HTML và giới hạn 1 MB; candidate claim trích nguyên văn và luôn chờ review.
- Script provider mặc định yêu cầu 6–10 claims đã xác nhận và nội dung đủ 60–90 giây; không gọi
  LLM bên ngoài hay tự tạo medical claim. User chỉnh sửa scene tạo version mới.
- Chỉ reviewer mới duyệt claim/script; assets chỉ nhận project đã approved.
- Cần chạy migration trên PostgreSQL, kiểm thử tích hợp Celery/DB và thêm adapter LLM có cấu hình
  trước khi đánh dấu toàn bộ P3 production-ready.

## P4 — Asset & Voice Studio (MVP implementation)
- Migration/model/API cho assets, channel voice profile (giới tính/vùng giọng), subtitle tracks,
  provider usage và production costs; khóa ngoại tổng hợp giữ asset/audio/subtitle trong cùng
  channel/project.
- OpenAI Images tạo PNG 9:16 theo palette và visual brief; prompt cấm chữ/logo, tránh hướng dẫn
  y khoa không có căn cứ; asset mới chờ reviewer. ElevenLabs TTS tạo WAV + character alignment
  từng scene, chỉ dùng profile được khai báo nữ/miền Bắc/tiếng Việt.
- Local storage hỗ trợ PNG/WAV có cấu trúc hợp lệ, giới hạn byte, checksum; upload yêu cầu ghi
  license/ownership note. API hỗ trợ preview có xác thực, review asset, sửa cue thủ công, retry
  tường minh và usage/cost snapshot cho từng lần gọi.
- Web có Asset Library theo project, Image/Voice Generation Panel theo scene, audio preview,
  subtitle editor, scene review và danh sách lỗi/chi phí. Tạo lại một scene không tạo lại video
  hoặc các scene khác.
- Provider thật **không được gọi** khi thiếu API key hoặc đơn giá cấu hình rõ ràng. Unit/mock
  end-to-end và Alembic offline SQL đã kiểm tra; môi trường PostgreSQL local từ chối xác thực,
  vì vậy migration chưa chạy trên DB thật. Chưa nghe/duyệt mẫu ElevenLabs thực tế để xác minh
  chất giọng miền Bắc; metadata giới tính/vùng giọng hiện do operator khai báo.
- P4 code path đã triển khai; nghiệm thu live còn cần cấp provider credentials/giá, chạy migration
  trên DB của ứng dụng, tạo sample audio và reviewer xác nhận chất lượng/medical safety.

## Bước tiếp theo
1. Nghiệm thu P5 bằng dữ liệu đã duyệt, chi phí và môi trường triển khai thực tế;
   tích hợp cổng publish và project-level video state khi triển khai P6.
2. Cấu hình API keys và đơn giá provider; chạy migration/integration tests trên PostgreSQL thật.
3. Nghe sample ElevenLabs tiếng Việt miền Bắc và reviewer xác nhận trước khi dùng sản xuất.
4. Hoàn thiện adapter LLM có schema validation; giữ nguyên cổng claim/source review.
5. Đóng các acceptance criteria P1 còn thiếu.

## P5 — Video Rendering Engine (MVP)
- Composition Remotion tái sử dụng, VideoSpec/schema, logo/theme/CTA, subtitles,
  narration và nhạc nền; preview Vue dùng cùng composition.
- Render job có snapshot spec/checksum, fingerprint engine, trạng thái, progress,
  retry có giới hạn, output MP4, ffprobe, review và chi phí tùy cấu hình.
- Worker riêng qua Celery và local storage; web nhận tiến độ qua SSE có xác thực. Các cổng
  script/asset phải được đáp ứng; video chưa tự được duyệt hoặc xuất bản.
- Đã kiểm tra migration trên PostgreSQL tách biệt, render 60 giây từ asset đã duyệt
  và luồng API → Redis → Celery → tải MP4 có xác thực, kèm chi phí cấu hình thử.
- Image web build và kiểm tra cấu hình Nginx; image render chạy smoke test MP4
  H.264/AAC và có fingerprint engine khớp với máy host.
- Có hủy render hợp tác, trạng thái video và gate cho P6; đã kiểm tra hủy thực tế qua
  API/Celery. CI kiểm tra types sinh từ schema, smoke MP4 và snapshot chữ tiếng Việt.

## Nhật ký
| Ngày | Thay đổi |
|---|---|
| 2026-12-25 | Tạo bộ tài liệu thiết kế ban đầu (chưa có code) |
| 2026-12-26 | Bắt đầu multi-channel: schema, migration và kiểm thử cô lập ở tầng dữ liệu; chưa hoàn thành API/UI |
| 2026-12-26 | Content Studio MVP: projects, research jobs, sources/claims, versioned scripts/scenes, medical review và Vue editor |
| 2026-12-26 | Thêm auth, bootstrap, channel CRUD, phân quyền, sao chép cấu hình và giao diện multi-channel |
| 2026-12-26 | P4 Asset & Voice Studio: provider contracts, per-scene jobs, local media storage, subtitle editor, review và cost ledger |
