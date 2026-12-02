FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    GRIDFORM_DB=/data/studies.sqlite3

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install .

RUN useradd --create-home --uid 10001 gridform \
    && mkdir /data \
    && chown gridform /data
USER gridform

VOLUME /data
EXPOSE 8000

# One worker only: one calculation at a time, one SQLite file.
CMD ["sh", "-c", "exec python -m uvicorn gridform.api:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
