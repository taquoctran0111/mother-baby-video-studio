FROM node:24-alpine AS build
WORKDIR /app
ARG VITE_API_URL
ENV VITE_API_URL=$VITE_API_URL
RUN corepack enable
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json ./apps/web/package.json
COPY apps/video-engine/package.json ./apps/video-engine/package.json
COPY packages/shared-types/package.json ./packages/shared-types/package.json
COPY packages/design-tokens/package.json ./packages/design-tokens/package.json
COPY packages/video-contracts/package.json ./packages/video-contracts/package.json
COPY packages ./packages
COPY apps/web ./apps/web
COPY apps/video-engine ./apps/video-engine
RUN corepack pnpm install --frozen-lockfile --filter @mother-baby/web... && corepack pnpm --filter @mother-baby/web build

FROM nginx:1.27-alpine
COPY infrastructure/docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/apps/web/dist /usr/share/nginx/html
