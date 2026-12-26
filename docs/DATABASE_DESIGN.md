# Database Design

PostgreSQL + SQLAlchemy + Alembic. Mọi thay đổi schema có migration. Thiết kế theo module, migrate theo giai đoạn (bảng ghi **[P#]** = giai đoạn triển khai, xem ROADMAP).

## 1. Quy ước chung
- PK: `id UUID` (server default `gen_random_uuid()`).
- Cột chuẩn: `created_at`, `updated_at` (timestamptz), `deleted_at` (soft delete, bảng nghiệp vụ), `created_by` (FK users, nếu phù hợp).
- Tên bảng snake_case số nhiều; enum lưu `VARCHAR` + CHECK (dễ migrate hơn PG ENUM).
- Tiền: `NUMERIC(14,4)` + `currency CHAR(3)`.
- Dữ liệu linh hoạt (settings, spec): `JSONB` có schema Pydantic validate ở service.
- Bí mật (API key, token social): lưu `*_encrypted BYTEA` (Fernet/AES-GCM, khóa từ env/secret manager), không bao giờ trả về API.

## 2. Quy tắc cô lập channel (quan trọng nhất)
1. Mọi bảng channel-scoped có `channel_id UUID NOT NULL REFERENCES channels(id)`.
2. Bảng cha channel-scoped có `UNIQUE (channel_id, id)`; bảng con tham chiếu bằng **FK tổng hợp** `(channel_id, parent_id) → parent(channel_id, id)`. DB từ chối tham chiếu chéo channel.
3. Index luôn bắt đầu bằng `channel_id` cho truy vấn danh sách.
4. Repository nhận `ChannelContext` (bắt buộc); test tự động kiểm tra "không rò rỉ chéo channel" cho mỗi repository.
5. Tùy chọn giai đoạn hardening: PostgreSQL RLS với `SET LOCAL app.channel_id`.

Bảng **không** channel-scoped: `users`, `channels`, `audit_logs` (có `channel_id` nullable), `provider_catalog` (nếu có).

## 3. Entity theo module

### 3.1 Core **[P1]**
| Bảng | Cột chính | Ghi chú |
|---|---|---|
| users | id, email (unique), password_hash, display_name, is_active, last_login_at | |
| refresh_tokens | id, user_id, token_hash, expires_at, revoked_at | |
| channels | id, slug (unique), name, description, language, status, timezone, default_currency | |
| channel_members | channel_id, user_id, role (owner/editor/reviewer/viewer) | PK (channel_id,user_id) |
| brand_profiles | channel_id (unique), logo_asset_id, colors JSONB, fonts JSONB, tone, audience, disclaimer_text | 1–1 với channel |
| channel_settings | channel_id (unique), content JSONB, video JSONB (w,h,fps,duration range), publishing JSONB, ai JSONB (provider/model mặc định) | validate bằng Pydantic |
| audit_logs | id, channel_id?, actor_id, action, entity_type, entity_id, before JSONB?, after JSONB?, ip, created_at | append-only |

### 3.2 Content **[P2]**
| Bảng | Cột chính |
|---|---|
| content_categories | id, channel_id, name, slug, parent_id?, description, is_active |
| projects | id, channel_id, category_id?, title, topic, status, target_duration_sec, current_script_version_id?, template_id?, failure_reason, approved_by/at |
| project_status_history | id, channel_id, project_id, from_status, to_status, actor_id/system, reason, created_at |
| sources **[P3]** | id, channel_id, project_id, url, title, publisher, source_type (who/unicef/moh/hospital/association/paper/other), published_at?, accessed_at, excerpt, credibility (trusted/review/untrusted), content_hash |
| script_versions | id, channel_id, project_id, version_no, content JSONB?, status (draft/in_review/approved/rejected), origin (ai/human), generated_by_job_id?, notes, created_by; UNIQUE(project_id, version_no); **bất biến** |
| scenes | id, channel_id, script_version_id, order_no, narration_text, on_screen_text, visual_brief, layout, est_duration_ms, claim_ids? |
| claims **[P3]** | id, channel_id, project_id, script_version_id, text, risk_level, status (supported/unsupported/needs_review) |
| claim_sources | claim_id, source_id, quote | liên kết claim ↔ nguồn |
| review_decisions | id, channel_id, project_id, target_type (script/assets/video), target_id, decision (approve/reject/revise), comment, reviewer_id |

P3 implementation stores scene text directly in append-only `script_versions` plus `scenes`.
`projects.current_script_version_id` and all project child tables use same-channel composite
foreign keys. `claims` link to fetched `sources` through `claim_sources`; AI job input/output
are JSONB and each project change records `project_status_history`.

### 3.3 Assets **[P4]**
| Bảng | Cột chính |
|---|---|
| assets | id, channel_id, project_id, scene_id?, generated_by_job_id?, type (image/audio), storage_key, mime, size_bytes, checksum_sha256, width/height/duration_ms, origin (ai/upload), provider, prompt, status (generated/approved/rejected), reusable bool, license_note |
| voice_profiles | id, channel_id, name, provider, provider_voice_id, language, gender, accent, settings JSONB, is_default |
| video_templates | id, channel_id? (null = hệ thống), name, engine_template_key, version, default_spec JSONB, is_active |
| subtitle_tracks | id, channel_id, project_id, audio_asset_id (unique), language, cues JSONB (startMs,endMs,text), source (tts_alignment/manual) |

### 3.4 Jobs **[P3 ai_jobs, P5 render_jobs]**
| Bảng | Cột chính |
|---|---|
| ai_jobs | id, channel_id, project_id?, type (research/script/image/tts/subtitle/qc), status (queued/running/succeeded/failed/cancelled), attempt, max_attempts, input JSONB, output JSONB, error_code/message, celery_task_id, idempotency_key (unique per channel), started_at, finished_at, parent_job_id? |
| job_logs | id, channel_id, job_type, job_id, level, message, data JSONB, created_at |
| render_jobs | id, channel_id, project_id, status, video_spec JSONB (snapshot bất biến), spec_schema_version, template_key, progress_pct, attempt, error_code/message, worker_id, started/finished |
| render_outputs | id, channel_id, render_job_id, asset_id, duration_ms, size_bytes, width, height, fps, checksum, status (preview/final) |

### 3.5 Publishing **[P6 thủ công, P8 tự động]**
| Bảng | Cột chính |
|---|---|
| social_accounts | id, channel_id, platform (tiktok/facebook/youtube), handle, external_id, access_token_encrypted, refresh_token_encrypted, token_expires_at, scopes, status |
| publishing_tasks | id, channel_id, project_id, render_output_id, social_account_id, scheduled_at, status (draft/scheduled/publishing/published/failed/cancelled), caption, hashtags, attempt, error |
| published_videos | id, channel_id, publishing_task_id?, social_account_id, external_video_id, url, published_at, mode (manual/api) |

### 3.5b Analytics **[P8]**
| Bảng | Cột chính |
|---|---|
| video_metrics | id, channel_id, published_video_id, captured_at, views, likes, comments, shares, saves, avg_watch_time_sec, completion_rate |
| platform_metrics_snapshots | id, channel_id, social_account_id, captured_at, followers, total_views, raw JSONB |

### 3.6 Monetization **[P9]**
affiliate_products (id, channel_id, name, url, commission_rate, network), affiliate_clicks (product_id, published_video_id?, clicked_at, source), affiliate_orders (product_id, click_id?, order_ref, amount, commission, status), sponsor_campaigns (brand, fee, currency, status, dates, deliverables), digital_products (name, price, currency, url), **revenue_transactions** (id, channel_id, published_video_id?, project_id?, source_type (affiliate/sponsor/digital/platform), source_id, amount, currency, occurred_at, status).

### 3.7 Cost **[P3 provider_usage_records, P7 còn lại]**
| Bảng | Cột chính |
|---|---|
| provider_usage_records | id, channel_id, project_id, job_id, provider, model, kind (image/tts), status (started/completed/failed/unknown), units JSONB, cost_amount?, currency, pricing_snapshot JSONB, request_id?, error_message?, created_at, finished_at |
| production_costs | id, channel_id, project_id, category (ai_image/tts), amount, currency, source (usage_record), usage_record_id, note, occurred_at |

Chi phí render/storage/nhân công: ghi `production_costs` (render: giây × đơn giá cấu hình; manual: phút duyệt × đơn giá).

## 4. Quan hệ chính

```text
users ─< channel_members >─ channels ─┬─ brand_profiles (1-1)
                                      ├─ channel_settings (1-1)
                                      ├─ content_categories ─< projects
                                      ├─ voice_profiles / video_templates / social_accounts
                                      └─ projects ─┬─< script_versions ─< scenes
                                                   ├─< sources ─< claim_sources >─ claims
                                                   ├─< assets, subtitle_tracks
                                                   ├─< ai_jobs, render_jobs ─< render_outputs
                                                   ├─< publishing_tasks ─< published_videos ─< video_metrics
                                                   ├─< production_costs, provider_usage_records
                                                   └─< revenue_transactions
```

## 5. Truy vấn tài chính
- Cost per video = Σ `production_costs` theo `project_id`; per channel = theo `channel_id`.
- Revenue per video = Σ `revenue_transactions` (`status='confirmed'`) theo `published_video_id`/`project_id`.
- Profit = Revenue − Cost. Quy đổi tiền tệ về `channels.default_currency` tại thời điểm báo cáo bằng bảng tỷ giá (`fx_rates`, thêm ở P7) — không quy đổi ngầm.

## 6. Lộ trình migration
| Migration | Nội dung |
|---|---|
| 0001 | extensions (pgcrypto), users, refresh_tokens, channels, channel_members, brand_profiles, channel_settings, audit_logs |
| 0002 | content_categories, projects, project_status_history, script_versions, scenes, review_decisions |
| 0003 | sources, claims, claim_sources, ai_jobs, job_logs, provider_usage_records |
| 0004 | assets, voice_profiles, video_templates, subtitle_tracks |
| 0005 | render_jobs, render_outputs |
| 0006 | social_accounts, publishing_tasks, published_videos |
| 0007 | production_costs, fx_rates |
| 0008 | video_metrics, platform_metrics_snapshots |
| 0009 | monetization tables |

Mỗi migration: có `downgrade`, test chạy upgrade/downgrade trên DB trống, seed dữ liệu qua script riêng (không trong migration, trừ dữ liệu tham chiếu bắt buộc).

Implementation migration `4a3d1f8c2b70` extends voice metadata and AI job attempts, and creates
channel/project-scoped assets, subtitle tracks, provider usage records, and provider production
costs. Provider prices are snapshotted per call; unknown outcomes keep cost nullable rather than
reporting a fabricated amount.
