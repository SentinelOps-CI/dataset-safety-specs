# Python-primary runtime image for ds-guard
# (Rust crate remains library + optional CLI; this image ships the HTTP server.)

FROM python:3.11-slim AS runtime

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 dsguard \
    && useradd --system --uid 10001 --gid dsguard --home-dir /app --shell /usr/sbin/nologin dsguard

COPY extracted/python/ /app/python/
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir /app/python

# Optional runtime safety kernel (used when RUNTIME_SAFETY_KERNEL=enabled)
COPY python/runtime_safety_kernel.py /app/runtime_safety_kernel.py

COPY extracted/monitoring/ /app/monitoring/

ENV PYTHONPATH=/app \
    PORT=8080 \
    RUNTIME_SAFETY_KERNEL=enabled \
    GUARD_POLICY=compliance

EXPOSE 8080

USER dsguard

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT}/ready" || exit 1

CMD ["python", "-m", "ds_guard.server"]
