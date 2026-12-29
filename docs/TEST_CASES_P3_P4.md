# Test cases — P3 Content & Research và P4 Asset & Voice

## 1. Phạm vi và nguyên tắc

Đây là bộ test case cốt lõi để nghiệm thu luồng Content/Research/Script (P3) và
Asset/Voice/Subtitle (P4). Các case không phải kết quả đã chạy; ghi trạng thái
`Pass`, `Fail`, `Blocked` hoặc `Not Run`, kèm job ID/response hoặc ảnh đã che dữ liệu
nhạy cảm.

- Chỉ chạy trên database và tài khoản **test riêng**. Không bootstrap, migrate,
  xóa dữ liệu hoặc thử quyền trên database production.
- Unit tests dùng provider mock, không cần API key và không gọi dịch vụ tính phí.
- P3 live research truy cập URL HTTPS do người dùng cung cấp trên allowlist
  `viendinhduong.vn`, `unicef.org/vietnam`, `who.int/vietnam`,
  `benhviennhitrunguong.gov.vn`; cần Internet nhưng không cần AI key.
- P4 live generation gọi OpenAI Images hoặc ElevenLabs và có thể phát sinh phí.
  Không chạy các case đó trước khi người vận hành cấu hình key và đơn giá hiện hành
  trong `.env` riêng **và xác nhận rõ muốn chạy live**. Không gửi key qua chat.
- Ảnh/audio và nội dung về sức khỏe vẫn cần người duyệt; test không chứng minh
  tính an toàn y khoa hoặc xác minh giọng vùng miền tự động.

## 2. Test case cốt lõi

| ID | P | Loại | Tiền điều kiện / bước chính | Kết quả mong đợi |
|---|---|---|---|---|
| P3-01 | P0 | API/UI + DB | Editor tạo project với title/topic hợp lệ; thử title/topic trống và project thuộc channel khác. | Project mới nằm ở `idea`, đúng channel; dữ liệu trống bị từ chối; channel khác không đọc hoặc sửa được project. |
| P3-02 | P0 | Unit | Kiểm tra URL HTTPS của 4 nguồn Việt Nam; thử HTTP, domain ngoài allowlist, credentials trong URL, query/fragment, DNS private hoặc hostname không resolve. | Chỉ URL allowlist, HTTPS, DNS public được nhận; các trường hợp còn lại bị từ chối trước khi fetch. |
| P3-03 | P0 | Worker/API, mock hoặc live | Tạo research job với seed URL hợp lệ; lấy job, sources và claims sau khi job kết thúc. | Job lưu trạng thái; source có excerpt; claim được trích nguyên văn và bắt đầu ở `needs_review`, không tự được hỗ trợ. |
| P3-04 | P0 | API + DB | Reviewer xác nhận claim có quote khớp chính xác excerpt trusted; thử claim thiếu source hoặc quote không khớp. | Claim hợp lệ thành `supported`; claim không có bằng chứng trusted/quote nguyên văn bị từ chối; editor không thể review. |
| P3-05 | P0 | Unit/worker | Sinh script với 6–10 claims supported, có source trusted và đủ độ dài; thử thiếu claim, claim không supported hoặc thời lượng ngoài giới hạn. | Script chỉ dùng claims đã duyệt, mỗi scene giữ tham chiếu claim; từ chối thiếu 6–10 claim hoặc không đạt 60–90 giây. Không gọi LLM ngoài. |
| P3-06 | P0 | API + DB | Tạo script version, submit, review; thử sửa version cũ, duyệt version không phải hiện hành, approve script thiếu claim supported hoặc sai thời lượng. | Chỉnh sửa tạo version mới; chỉ current draft được submit/review; chỉ reviewer approve; cổng duyệt giữ project không chuyển sang assets khi thiếu điều kiện. |
| P3-07 | P1 | API/DB | Gửi lại cùng job với cùng `Idempotency-Key`; thử dùng key đó cho project hoặc job type khác. | Request lặp cùng ngữ cảnh trả lại job cũ; dùng lại key khác ngữ cảnh bị conflict, không tạo job thứ hai. |
| P4-01 | P0 | API + DB | Với script chưa được approve, thử chuyển sang assets/tạo image hoặc voice job; sau approve, dùng scene của project khác. | Chỉ script đã duyệt mới vào asset stage; scene khác project/channel bị 404/conflict và không tạo job. |
| P4-02 | P0 | Worker, mock | Tạo image job cho một scene; worker nhận ảnh PNG giả hợp lệ. Tạo lại đúng scene hoặc scene khác. | Chỉ asset của scene được yêu cầu được thêm; lưu PNG ở storage theo channel/project; không regenerate scene khác/video; asset chờ review. |
| P4-03 | P0 | API + worker, mock | Dùng profile ElevenLabs khai báo `vi`, `female`, `northern`; thử sai provider, language, gender hoặc accent; mock TTS cho scene hợp lệ. | Profile sai bị từ chối trước provider call; profile hợp lệ tạo audio riêng scene và lưu duration/alignment. |
| P4-04 | P0 | Unit/worker | Kiểm tra prompt ảnh có màu brand và cấm chữ/logo; thử PNG/WAV hỏng, MIME sai, vượt dung lượng hoặc storage key traversal. | Prompt dùng palette và tránh chữ; file sai không được lưu/trả; file hợp lệ có checksum và nằm trong namespace channel/project. |
| P4-05 | P0 | Unit/API + DB | Tạo voice alignment rồi đọc subtitle; sửa cue thủ công hợp lệ; thử cue trống, sai thứ tự, overlap hoặc vượt duration audio. | Cue sinh theo narration/timestamp; cue thủ công được lưu nếu hợp lệ; cue không hợp lệ bị từ chối, track gắn đúng audio asset. |
| P4-06 | P0 | API + DB | Reviewer approve/reject asset; thử editor hoặc asset thuộc project/channel khác; upload thiếu license note. | Reviewer mới được quyết định; asset chéo bị 404; upload thiếu license note hoặc sai file bị từ chối. |
| P4-07 | P0 | Worker, mock | Chạy image và TTS thành công với đơn giá giả; mô phỏng provider outcome không rõ; retry job failed. | Mỗi provider call có usage riêng và cost snapshot khi giá đã cấu hình; kết quả không rõ được ghi nhận là unknown, không retry mù; retry tường minh bị chặn khi quá giới hạn. |
| P4-08 | P1 | UI/API + DB | Tạo image/audio cho hai scene, chỉnh subtitle và preview audio/ảnh; duyệt asset. | Asset Library lọc theo project; preview/edit/review phản ánh dữ liệu đã lưu; regenerate một scene không đổi asset scene còn lại. |

