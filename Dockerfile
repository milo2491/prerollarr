FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CONFIG_DIR=/config \
    PREROLL_ROOT=/prerolls \
    PUID=99 \
    PGID=100 \
    TZ=Etc/UTC \
    WEBUI_PORT=7979

RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY entrypoint.sh /entrypoint.sh
RUN sed -i 's/\r$//' /entrypoint.sh && chmod +x /entrypoint.sh

VOLUME ["/config", "/prerolls"]
EXPOSE 7979

HEALTHCHECK --interval=60s --timeout=5s --start-period=20s \
  CMD curl -fs "http://localhost:${WEBUI_PORT}/api/health" || exit 1

ENTRYPOINT ["/entrypoint.sh"]
