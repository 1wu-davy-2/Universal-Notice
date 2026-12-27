# syntax=docker/dockerfile:1
# ============================================================================
# 万能通知 Universal Notice · 多阶段镜像
#   构建上下文 = 仓库根目录：docker build -t universal-notice:latest .
#   阶段 1 console-build : Node 20 构建 React 控制台（console/dist）
#   阶段 2 runtime       : Python 3.12-slim 运行 FastAPI（uvicorn :8080），控制台产物放到 app/static
# ============================================================================

# ---------- 阶段 1：构建 Web 控制台 ----------
FROM node:20-alpine AS console-build
WORKDIR /src/console
COPY console/package.json console/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY console/ ./
RUN npm run build

# ---------- 阶段 2：运行时 ----------
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UNOTIFY_DATA_DIR=/data \
    UNOTIFY_STATIC_DIR=/app/app/static
WORKDIR /app
COPY server/ ./
RUN pip install --no-cache-dir . \
    && useradd --create-home --uid 1000 app \
    && mkdir -p /data /app/app/static \
    && chown -R app:app /data /app
COPY --from=console-build /src/console/dist/ ./app/static/
USER app
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz',timeout=3).status==200 else 1)"
# 反代（Caddy）负责 HTTPS；--proxy-headers 让 uvicorn 信任 X-Forwarded-* 头
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips", "*"]
