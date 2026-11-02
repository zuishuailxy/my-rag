# ---- 构建阶段 ----
# 与本地 node 22 对齐；用 alpine 控制镜像体积
FROM node:22-alpine AS build

WORKDIR /app

# npm/pnpm 源：默认走国内镜像，原因同 backend/Dockerfile 的 pip 源
# （直连 registry.npmjs.org 在国内不稳定）。海外构建可覆盖：
#   docker build --build-arg NPM_REGISTRY=https://registry.npmjs.org .
ARG NPM_REGISTRY=https://registry.npmmirror.com
RUN npm config set registry ${NPM_REGISTRY}

# 显式锁 pnpm 版本，不用 corepack：
# package.json 没有 packageManager 字段，corepack 无从判断该用哪个版本，
# 会回落到它自带的默认版本，可能与 pnpm-lock.yaml（lockfileVersion 9.0）不兼容
# 而报 ERR_PNPM_LOCKFILE_VERSION。这里与本地 pnpm 12.14.0 对齐。
RUN npm i -g pnpm@12.14.0

# 先只拷依赖清单：源码变动时不必重装 node_modules（Docker 层缓存）
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

COPY . .

# 注意：build 脚本是 `tsc -b && vite build`，类型错误会阻断构建。
# 这是有意的——镜像里不该带类型错误，宁可构建失败也不要在演示时运行时崩。
RUN pnpm build

# ---- 运行阶段 ----
FROM nginx:1.27-alpine

# 覆盖默认站点配置
COPY nginx.conf /etc/nginx/conf.d/default.conf

# 只带构建产物，不带 node_modules 与源码
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

# 容器内自检：nginx 起不来时 compose 的 healthcheck 能立刻发现
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -qO- http://127.0.0.1/healthz || exit 1
