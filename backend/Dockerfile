# Python 运行时
FROM python:3.12-slim

# 环境变量
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# 工作目录
WORKDIR /app

# pip 源：默认走清华镜像。
# 为什么不直连 pypi：实测从国内直连 files.pythonhosted.org 会
# `SSLError: UNEXPECTED_EOF_WHILE_READING`（连接被中间层掐断），
# 导致镜像构建随机失败。海外构建可覆盖：
#   docker build --build-arg PIP_INDEX_URL=https://pypi.org/simple .
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ARG PIP_TRUSTED_HOST=pypi.tuna.tsinghua.edu.cn
ENV PIP_INDEX_URL=${PIP_INDEX_URL} \
    PIP_TRUSTED_HOST=${PIP_TRUSTED_HOST}

# 安装依赖（先单独拷依赖清单：源码变动不会让这一层缓存失效）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制代码
COPY . .

# 暴露端口
EXPOSE 8000

# 启动服务
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
