FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY trial_prescreening/ ./trial_prescreening/
COPY alembic.ini ./
COPY migrations/ ./migrations/

USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "trial_prescreening.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
