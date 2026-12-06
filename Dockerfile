FROM node:22-alpine AS frontend-build

WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# main.js 会复用项目现有样式，构建阶段也需要该文件。
COPY static/index.css /app/static/index.css
RUN npm run build

FROM python:3.12-slim

WORKDIR /app

# 安装依赖（利用构建层缓存）
# 国内直连 PyPI 常常读超时，默认走清华镜像；海外可用 --build-arg PIP_INDEX_URL=https://pypi.org/simple 覆盖。
COPY requirements.txt .
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
RUN pip install --no-cache-dir --timeout 60 --retries 5 -i "$PIP_INDEX_URL" -r requirements.txt

# 拷贝应用代码与已构建的 Vue 产物
COPY . .
COPY --from=frontend-build /app/static/vue ./static/vue

# 创建数据目录与可写目录，并以非 root 用户运行
RUN mkdir -p /data /app/audio_cache /app/static/avatars \
    && useradd --create-home --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app /data

USER appuser

EXPOSE 5321

CMD ["python", "app.py"]
