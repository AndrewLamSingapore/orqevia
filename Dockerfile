FROM public.ecr.aws/amazonlinux/amazonlinux@sha256:61651abb4788ccd16a5b9425e6f0827798b9750ec9d038b2e8c23181972edcfa
USER 0
RUN dnf install -y --releasever=2023.12.20261210 python3.12 python3.12-pip expat-2.11.0-1.amzn2023.0.1 ca-certificates libgcc libstdc++ && dnf clean all && python3.12 -m venv /opt/orqevia-venv
ENV PATH=/opt/orqevia-venv/bin:$PATH HOME=/home/orqevia

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
RUN mkdir -p /run/orqevia-tls
COPY requirements.pip-security.txt ./
RUN python -m pip install --no-cache-dir --no-deps --require-hashes --index-url https://pypi.org/simple -r requirements.pip-security.txt

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Keep the optional installed PostgreSQL adapter available when one qualified
# image is used for the existing backend, interface and worker service roles.
COPY requirements-postgres.txt ./
ARG ORQEVIA_POSTGRES_ENABLED=0
RUN if [ "$ORQEVIA_POSTGRES_ENABLED" = "1" ]; then pip install --no-cache-dir -r requirements-postgres.txt; fi

# Install the reviewed upstream MBTI-in-Thoughts runtime wheel. Its research
# dependency declarations are removed because that pinned Torch/LangChain
# environment conflicts with ORQEVIA's production dependency closure.
# Mount the wheel only during installation; do not retain its archive in an image layer.
RUN --network=none --mount=type=bind,source=vendor/MBTI-in-Thoughts-1.0.0/mbti_in_thoughts-1.0.0-1orqevia-py3-none-any.whl,target=/tmp/mbti_in_thoughts-1.0.0-1orqevia-py3-none-any.whl \
    python -m pip --disable-pip-version-check install --no-cache-dir --no-deps /tmp/mbti_in_thoughts-1.0.0-1orqevia-py3-none-any.whl

COPY app ./app
COPY scripts/intelligence_healthcheck.py ./scripts/intelligence_healthcheck.py
COPY mbti_in_thoughts ./mbti_in_thoughts
COPY config ./config
COPY skills ./skills
# Current architecture facts are in config; historical Golden records are not runtime authority.
# Only the verifier's public key metadata is needed in the runtime image.
COPY governance/agent-cert-verifier-azure-pins.json ./governance/agent-cert-verifier-azure-pins.json
COPY clients/pwa/index.html clients/pwa/recovery.js clients/pwa/release.mjs clients/pwa/app.mjs clients/pwa/core.mjs clients/pwa/storage.mjs clients/pwa/style.css clients/pwa/sw.js clients/pwa/voice.mjs clients/pwa/manifest.webmanifest clients/pwa/i18n.mjs ./app/pwa_static/
COPY clients/pwa/reset.html clients/pwa/reset.mjs ./app/pwa_static/
COPY clients/pwa/dashboard.mjs ./app/pwa_static/
COPY clients/pwa/academy.mjs ./app/pwa_static/
COPY clients/pwa/projects.html clients/pwa/projects.css clients/pwa/projects.mjs ./app/pwa_static/
COPY clients/pwa/intelligence.mjs clients/pwa/integration-panels.mjs ./app/pwa_static/
COPY clients/pwa/knowledge.mjs clients/pwa/workspace-tools.mjs ./app/pwa_static/
COPY clients/pwa/command-map.mjs clients/pwa/command-map.css clients/pwa/agent-readiness.json clients/pwa/registry.json ./app/pwa_static/
COPY clients/pwa/vendor ./app/pwa_static/vendor
COPY clients/pwa/icons ./app/pwa_static/icons
COPY clients/public ./app/public_static
COPY clients/shared ./app/shared_static
COPY clients/pwa/sovereign.mjs clients/pwa/operations.mjs ./app/pwa_static/
COPY clients/pwa/intelligence-capabilities.mjs ./app/pwa_static/
COPY clients/pwa/activity-pockets.mjs ./app/pwa_static/
COPY clients/pwa/command-center.mjs ./app/pwa_static/

# Keep revision metadata after dependency installation so a new source commit
# does not invalidate the expensive, reproducible requirements layer.
ARG ORQEVIA_RUNTIME_REVISION=UNKNOWN
ENV ORQEVIA_RUNTIME_REVISION=$ORQEVIA_RUNTIME_REVISION
LABEL org.opencontainers.image.revision=$ORQEVIA_RUNTIME_REVISION

EXPOSE 8000

# Fatal-fault diagnostics contain frame locations, not locals or source values.
# No timer, signal injection, core dump or additional privilege is introduced.
RUN mkdir -p /data /home/orqevia && chown 1001:0 /data /run/orqevia-tls /home/orqevia
USER 1001
CMD ["python", "-X", "faulthandler", "-m", "uvicorn", "app.production_entry:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
