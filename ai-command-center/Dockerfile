FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY web ./web

RUN pip install --no-cache-dir ".[production]" \
    && useradd --create-home --uid 10001 commandcenter \
    && mkdir -p /app/data \
    && chown -R commandcenter:commandcenter /app

USER commandcenter
VOLUME ["/app/data"]

CMD ["command-center-worker", "--database", "/app/data/command_center.sqlite3", "--audit-log", "/app/data/audit.jsonl", "--poll-seconds", "30"]
