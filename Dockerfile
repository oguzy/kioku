FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY kioku ./kioku
RUN pip install . && useradd --create-home --uid 10001 kioku && mkdir -p /app/data && chown kioku /app/data

USER kioku
VOLUME ["/app/data"]

CMD ["python", "-m", "kioku"]
