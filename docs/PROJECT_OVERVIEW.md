# Project Overview — Mother & Baby Health Video Studio

## 1. Mục tiêu
Nền tảng **Semi-Automated AI Video Production Studio** đa kênh (multi-channel): quản lý toàn bộ vòng đời video ngắn, từ ý tưởng → nghiên cứu → kịch bản → asset → render → kiểm duyệt → xuất bản → phân tích → doanh thu/chi phí.

"Semi-automated" nghĩa là AI sinh nội dung, **con người luôn duyệt** ở các cổng bắt buộc (script, asset, video). Không có đường tắt bỏ qua kiểm duyệt.

## 2. Phạm vi giai đoạn đầu
- Kiến trúc hỗ trợ N kênh; **vận hành 1 kênh**: Mother & Baby Health.
- Video: 60–90s, 9:16, 1080×1920, 30 FPS, infographic, giọng nữ miền Bắc, tiếng Việt.
- Nền tảng đích: TikTok, Facebook Reels, YouTube Shorts (MVP: xuất MP4 + ghi nhận đăng thủ công; tự động đăng ở giai đoạn sau).
- Một người dùng chính (operator/reviewer). Không làm multi-tenant SaaS trong MVP, nhưng schema/authorization không được cản trở việc này.

## 3. Phi mục tiêu (MVP)
- Multi-tenant SaaS, billing, phân quyền doanh nghiệp phức tạp.
- Tự động đăng bài lên nền tảng (phụ thuộc duyệt API của TikTok/Meta).
- Tạo video hoàn toàn tự động không qua duyệt.
- Lời khuyên chẩn đoán/điều trị cá nhân hóa.

## 4. Nguyên tắc cốt lõi
1. **Channel là biên cô lập dữ liệu**: mọi dữ liệu nghiệp vụ thuộc đúng một channel.
2. **Human-in-the-loop** bắt buộc cho nội dung sức khỏe.
3. **Provider độc lập**: text/image/TTS/research thay thế được qua interface + cấu hình.
4. **Render tách biệt**: Remotion chỉ nhận JSON (VideoSpec) và asset, không biết DB/nghiệp vụ.
5. **Mọi tác vụ bất đồng bộ** có trạng thái, log, retry, chi phí.
6. **Truy xuất nguồn**: mọi claim y tế gắn với `source`.
7. Phát triển theo giai đoạn, mỗi giai đoạn có acceptance criteria và test.

## 5. Actors
| Actor | Mô tả |
|---|---|
| Owner | Toàn quyền trên channel, cấu hình provider, xem doanh thu |
| Editor | Tạo/sửa project, script, asset, render |
| Reviewer | Duyệt script/asset/video (có thể trùng Editor ở MVP) |
| Viewer | Chỉ xem, analytics |
| System (Celery) | Thực thi job AI/render, đồng bộ metrics |

## 6. Bản đồ tài liệu
| File | Nội dung |
|---|---|
| ARCHITECTURE.md | Kiến trúc tổng thể, monorepo, runtime, quyết định |
| DATABASE_DESIGN.md | Entity, quan hệ, quy tắc cô lập channel, lộ trình migration |
| MODULE_DESIGN.md | Module backend/frontend, trách nhiệm, phụ thuộc |
| VIDEO_WORKFLOW.md | State machine project/job, cổng duyệt |
| AI_WORKFLOW.md | Agent, provider, guardrails nội dung y tế |
| API_DESIGN.md | Quy ước API, endpoint theo module |
| VIDEO_CONTRACTS.md | Contract Vue ↔ FastAPI ↔ Remotion |
| CODING_STANDARDS.md | Chuẩn code, test, git |
| SECURITY.md | Mô hình đe dọa và biện pháp |
| ROADMAP.md | Giai đoạn, acceptance criteria, rủi ro |
| IMPLEMENTATION_STATUS.md | Trạng thái hiện tại (đọc đầu tiên mỗi task) |

## 7. Thuật ngữ
- **Project**: một video (1 ý tưởng → 1 video) thuộc 1 channel.
- **Script version**: phiên bản kịch bản bất biến; chỉnh sửa tạo version mới.
- **Scene**: đơn vị phân cảnh (narration + visual + caption).
- **VideoSpec**: JSON mô tả video đầu vào cho Remotion.
- **Job**: tác vụ bất đồng bộ (`ai_jobs`, `render_jobs`).
