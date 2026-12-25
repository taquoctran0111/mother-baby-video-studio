# Coding Standards

## Chung
- Thay đổi nhỏ, tập trung; không viết lại file khi không cần; tái sử dụng type/service/util hiện có.
- Không commit secrets; mọi cấu hình qua env + `.env.example`.
- Commit nhỏ, message rõ ràng (Conventional Commits: `feat(api): ...`).
- Cập nhật docs/README liên quan khi thay đổi; không đánh dấu tính năng hoàn thành khi chưa test.
- Comment chỉ khi logic cần giải thích.

## TypeScript (web, video-engine, packages)
- `strict: true`; **cấm `any`** (ESLint `@typescript-eslint/no-explicit-any: error`); dùng `unknown` + type guard.
- camelCase biến/hàm; PascalCase type/component; hằng số `UPPER_SNAKE_CASE`.
- Ưu tiên `interface`/`type` rõ ràng, union có discriminator; không dùng `enum` runtime (dùng `as const` + union).
- Dữ liệu API dùng type từ `packages/shared-types`, không tự định nghĩa lại.
- ESLint + Prettier + `vue-tsc --noEmit` phải pass.

### Vue
- `<script setup lang="ts">`, Composition API.
- Component một trách nhiệm; page mỏng; **không business logic/HTTP trong component** — dùng composable/store/api layer.
- Mọi API call qua `src/api/*` (axios instance tập trung: baseURL, auth interceptor, chuẩn hóa lỗi → `ApiError`).
- Pinia: setup store; state theo channel phải đăng ký reset khi đổi channel.
- Mọi view dữ liệu có loading / empty / error state (dùng component chung).
- Vuelidate cho form phức tạp; validate server là nguồn cuối.
- Responsive (mobile-first, breakpoint thống nhất từ design tokens); a11y cơ bản (label, focus, contrast).
- Tên file: component `PascalCase.vue`, composable `useXxx.ts`, store `xxxStore.ts`.

## Python (api)
- Python ≥ 3.11; type hints đầy đủ; `mypy --strict` (hoặc pyright) cho `app/`; `ruff` (lint+format).
- snake_case; Pydantic v2 schema tách khỏi ORM model; `alias_generator=to_camel`.
- **Router không chứa business logic**; Service quản lý transaction; Repository không commit.
- Repository channel-scoped nhận `ChannelContext`; cấm query bảng channel-scoped không lọc channel.
- Dùng `UUID`; datetime timezone-aware (UTC).
- Lỗi: raise domain exception; không `except Exception: pass`; log có ngữ cảnh.
- Không hard-code provider/key; lấy qua registry/config.
- Mọi thay đổi model → `alembic revision --autogenerate` + rà soát tay + test up/down.
- Async: dùng `async` SQLAlchemy/FastAPI thống nhất (quyết định ở P0 và ghi vào docs); Celery task đồng bộ gọi service qua session riêng.

## Test
| Phạm vi | Công cụ | Yêu cầu |
|---|---|---|
| api unit/integration | pytest + PostgreSQL test (testcontainers/compose) | Service, state machine, authorization, cô lập channel, repository |
| api contract | pytest | VideoSpec fixtures, OpenAPI snapshot |
| web unit | Vitest + Vue Test Utils | store, composable, component logic quan trọng |
| web e2e (sau) | Playwright | luồng chính |
| engine | Vitest + render smoke | spec validate, frame mapping |
- Bắt buộc test cho: state machine, authorization/cô lập channel, tính chi phí/lợi nhuận, SSRF guard, guardrail nội dung, validate upload.
- Provider dùng Fake adapter trong test; không gọi dịch vụ thật.
- Chạy test mục tiêu trước, full suite trước khi merge.

## Git & CI
- Nhánh `feature/<phase>-<topic>`; PR nhỏ; CI: lint, typecheck, test, sinh types và kiểm diff, migration up/down.
- Pre-commit: ruff, eslint/prettier, secret scan (gitleaks).

## Definition of Done (mỗi task)
Code + test pass + migration (nếu có) + docs cập nhật + `IMPLEMENTATION_STATUS.md` cập nhật + acceptance criteria thỏa.
