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

## 3. Guardrails nội dung sức khỏe (bắt buộc)
1. **Nguồn ưu tiên**: WHO, UNICEF, Bộ Y tế VN, bệnh viện uy tín, hiệp hội chuyên ngành, nghiên cứu khoa học. Cấu hình allowlist/độ tin cậy theo domain (`source_type`, `credibility`); nguồn ngoài allowlist → `review`, không tự dùng.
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
- Chọn provider/model từ `channel_settings.ai`; fallback cấu hình được.
- Timeout, retry (429/5xx) với backoff; giới hạn đồng thời theo provider (rate limit semaphore/Redis).
- **Ngân sách**: `channel_settings.ai.budget` (theo project/ngày); vượt → job `failed` code `BUDGET_EXCEEDED`.
- Cache: kết quả fetch nguồn theo `content_hash`; ảnh/giọng tái sử dụng qua `assets.reusable` + tags để giảm chi phí.

## 7. Ảnh infographic
- Ảnh AI **không chứa chữ**; chữ/số liệu/icon/biểu đồ do Remotion render (đảm bảo dấu tiếng Việt, đồng bộ brand).
- Style guide từ brand profile gắn vào prompt (palette, phong cách phẳng/infographic).
- Kiểm tra: kích thước, tỷ lệ, an toàn nội dung; người duyệt ở Asset gate.

## 8. Giọng đọc & phụ đề
- `voice_profiles` (giọng nữ miền Bắc): bắt buộc kiểm thử mẫu và người duyệt chọn trước khi dùng; lưu `provider_voice_id`, tốc độ, stability.
- TTS theo **scene** (để đồng bộ và retry từng phần); ghép/đo `durationMs` thực tế → quyết định `durationMs` scene trong VideoSpec.
- Phụ đề: ưu tiên alignment trả về từ provider; nếu không có dùng forced alignment (vd. whisper-based) hoặc ước lượng theo âm tiết, cho phép chỉnh tay.

## 9. Test AI
- Provider có `FakeProvider` deterministic để test pipeline không tốn chi phí.
- Test contract cho schema output agent; test guardrail bằng bộ prompt/claim mẫu.
