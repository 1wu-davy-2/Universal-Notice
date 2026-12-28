# syntax=docker/dockerfile:1
# ============================================================================
# 万能通知 Universal Notice · Web 控制台独立镜像（v1.4）
#
# 说明：
#   根目录 Dockerfile 是「服务端 + 控制台静态文件」的单容器全栈镜像；
#   本文件只打包 Web 控制台（React 18 + Vite 5），运行在 Nginx 上，
#   并把 /api/ 与 /healthz 反向代理到后端（默认 server:8080）。
#
# 构建（在仓库根执行；上下文是 console/）：
#   docker build -f console/Dockerfile -t universal-notice-web:1.4.0 ./console
#
# 运行（与后端同网络，后端容器名/服务名为 server）：
#   docker run -d --name unotify-web -p 8080:80 \
#     -e UNOTIFY_API_UPSTREAM=server:8080 \
#     universal-notice-web:1.4.0
#
# 也可以直接用部署编排（仓库根）：
#   docker compose --env-file .env -f deploy/docker-compose.web.yml up -d
#
# 运行时可配置环境变量：
#   UNOTIFY_API_UPSTREAM   后端地址，默认 server:8080
# ============================================================================

# ---------- 阶段 1：构建静态资源 ----------
FROM node:20-alpine AS build
WORKDIR /src

# 先只拷贝依赖清单，利用层缓存；package-lock.json 存在时用 npm ci 保证可复现
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .
RUN npm run build

# ---------- 阶段 2：Nginx 静态托管 + 反向代理 ----------
FROM nginx:1.27-alpine

# 只替换 UNOTIFY_* 环境变量，避免误改 nginx 内置变量（$host / $http_upgrade 等）
ENV UNOTIFY_API_UPSTREAM=server:8080 \
    NGINX_ENVSUBST_FILTER=^UNOTIFY_

# 官方入口脚本会在启动时把模板渲染到 /etc/nginx/conf.d/default.conf
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /src/dist /usr/share/nginx/html

EXPOSE 80

# 静态首页可访问即健康（后端故障不会把 web 容器标成 unhealthy，/healthz 仍可用来查后端）
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1

# 继承官方镜像的 nginx -g 'daemon off;' 入口（ENTRYPOINT/CMD）