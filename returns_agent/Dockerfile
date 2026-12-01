# Returns agent image (Module 9C). Separate project -> separate image, built from returns_agent/ only.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.1 /uv /bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Layer 1: dependencies only (ADK is big -> cache it)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Layer 2: our code
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH"
RUN useradd --create-home appuser
USER appuser

CMD ["sh", "-c", "exec uvicorn shoppilot_returns.a2a_server:app --host 0.0.0.0 --port ${PORT:-8080}"]
