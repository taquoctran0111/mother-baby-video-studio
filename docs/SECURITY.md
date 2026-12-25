# Security

## 1. Tài sản cần bảo vệ
Tài khoản/phiên người dùng; API key provider; token mạng xã hội; dữ liệu theo channel; asset/video chưa phát hành; dữ liệu doanh thu.

## 2. Authentication & Session
- Mật khẩu: argon2id; chính sách độ dài tối thiểu; giới hạn đăng nhập sai (rate limit theo IP+email, khóa tạm).
- JWT access (15 phút) + refresh token xoay vòng (lưu **hash**, thu hồi được). Refresh lưu cookie `HttpOnly; Secure; SameSite=Strict` (hoặc body nếu client không dùng cookie — quyết định ở P1).
- Mọi endpoint (trừ login/health) yêu cầu auth. CORS allowlist; CSRF được xử lý nếu dùng cookie.

## 3. Authorization (backend là nguồn quyết định)
- `channel_members.role`: owner > editor > reviewer > viewer; ma trận quyền theo hành động (vd: duyệt script cần reviewer+, quản lý provider/doanh thu cần owner).
- Dependency `require_channel_role` ở mọi route channel-scoped; không tin `channelId` từ body/query.
- Chống IDOR: kiểm tra ID con thuộc channel; FK tổng hợp ở DB; test tự động "user A không truy cập channel B" cho mọi router.
- SSE/stream cũng kiểm quyền channel.
- Người duyệt phải là user thật; không có API/flag auto-approve.

## 4. Secrets & dữ liệu nhạy cảm
- Không commit secret; `.env.example` chỉ có placeholder; gitleaks trong pre-commit/CI.
- API key provider & token social lưu mã hóa (AES-GCM/Fernet) với khóa từ env/secret manager (production); hỗ trợ xoay khóa (`key_id`).
- Không trả secret qua API (chỉ masked `****abcd`), không ghi log secret/token/prompt chứa PII.
- Token social: scope tối thiểu, refresh/thu hồi được.

## 5. SSRF & fetch URL
Áp dụng cho Research fetch, tải ảnh từ provider, URL do người dùng/AI cung cấp:
- Chỉ `http/https`; chặn credential trong URL; giới hạn port (80/443).
- Resolve DNS và **chặn IP nội bộ/loopback/link-local/metadata** (10/8, 172.16/12, 192.168/16, 127/8, 169.254/16, ::1, fc00::/7…), kiểm tra lại sau mỗi redirect (giới hạn số redirect), chống DNS rebinding bằng cách kết nối tới IP đã kiểm tra.
- Timeout, giới hạn kích thước response, giới hạn content-type; chạy qua một `SafeHttpClient` duy nhất (cấm `requests/httpx` trực tiếp ở module khác — enforce bằng lint/review).
- Allowlist/denylist domain theo cấu hình research.

## 6. Upload file
- Giới hạn dung lượng theo loại (vd ảnh ≤ 10MB, audio ≤ 50MB), kiểm tra **magic bytes** (không tin Content-Type/đuôi file), allowlist MIME (png/jpg/webp, mp3/wav, ttf/otf nếu cần).
- Xử lý lại ảnh (Pillow) để loại metadata/payload; tên lưu là UUID, không dùng tên gốc làm path; chống path traversal.
- Lưu ngoài web root; phục vụ qua signed URL/stream có kiểm quyền; quét virus tùy chọn (ClamAV) ở giai đoạn hardening.
- Quota dung lượng theo channel.

## 7. Prompt injection & nội dung AI
- Nội dung fetch từ web là **dữ liệu không tin cậy**: tách khỏi system prompt, không thực thi chỉ dẫn trong nguồn; output agent luôn validate schema.
- AI không có công cụ ghi/xóa dữ liệu trực tiếp; chỉ trả dữ liệu qua service có kiểm quyền.
- Guardrail nội dung y tế (AI_WORKFLOW §3) + người duyệt trước phát hành.

## 8. Render & subprocess
- Gọi CLI engine bằng danh sách tham số (không shell string); đường dẫn do hệ thống sinh; thư mục tạm riêng mỗi job và dọn sạch.
- Engine không truy cập mạng/DB (container render không có secret, egress hạn chế).
- Giới hạn CPU/RAM/thời gian; timeout; giới hạn số render song song.

## 9. Audit log
Ghi (append-only): đăng nhập/thất bại, thay đổi member/role, tạo/sửa/xóa channel, đổi provider/key, mọi chuyển trạng thái project, approve/reject, render, publish, thay đổi doanh thu/chi phí thủ công, xóa dữ liệu. Có `actor`, `channel_id`, `entity`, `ip`, thời điểm.

## 10. Hạ tầng & vận hành
- TLS bắt buộc ở production; security headers (CSP, HSTS, X-Content-Type-Options).
- Rate limit API (Redis); giới hạn kích thước request.
- Container chạy non-root; image pinned; dependency scanning (pip-audit, npm audit) trong CI.
- Backup PostgreSQL + storage định kỳ; kiểm tra khôi phục.
- Dữ liệu cá nhân của người xem không thu thập; chỉ metrics tổng hợp.

## 11. Rủi ro còn lại & theo dõi
Xem bảng rủi ro trong ROADMAP.md (§Rủi ro). Mỗi giai đoạn rà soát checklist bảo mật liên quan trước khi đóng.
