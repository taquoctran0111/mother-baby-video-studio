FROM node:24-bookworm-slim AS engine
WORKDIR /workspace
RUN corepack enable
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY packages ./packages
COPY apps/video-engine ./apps/video-engine
RUN corepack pnpm install --frozen-lockfile --filter @mother-baby/video-engine... \
    && corepack pnpm --filter @mother-baby/video-engine build

FROM python:3.11-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    VIDEO_SCHEMA_PATH=/workspace/packages/video-contracts/video-spec.schema.json \
    VIDEO_ENGINE_CLI=/workspace/apps/video-engine/dist/cli.js \
    VIDEO_ENGINE_ROOT=/workspace \
    REMOTION_CHROMIUM_PATH=/usr/bin/chromium
RUN apt-get update && apt-get install -y --no-install-recommends chromium ffmpeg \
    && rm -rf /var/lib/apt/lists/*
COPY --from=engine /usr/local/bin/node /usr/local/bin/node
COPY --from=engine /workspace/node_modules /workspace/node_modules
COPY --from=engine /workspace/pnpm-lock.yaml /workspace/pnpm-lock.yaml
COPY --from=engine /workspace/packages /workspace/packages
COPY --from=engine /workspace/apps/video-engine /workspace/apps/video-engine
COPY apps/api/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY apps/api/app ./app
CMD ["celery", "-A", "app.workers.celery_app", "worker", "-l", "INFO", "-Q", "render", "--concurrency=1"]