### Automated coverage hiện có

| Phần | Test files |
|---|---|
| P3 provider/guardrails: URL allowlist, DNS public, claim extraction, script length | `apps/api/tests/test_content_providers.py` |
| P3 channel membership/isolation | `apps/api/tests/test_channel_isolation.py`, `apps/api/tests/test_channel_api.py` |
| P4 worker image/TTS, subtitle track, cost/usage, unknown provider outcome | `apps/api/tests/test_asset_job_flow.py` |
| P4 provider contract, PNG/WAV storage validation, safe prompt | `apps/api/tests/test_asset_providers.py` |
| P4 subtitle timing và cue thủ công | `apps/api/tests/test_subtitle_timing.py` |
| P4 asset/subtitle channel-project isolation (PostgreSQL) | `apps/api/tests/test_asset_isolation.py` |

`test_asset_job_flow.py` mock provider response, nên không cần key OpenAI/ElevenLabs.
Các integration test database được bỏ qua nếu thiếu `TEST_DATABASE_URL`; test auth
channel cũng cần `TEST_REDIS_URL`.

## 3. Môi trường test dùng lại Docker Phase 2

### 3.1 Chuẩn bị database riêng

1. Đảm bảo Docker Desktop/Engine đang chạy. Từ repository root, tạo `.env` chỉ khi
   chưa có; không ghi đè `.env` đang dùng:

   ```powershell
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   ```

2. Xem lại `.env` cục bộ để bảo đảm PostgreSQL user/password khớp với container.
   Giữ các key provider trống; không cần key để chạy automated tests. Khởi động
   PostgreSQL và Redis hiện có:

   ```powershell
   docker compose up -d postgres redis
   docker compose ps
   ```

