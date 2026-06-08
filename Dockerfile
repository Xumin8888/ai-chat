# ========== 阶段1：构建前端 ==========
FROM node:18-alpine AS build-frontend

WORKDIR /app

# 复制前端依赖文件
COPY ai-front/package.json ai-front/package-lock.json ./ai-front/

# 安装依赖并打包
RUN cd ai-front && npm install
COPY ai-front/ ./ai-front/
RUN cd ai-front && npm run build

# ========== 阶段2：构建后端 ==========
FROM python:3.10-slim

WORKDIR /app

# 安装系统依赖（解决FAISS/PyPDF2编译问题）
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# 复制后端依赖清单
COPY ai-backend/requirements.txt .

# 安装Python依赖
RUN pip install --no-cache-dir -r requirements.txt

# 复制后端代码
COPY ai-backend/ .

# 把前端打包好的静态文件复制到后端的 static 目录
COPY --from=build-frontend /app/ai-front/dist ./static

# 开放端口
EXPOSE 5000

# 启动命令
CMD ["python", "app.py"]