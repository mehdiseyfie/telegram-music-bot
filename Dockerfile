ARG PYTHON_VERSION=3.12

# --- builder: resolve dependencies into a plain venv ------------------------
FROM python:${PYTHON_VERSION}-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    POETRY_VERSION=2.2.0 \
    POETRY_VIRTUALENVS_CREATE=false

WORKDIR /usr/src/app

RUN pip install "poetry==${POETRY_VERSION}" poetry-plugin-export

COPY pyproject.toml poetry.lock ./

RUN poetry export --without dev --without-hashes -f requirements.txt -o /tmp/requirements.txt \
    && python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

# --- runtime ----------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    LOG_FORMAT=json

WORKDIR /usr/src/app

COPY --from=builder /opt/venv /opt/venv

COPY ./app/ ./app/
COPY ./cli/ ./cli/
COPY ./alembic/ ./alembic/
COPY ./alembic.ini ./alembic.ini

# Runs unprivileged: nothing in the image needs to write to it. The heartbeat
# goes to /tmp, which every user can write.
RUN useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /usr/src/app
USER appuser

# A polling bot serves no HTTP; the running bot touches a heartbeat file and
# this checks its age (see app/core/heartbeat.py).
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD ["python", "-m", "cli", "healthcheck"]

CMD ["python", "-m", "cli", "run-bot"]
