# AI Workflow

## 1. Pipeline

```text
Topic ─► Research Agent ─► Fact Extraction ─► Script Agent ─► QC (auto)
                                                        │
                                              [Script review - người]
                                                        ▼
        Image Agent ◄── scenes ──► Voice Agent ─► Subtitle Timing ─► [Asset review - người]
                                                        ▼
                                         VideoSpec → Remotion → [Video review - người]
```
Mỗi agent là **service độc lập** (`app/modules/<x>/agents`), chạy qua Celery task, ghi `ai_jobs`, `job_logs`, `provider_usage_records`. Output có cấu trúc (JSON validate bằng Pydantic); đầu ra sai schema → retry có giới hạn rồi `failed`.

## 2. Agents

| Agent | Input | Output | Provider |
|---|---|---|---|
| Research | topic, channel settings, allowlist nguồn | danh sách `sources` (url, title, publisher, accessed_at, excerpt) | ResearchProvider |
| Fact Extraction | sources đã fetch | `claims` + `claim_sources` (trích dẫn nguyên văn ngắn) | TextProvider |
| Script | claims đã hỗ trợ, brand tone, độ dài mục tiêu | `script_version` + `scenes` (narration, on-screen text, visual brief, claim refs) | TextProvider |
| Image | visual brief của scene, style guide | ảnh không chứa chữ (`assets`) | ImageProvider |
| Voice | narration, voice_profile | audio (`assets`), duration, alignment nếu có | TtsProvider |
| Subtitle Timing | audio + text | `subtitle_tracks` cues (ms) | alignment từ TTS hoặc forced alignment |
| Quality Control | script/asset/spec | báo cáo QC (pass/warn/fail) | rule-based + TextProvider |

### Content Studio MVP
- Tác vụ `pipeline` có thể tạo toàn bộ dự án trong một nút: tạo ý tưởng bằng OpenAI
  (hoặc fallback nội bộ khi chưa cấu hình OpenAI), crawl nguồn allowlist
  Viện Dinh dưỡng/UNICEF Việt Nam/WHO Việt Nam/Bệnh viện Nhi Trung ương,
  trích claim nguyên văn, rồi tạo script draft. Claim chưa xác nhận không được dùng để
  phê duyệt; Reviewer xác nhận từng claim trong màn hình Script & Approval.
- `ResearchProvider` là interface; adapter hiện tại crawl URL người dùng cung cấp thuộc
  allowlist 4 nguồn Việt Nam đã nêu, không theo redirect. Candidate claims được trích nguyên văn
  từ câu trên trang đã fetch và luôn ở trạng thái `needs_review`.
- Reviewer chỉ có thể xác nhận claim khi quote khớp nguyên văn excerpt của nguồn trusted.
- `ScriptProvider` là interface; MVP dùng `GroundedScriptProvider`, không gọi LLM bên ngoài.
  Provider cần 6–10 claims đã xác nhận, chỉ đưa nguyên văn claim vào narration, và từ chối nếu
  thời lượng ước tính không đạt 60–90 giây. Adapter LLM tương lai phải giữ các cổng grounding
  và review hiện có.
- Mỗi lần lưu/chỉnh sửa script tạo `script_version` mới; version cũ không được update. Duyệt
  chỉ áp dụng version hiện tại và kiểm tra evidence trước khi chuyển sang assets.

## 3. Guardrails nội dung sức khỏe (bắt buộc)
1. **Nguồn ưu tiên**: Viện Dinh dưỡng, UNICEF Việt Nam, WHO Việt Nam và Bệnh viện Nhi Trung ương. Cấu hình allowlist/độ tin cậy theo domain (`source_type`, `credibility`); nguồn ngoài allowlist → `review`, không tự dùng.
2. **Truy xuất**: mỗi claim y tế có ≥1 `claim_sources`; claim không có nguồn → `unsupported`, chặn duyệt script.
3. **Không bịa nguồn**: URL phải fetch được (HTTP 200, qua SSRF guard); tiêu đề/đơn vị/ngày lấy từ trang thật; model chỉ được trích từ văn bản đã fetch (prompt: "chỉ dùng nội dung được cung cấp").
4. **Cấm**: chẩn đoán, kê đơn/liều thuốc cá nhân hóa, hứa chữa khỏi, gây hoang mang, quảng cáo sai lệch, so sánh sản phẩm có lợi ích thương mại không công bố.
5. **Disclaimer** tự động chèn cuối video ("Thông tin tham khảo, không thay thế tư vấn y tế…") — cấu hình trong brand profile, không tắt được cho channel sức khỏe.
6. **Rủi ro cao** (thuốc, liều lượng, trẻ sơ sinh, bệnh lý nặng, thai kỳ nguy cơ): QC gắn `risk_level=high` → bắt buộc người duyệt xác nhận từng claim.
7. Không tuyên bố AI "chính xác tuyệt đối"; UI hiển thị nhãn "AI-assisted, cần duyệt".
8. Phát hành chỉ sau khi người duyệt approve (xem VIDEO_WORKFLOW).

