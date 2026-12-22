# Mesa Pre-Read Generator - container for Render (free plan) or any Docker host.
# Secrets are NOT baked in: set them as environment variables on Render (see README "Deploy on Render").
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HOST=0.0.0.0 \
    PORT=10000 \
    PREREAD_COOKIE_SECURE=1 \
    PREREAD_REQUIRE_LOGIN=1 \
    TRUST_PROXY=1 \
    DISABLE_AUTOUPDATER=1 \
    CLAUDE_BIN=/home/app/.local/bin/claude

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates git ripgrep \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 app

WORKDIR /app
COPY requirements.txt .
RUN pip install --root-user-action=ignore -r requirements.txt \
 && mkdir -p /app/cache /app/output /app/data /app/work /app/knowledge \
 && chown -R app:app /app

# Claude Code (native installer) for the non-root user. Auth comes from CLAUDE_CODE_OAUTH_TOKEN at runtime
# (made on your PC with `claude setup-token`, uses the Claude Max plan, not an API key).
USER app
RUN curl -fsSL https://claude.ai/install.sh | bash \
 && /home/app/.local/bin/claude --version \
 && echo '{"hasCompletedOnboarding": true}' > /home/app/.claude.json
ENV PATH=/home/app/.local/bin:$PATH

COPY --chown=app:app . .

EXPOSE 10000
HEALTHCHECK --interval=60s --timeout=5s CMD curl -fsS "http://127.0.0.1:${PORT}/healthz" || exit 1
CMD ["python", "server.py"]
