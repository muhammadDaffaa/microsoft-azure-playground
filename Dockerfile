FROM node:22-alpine AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ARG BUILD_HASH=dev
RUN BUILD_HASH=$BUILD_HASH npm run build

FROM python:3.13-slim
WORKDIR /srv
COPY requirements.lock /srv/requirements.lock
RUN pip install --no-cache-dir -r /srv/requirements.lock \
 && useradd --system --no-create-home playground \
 && mkdir -p /data && chown playground /data
COPY app/ /srv/app/
COPY --from=frontend /fe/dist/ /srv/app/static/workspace/
RUN chmod -R a+rX /srv/app
ENV DATA_DIR=/data
EXPOSE 8000
USER playground
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
