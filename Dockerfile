# One image for the web and worker services (docs/deployment.md). No secrets are baked in.
FROM python:3.13-slim AS build
# git: uv fetches the pinned hfx-tools Git dependency (ADR 0009). ca-certificates: HTTPS to
# GitHub. Build stage only; the runtime image below does not get git.
RUN apt-get update \
  && apt-get install -y --no-install-recommends git ca-certificates \
  && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
# --locked: fail if uv.lock does not match pyproject.toml, so the image uses exactly the lock.
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.13-slim
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --system --uid 10001 --no-create-home app
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY . .
# Build-time value only so collectstatic can import settings. Not used at runtime.
RUN DJANGO_SECRET_KEY=build-only-not-a-secret python manage.py collectstatic --noinput
USER app
EXPOSE 8000
# Sends the first allowed host as Host so ALLOWED_HOSTS accepts the probe.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import os,sys,urllib.request as u; r=u.Request('http://127.0.0.1:8000/healthz', headers={'Host': os.environ['DJANGO_ALLOWED_HOSTS'].split(',')[0]}); sys.exit(u.urlopen(r, timeout=4).status != 200)"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--access-logfile", "-"]
