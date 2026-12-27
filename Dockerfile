FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY mcp_server mcp_server
COPY genie_agent genie_agent
COPY evaluations evaluations
COPY scripts scripts
COPY data data
COPY --from=web /web/dist frontend/dist
ENV APP_ENV=production
EXPOSE 8000
CMD ["sh","-c","python scripts/seed_database.py && exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
