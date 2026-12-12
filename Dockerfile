# Fix Delivery application image: builds the React frontend and serves it from the FastAPI backend.

# ---- frontend build
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- backend runtime
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# Docker CLI so the backend/worker can start isolated twin containers.
RUN apt-get update && apt-get install -y --no-install-recommends docker.io && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/fixdelivery/backend
COPY backend/requirements.txt backend/requirements-prod.txt ./
RUN pip install -r requirements-prod.txt
COPY backend/ ./
COPY --from=web /web/dist /srv/fixdelivery/frontend/dist
# Optional UPI QR image (payment-qr.png / .jpg) in the project root is imported at startup.
COPY README.md payment-qr.* /srv/fixdelivery/
EXPOSE 8000
# Hosting platforms (Render, Railway) pass the port in $PORT.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
