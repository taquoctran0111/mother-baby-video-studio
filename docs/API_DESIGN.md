# API Design

## 1. Quy ước
- Base: `/api/v1`. Dữ liệu channel-scoped: `/api/v1/channels/{channelId}/...`.
- JSON, field **camelCase** ở API (Pydantic alias generator); DB/Python snake_case.
- Auth: `Authorization: Bearer <jwt>`. Quyền channel kiểm tra bằng dependency `require_channel_role(min_role)`; không phải member → `404` (không lộ sự tồn tại) hoặc `403`.
- ID: UUID. Thời gian: ISO 8601 UTC.
- Phân trang: `?page=1&pageSize=20&sort=-createdAt` → `{ items, page, pageSize, total }`.
- Idempotency: header `Idempotency-Key` cho POST tạo job.
- Hành động trạng thái dùng sub-resource: `POST .../projects/{id}/transitions` hoặc `.../approve`, không `PATCH status` tự do.
- Tác vụ dài trả `202 Accepted` + `{ jobId, status }`; theo dõi qua `GET .../jobs/{id}` hoặc SSE.
- Upload: `multipart/form-data`, giới hạn size/MIME (xem SECURITY).

### Lỗi (thống nhất)
```json
{ "error": { "code": "INVALID_TRANSITION", "message": "...", "details": [ { "field": "...", "issue": "..." } ], "requestId": "..." } }
```
Mã HTTP: 400 validation, 401, 403, 404, 409 (conflict/invalid transition), 422 (schema), 429, 500. `code` là enum ổn định để frontend xử lý.

### SSE
`GET /api/v1/channels/{channelId}/events` (text/event-stream, auth qua cookie/token ngắn hạn): `job.updated`, `project.status_changed`. Chỉ phát sự kiện thuộc channel đó.

## 2. Endpoint theo module

### Auth / Users (không channel-scoped)
| Method | Path | Mô tả |
|---|---|---|
| POST | /auth/login | email+password → access + refresh |
| POST | /auth/refresh · /auth/logout | |
| GET | /me | user + danh sách channel & role |

### Channels
| Method | Path |
|---|---|
| GET/POST | /channels |
| GET/PATCH/DELETE | /channels/{channelId} |
| GET/PUT | /channels/{channelId}/brand |
| GET/PUT | /channels/{channelId}/settings |
| GET/POST/PATCH/DELETE | /channels/{channelId}/members |
| GET/POST/PATCH/DELETE | /channels/{channelId}/voice-profiles |
| GET/POST/PATCH | /channels/{channelId}/templates |
| GET/POST/PATCH/DELETE | /channels/{channelId}/social-accounts |

Triển khai hiện tại: channel được tạo bằng cấu hình mặc định hoặc `sourceChannelId`
của channel mà user có quyền đọc. Sao chép brand/settings/categories/voice/templates,
không sao chép members/social accounts. `DELETE /channels/{channelId}` xóa vĩnh viễn.
Brand/settings do owner sửa; category, voice, template và social account do editor
trở lên sửa; viewer trở lên được đọc. Mọi ID con được lọc theo channel.
Social account chỉ chứa metadata đăng thủ công; API từ chối trường token.

Đăng nhập trả `accessToken` JWT và refresh token qua cookie HttpOnly, SameSite=Strict.
Refresh/logout yêu cầu origin được cấu hình và header `X-CSRF-Token` khớp cookie
`csrf_token`; refresh token được xoay vòng và chỉ lưu hash. `JWT_SECRET` phải được
cấu hình trước khi đăng nhập. Chỉ có bootstrap CLI, không có API đăng ký user công khai.

### Content
| Method | Path |
|---|---|
| CRUD | /channels/{c}/categories |
| GET/POST | /channels/{c}/projects |
| GET/PATCH/DELETE | /channels/{c}/projects/{p} |
| POST | /channels/{c}/projects/{p}/transitions `{ to, reason }` |
| GET | /channels/{c}/projects/{p}/history |
| GET/POST | /channels/{c}/projects/{p}/script-versions |
| GET | /channels/{c}/projects/{p}/script-versions/{v} |
| POST | .../script-versions/{v}/approve · /reject |
| GET/PUT | .../script-versions/{v}/scenes |
| GET/POST/PATCH/DELETE | /channels/{c}/projects/{p}/sources |
| GET/PATCH | /channels/{c}/projects/{p}/claims |

### AI / Jobs
| Method | Path | Mô tả |
|---|---|---|
| POST | /channels/{c}/projects/{p}/research | 202 job |
| POST | /channels/{c}/projects/{p}/script:generate | 202 job |
| POST | /channels/{c}/projects/{p}/assets:generate `{ kinds: [image,tts,subtitle], sceneIds? }` | 202 |
| GET | /channels/{c}/jobs?projectId=&type=&status= | |
| GET | /channels/{c}/jobs/{id} (kèm logs) | |
| POST | /channels/{c}/jobs/{id}/retry · /cancel | |

### Assets
| Method | Path |
|---|---|
| GET | /channels/{c}/assets?type=&projectId=&reusable= |
| POST | /channels/{c}/assets (upload) |
| GET | /channels/{c}/assets/{id}/download (signed URL/stream) |
| PATCH | /channels/{c}/assets/{id} (tags, status approve/reject) |
| GET/PUT | /channels/{c}/projects/{p}/subtitles |

### Video
| Method | Path |
|---|---|
| GET | /channels/{c}/projects/{p}/video-spec (preview spec, validate) |
| POST | /channels/{c}/projects/{p}/renders (202) |
| GET | /channels/{c}/renders/{id} · /renders?projectId= |
| POST | /channels/{c}/renders/{id}/cancel · /retry |
| GET | /channels/{c}/renders/{id}/output (download/stream) |
| POST | /channels/{c}/projects/{p}/video:approve · :reject |

### Publishing / Analytics / Monetization / Cost
| Method | Path |
|---|---|
| CRUD | /channels/{c}/publishing-tasks |
| POST | /channels/{c}/publishing-tasks/{id}/mark-published `{ url, publishedAt }` |
| GET | /channels/{c}/published-videos |
| GET | /channels/{c}/analytics/overview · /videos/{id} · /platforms |
| CRUD | /channels/{c}/affiliate-products · /sponsor-campaigns · /digital-products |
| GET/POST | /channels/{c}/revenue-transactions |
| GET | /channels/{c}/costs?projectId=&category= |
| GET | /channels/{c}/reports/profit?groupBy=project|channel&from=&to= |
| GET | /dashboard (tổng hợp các channel mà user là member) |

### Settings (hệ thống/channel)
| GET/PUT | /settings/providers · /settings/storage (secret chỉ ghi, trả về dạng masked) |
| GET | /health/live · /health/ready |

## 3. Ranh giới & bất biến
- Service luôn nhận `ChannelContext` từ dependency; không đọc `channelId` từ body.
- Mọi ID con trong body (vd `categoryId`) được kiểm tra thuộc cùng channel (và FK tổng hợp bảo vệ ở DB).
- Response không bao giờ chứa secret/token.
- Thay đổi breaking → version mới `/api/v2`; OpenAPI được commit/CI sinh lại `shared-types` (CI fail nếu lệch).