3. Tạo database **riêng** `mother_baby_test` một lần. Kiểm tra trước để tránh tạo
   trùng; thay user/database nếu `.env` của máy dùng giá trị khác:

   ```powershell
   docker compose exec postgres psql -U studio -d postgres -c "SELECT datname FROM pg_database WHERE datname = 'mother_baby_test';"
   docker compose exec postgres createdb -U studio mother_baby_test
   ```

   Chỉ chạy lệnh `createdb` nếu truy vấn chưa trả về database đó. Không dùng database
   `mother_baby` đang phục vụ app để chạy test.

### 3.2 Chạy unit/provider tests không cần DB, Redis hay key AI

Trên máy host, cài dependencies một lần nếu chưa có Python environment:

```powershell
Set-Location C:\Job\mother-baby-video-studio\apps\api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Chạy test cốt lõi P3/P4:

```powershell
python -m pytest tests\test_content_providers.py tests\test_asset_job_flow.py tests\test_asset_providers.py tests\test_subtitle_timing.py -q
```

Hoặc chạy toàn bộ backend:

```powershell
python -m pytest -q
```

Không cấu hình `TEST_DATABASE_URL`/`TEST_REDIS_URL` thì các test integration tương
ứng sẽ hiển thị `skipped`; unit tests vẫn chạy.

### 3.3 Chạy PostgreSQL/Redis integration tests

Từ cùng PowerShell session, dùng URL tới database test (host kết nối qua
`localhost`; dùng đúng password trong `.env`):

```powershell
Set-Location C:\Job\mother-baby-video-studio\apps\api
$env:TEST_DATABASE_URL = "postgresql+asyncpg://studio:studio_dev_password@localhost:5432/mother_baby_test"
$env:TEST_REDIS_URL = "redis://localhost:6379/0"
python -m pytest -q
```

Fixture tạo schema ngẫu nhiên và rollback transaction sau test. Không đặt
`TEST_DATABASE_URL` về database thật hoặc database đang chạy app. Nếu chỉ chạy các
test DB, có thể chọn:

```powershell
python -m pytest tests\test_asset_isolation.py tests\test_channel_isolation.py tests\test_channel_api.py -q
```

### 3.4 Chạy migrations và UI/API manual test trên test stack

Muốn test UI/API/Celery end-to-end, hãy cấu hình riêng `.env` để các service API và
worker trỏ tới `mother_baby_test` (host nội bộ Compose là `postgres`; giữ nguyên
`REDIS_URL=redis://redis:6379/0`). Đảm bảo các container `api`, `worker-ai`, `web`
không kết nối database dev/prod trước khi khởi động.

```powershell
docker compose up -d --build postgres redis
docker compose exec postgres psql -U studio -d postgres -c "SELECT datname FROM pg_database WHERE datname = 'mother_baby_test';"
docker compose up -d --build api worker-ai web
docker compose exec api alembic -c apps/api/alembic.ini upgrade head
docker compose exec api python -m app.bootstrap --email p3p4-owner@example.test --name "P3 P4 Test Owner"
```

Bootstrap chỉ chạy một lần trên database test trống và yêu cầu nhập password. Sau đó
mở web/API theo [README](../README.md#địa-chỉ), tạo project và đi theo P3-01 → P3-06,
approve script, rồi thực hiện P4-01 → P4-08. Research live chỉ chọn URL public trên
allowlist. Nếu chỉ chạy mock/unit, bỏ qua bước bật API/worker/web và không cần key.

Các test API chạy bằng `pytest` trên host không cần migration; fixture tạo schema
tạm từ SQLAlchemy models. Lệnh migration phía trên dành cho kiểm tra migration và
manual stack trên **database test**.

## 4. External provider và chi phí — cần xác nhận trước

- **Không cần API key** cho test mock/unit hiện có.
- **P3 research live:** có request HTTP tới URL nguồn allowlist. Không có AI charge,
  nhưng cần Internet và website nguồn sẵn sàng.
- **P4 live image:** cần `OPENAI_API_KEY` và `OPENAI_IMAGE_COST_USD`.
- **P4 live voice:** cần `ELEVENLABS_API_KEY` và
  `ELEVENLABS_COST_PER_1000_CHARS_USD`; cần người nghe mẫu để xác nhận chất giọng.

Chỉ bật provider test sau khi chủ vận hành tự cấu hình key và đơn giá trong `.env`
không commit, rồi xác nhận rõ việc gọi provider thật. Không dùng key giả của unit test
để gọi dịch vụ thật.
