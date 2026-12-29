FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs npm \
    && rm -rf /var/lib/apt/lists/*

COPY apps/api/pyproject.toml apps/api/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY package.json pnpm-lock.yaml ./
COPY apps/api/scripts ./scripts
RUN npm install --omit=dev --ignore-scripts

COPY apps/api/app ./app
COPY apps/api/alembic.ini apps/api/alembic.ini
COPY apps/api/alembic ./alembic
COPY packages/video-contracts/video-spec.schema.json ./video-spec.schema.json
COPY apps/video-engine/src ./render-engine/apps/video-engine/src
COPY apps/video-engine/package.json ./render-engine/apps/video-engine/package.json
COPY packages/video-contracts/src/index.ts ./render-engine/packages/video-contracts/src/index.ts
COPY packages/video-contracts/src/video-spec.generated.ts ./render-engine/packages/video-contracts/src/video-spec.generated.ts
COPY packages/video-contracts/video-spec.schema.json ./render-engine/packages/video-contracts/video-spec.schema.json
COPY pnpm-lock.yaml ./render-engine/pnpm-lock.yaml
ENV VIDEO_SCHEMA_PATH=/app/video-spec.schema.json VIDEO_ENGINE_ROOT=/app/render-engine

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
