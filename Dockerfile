FROM node:24-bookworm-slim AS frontend
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENVIRONMENT=production
WORKDIR /srv
COPY backend/requirements-runtime.lock .
RUN pip install --no-cache-dir -r requirements-runtime.lock
COPY backend/alembic.ini .
COPY backend/alembic/ alembic/
COPY backend/app/ app/
COPY --from=frontend /ui/dist/ dist/
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "app.serve"]
