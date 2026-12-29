# Mother & Baby Health Video Studio

MVP development foundation cho nền tảng sản xuất video ngắn đa kênh bằng AI.

## Cấu trúc

- `apps/web`: Vue 3 + TypeScript + Pinia + Vite.
- `apps/api`: FastAPI async + SQLAlchemy async + Alembic + Celery.
- `apps/video-engine`: React + Remotion.
- `packages/shared-types`: type dùng chung.
- `packages/video-contracts`: contract và fixture VideoSpec.
- `packages/design-tokens`: màu và cấu hình video dùng chung.

Xem tài liệu thiết kế tại [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

## Yêu cầu chạy bằng Docker

- Docker Desktop

Node.js 24, pnpm 12 và Python 3.11+ chỉ cần khi phát triển hoặc kiểm tra trực tiếp
trên máy, không cần để chạy ứng dụng bằng Docker.

## Khởi chạy bằng Docker

Có thể quản lý build, chạy ứng dụng và tạo migration Alembic bằng một script duy nhất:

```powershell
# Build image mới, áp dụng migration hiện có và khởi động toàn bộ dịch vụ
.\infrastructure\scripts\manage.ps1 -Action all

# Chỉ build image
.\infrastructure\scripts\manage.ps1 -Action build

# Chỉ khởi chạy dịch vụ
.\infrastructure\scripts\manage.ps1 -Action dev

# Tạo migration tự động từ thay đổi SQLAlchemy model, copy file về máy và áp dụng
.\infrastructure\scripts\manage.ps1 -Action migration -MigrationMessage "add invoice table"

# Dừng dịch vụ
.\infrastructure\scripts\manage.ps1 -Action down
```

`-Action all -MigrationMessage "mo ta thay doi"` có thể build, khởi chạy và đồng thời
tạo migration trong cùng một lần chạy.

Trong PowerShell tại thư mục gốc của dự án, build một lần:

```powershell
.\infrastructure\scripts\build.ps1
```

Sau đó khởi chạy tất cả dịch vụ ở chế độ nền:

```powershell
.\infrastructure\scripts\dev.ps1
```

Script chạy PostgreSQL, Redis, API, web, worker AI, worker render và Celery beat;
tự áp dụng migration trước khi khởi chạy các dịch vụ còn lại. Các lần chạy sau
không build lại image. Sau khi thay đổi mã nguồn, Dockerfile, dependency hoặc
`WEB_API_URL`, chạy lại `build.ps1` rồi `dev.ps1`.

Nếu chưa có `.env`, script tạo file từ `.env.example`, sinh `JWT_SECRET` riêng và
đặt `AUTH_COOKIE_SECURE=false` cho HTTP local. File `.env` có sẵn không bị thay đổi:
hãy đảm bảo `JWT_SECRET` có ít nhất 32 byte, `AUTH_COOKIE_SECURE=false` khi dùng
HTTP local, `CORS_ORIGINS` chứa origin của web và `WEB_API_URL` là địa chỉ API mà
trình duyệt truy cập. Khi dùng HTTPS phải đặt `AUTH_COOKIE_SECURE=true`. Không đưa
secret hoặc API key thật vào Git.

### Khởi tạo multi-channel lần đầu

Sau khi build và khởi chạy ứng dụng, seed owner `owner@gmail.com` và cấu hình kênh
**Mother & Baby Health** trên database chưa có user hoặc channel:

```powershell
.\infrastructure\scripts\seed-mother-baby.ps1
```

Nhập và xác nhận mật khẩu được cung cấp riêng (tối thiểu 12 ký tự); mật khẩu không
được lưu trong script. Seed chạy trong một transaction và từ chối database đã có user
hoặc channel, không ghi đè hay đặt lại mật khẩu. Không chạy `-Bootstrap` trước khi seed.
Các quy tắc nội dung được lưu trong settings làm hướng dẫn, không phải tất cả đều
được hệ thống tự động thực thi; vẫn cần người kiểm duyệt. Yêu cầu giọng nữ miền Bắc
được ghi trong settings; để tạo audio cần tự cấu hình voice profile ElevenLabs với
voice ID thật, API key và đơn giá theo Asset/Voice Studio.

Hoặc dùng bootstrap tối giản, tạo owner và channel mặc định trên database trống:

```powershell
.\infrastructure\scripts\dev.ps1 -Bootstrap
```

Script yêu cầu email, tên và mật khẩu tương tác (tối thiểu 12 ký tự). Không có
đăng ký công khai hoặc màn hình tạo thêm user trong giai đoạn này. Đăng nhập tại
web bằng tài khoản vừa tạo. Không chạy bootstrap trên database đã có user hoặc channel.

Channel mới có thể dùng cấu hình mặc định hoặc sao chép thương hiệu, settings,
categories, voice profiles và video templates từ kênh mà người tạo được phép xem.
Thành viên và social account không được sao chép. Xóa channel là thao tác vĩnh viễn.
Social account chỉ lưu thông tin phục vụ đăng thủ công; chưa kết nối OAuth và
không nhận token. Không đưa API key, mật khẩu hoặc token vào các trường JSON.

### Địa chỉ

- Web: http://localhost:4173
- API docs: http://localhost:8000/docs
- API health: http://localhost:8000/health/ready
- PostgreSQL: localhost:5432
- Redis: localhost:6379

Các cổng có thể khác nếu thay đổi `.env` hoặc dùng `docker-compose.override.yml`.
Compose mặc định công bố các cổng trên mọi network interface; giới hạn truy cập
bằng firewall hoặc cấu hình bind vào localhost nếu máy có kết nối mạng khác.

Để xem trạng thái hoặc log:

```powershell
docker compose ps
docker compose logs -f
```

Để dừng (không xóa database hoặc `storage`):

```powershell
.\infrastructure\scripts\dev.ps1 -Down
```

## Kiểm tra local

```powershell
corepack pnpm install
corepack pnpm typecheck
corepack pnpm lint
corepack pnpm test
corepack pnpm build
corepack pnpm render:demo
```

Python API:

```powershell
cd apps/api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest
ruff check .
mypy app
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Các integration test channel cần PostgreSQL và Redis riêng cho thử nghiệm. Chỉ định
`TEST_DATABASE_URL` dạng `postgresql+asyncpg://...` và `TEST_REDIS_URL` dạng
`redis://...` trước khi chạy pytest. Test PostgreSQL tạo schema tạm trong transaction
và rollback khi kết thúc; test đăng nhập sử dụng Redis để kiểm tra rate limit.
Nếu thiếu biến cần thiết, các test tương ứng được bỏ qua.

Test case và hướng dẫn dựng môi trường P3/P4 bằng Docker Phase 2: [docs/TEST_CASES_P3_P4.md](docs/TEST_CASES_P3_P4.md).

### Video Studio (P5)

Sau khi migration và `worker-render` đã chạy, chuyển dự án có kịch bản đã duyệt sang
giai đoạn asset. Mỗi scene cần ảnh và audio được duyệt cùng phụ đề; tổng thời lượng
audio phải từ 60 đến 90 giây. Trong **Video Studio**, chọn dự án để xem trước, render,
theo dõi tiến độ, hủy, xem/tải MP4 và duyệt thành phẩm. Retry chỉ áp dụng cho lỗi
render hoặc timeout. Chạy `alembic upgrade head` để áp dụng migration hủy render.

Chi phí được tính theo thời gian worker thực tế và `RENDER_COST_PER_MINUTE_USD` tại
thời điểm xếp hàng. Nếu chưa cấu hình đơn giá thì chi phí được để trống, không coi
là miễn phí. Video và lịch sử render được lưu trong volume `storage`; không xóa
asset nguồn nếu còn cần render lại snapshot. Chi tiết cấu hình logo, nhạc và CTA
trong [Video Contracts](docs/VIDEO_CONTRACTS.md).

Sau khi sửa schema, chạy `corepack pnpm --filter @mother-baby/video-contracts generate`
và kiểm tra bằng `corepack pnpm --filter @mother-baby/video-contracts check:generated`.
