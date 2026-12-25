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

## Yêu cầu

- Node.js 24
- pnpm 12
- Python 3.11+
- Docker Desktop

## Khởi chạy

PowerShell:

```powershell
.\infrastructure\scripts\dev.ps1
```

Hoặc Docker Compose thủ công:

```powershell
Copy-Item .env.example .env
corepack pnpm install
docker compose up --build
```

### Địa chỉ

- Web: http://localhost:4173
- API docs: http://localhost:8000/docs
- API health: http://localhost:8000/health/ready
- PostgreSQL: localhost:5432
- Redis: localhost:6379

Để dừng:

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