## 4. QC tự động (hỗ trợ, không thay người)
- Rule-based: có nguồn cho mọi claim; từ khóa cấm (chẩn đoán/điều trị/"chữa khỏi"…); độ dài narration ↔ 60–90s (ước lượng ~ ký tự/giây); số scene; disclaimer có mặt.
- LLM-check: phát hiện giọng điệu gây sợ hãi, tuyên bố tuyệt đối, claim không khớp nguồn → trả `warnings` có vị trí.
- Kết quả lưu vào job output + hiển thị cho reviewer; `fail` chặn chuyển trạng thái.

## 5. Prompt management
- Prompt template lưu theo channel (`prompt_templates`, thêm ở P3: id, channel_id, agent, version, content, is_active); có biến `{{channel.brand}}`, `{{topic}}`, `{{facts}}`.
- Phiên bản hóa; mỗi job lưu `prompt_version` + hash để tái hiện.
- Không đưa dữ liệu nhạy cảm/PII vào prompt.

## 6. Provider, chi phí, lỗi
- P4 hiện chọn OpenAI Images và ElevenLabs từ cấu hình môi trường; voice profile chọn voice ID,
  gender/accent, ngôn ngữ và voice settings riêng theo channel.
- Giá đơn vị phải được cấu hình rõ trước khi enqueue job. Ghi usage `started` trước network call;
  kết quả thành công ghi pricing snapshot, provider usage và `production_costs`. Lỗi không rõ
  request đã được tính phí hay chưa ghi `unknown`, không tự retry mù.
- Retry P4 do người dùng kích hoạt, có giới hạn số lần; mỗi provider call tạo usage record riêng.
- **Ngân sách**: `channel_settings.ai.budget` (theo project/ngày); vượt → job `failed` code `BUDGET_EXCEEDED`.
- Cache: kết quả fetch nguồn theo `content_hash`; ảnh/giọng tái sử dụng qua `assets.reusable` + tags để giảm chi phí.

## 7. Ảnh infographic
- Ảnh AI **không chứa chữ**; chữ/số liệu/icon/biểu đồ do Remotion render (đảm bảo dấu tiếng Việt, đồng bộ brand).
- Style guide từ brand profile gắn vào prompt (palette, phong cách phẳng/infographic).
- Kiểm tra: kích thước, tỷ lệ, an toàn nội dung; người duyệt ở Asset gate.

## 8. Giọng đọc & phụ đề
- `voice_profiles` khai báo rõ gender/accent; backend chỉ tạo TTS với profile `female`, `northern`,
  `vi`/`vi-VN`, provider ElevenLabs. Đây là metadata do người vận hành cấu hình, không phải xác minh
  giọng tự động; bắt buộc nghe mẫu và reviewer duyệt asset audio trước khi xuất bản.
- TTS theo **scene** (để đồng bộ và retry từng phần); ghép/đo `durationMs` thực tế → quyết định `durationMs` scene trong VideoSpec.
- Phụ đề dùng character alignment từ ElevenLabs, được chia ở ranh giới từ và lưu theo audio asset;
  cho phép reviewer/editor sửa cue thủ công. Chưa dùng forced alignment fallback.

## 9. Test AI
- Provider có `FakeProvider` deterministic để test pipeline không tốn chi phí.
- Test contract cho schema output agent; test guardrail bằng bộ prompt/claim mẫu.
