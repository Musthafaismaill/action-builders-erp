FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN groupadd --system appuser && useradd --system --gid appuser appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN mkdir -p /app/uploads && chown -R appuser:appuser /app && chmod +x /app/docker-entrypoint.sh

USER appuser
EXPOSE 8001

ENTRYPOINT ["/app/docker-entrypoint.sh"]
