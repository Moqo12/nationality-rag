# Builds the React app, then serves it and the API from one FastAPI process.

FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build


FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.7.13 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1
WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
# The project is installed in place: config.py finds the repo root (and web/dist) from
# its own location.
COPY src ./src
RUN uv sync --frozen --no-dev
COPY --from=web /web/dist ./web/dist

RUN useradd --create-home app
USER app
ENV PATH="/app/.venv/bin:$PATH"

# Render (and most hosts) pass the port in $PORT.
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn nationality_rag.api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
