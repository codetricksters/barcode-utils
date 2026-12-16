# syntax=docker/dockerfile:1
# Spec 05, seção 6. Multi-stage, sem apt na imagem padrão (RNF-5).
ARG INSTALL_OCR=false

FROM python:3.12-slim AS builder
ARG INSTALL_OCR
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=0 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN --mount=type=cache,target=/root/.cache/uv \
    EXTRAS="--extra all"; \
    if [ "$INSTALL_OCR" = "true" ]; then EXTRAS="$EXTRAS --extra ocr"; fi; \
    uv sync --frozen --no-dev --no-install-project $EXTRAS
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    EXTRAS="--extra all"; \
    if [ "$INSTALL_OCR" = "true" ]; then EXTRAS="$EXTRAS --extra ocr"; fi; \
    uv sync --frozen --no-dev --no-editable $EXTRAS

FROM python:3.12-slim AS runtime
ARG INSTALL_OCR
RUN if [ "$INSTALL_OCR" = "true" ]; then \
      apt-get update && apt-get install -y --no-install-recommends tesseract-ocr \
      && rm -rf /var/lib/apt/lists/*; \
    fi
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BD_POOL_WORKERS=2 \
    BD_WORKER_MEMORY_MB=2048
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status == 200 else 1)"]
CMD ["uvicorn", "barcode_utils.adapters.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]
