# CN-002 disposable reference only. Build from the generated allowlisted context.
# BASE_IMAGE must be a locally staged digest reference; no package installation.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
WORKDIR /opt/reference
COPY --chown=0:0 app/ app/
COPY --chown=0:0 scripts/ scripts/
COPY --chown=0:0 maxwell_toolkit/ maxwell_toolkit/
COPY --chown=0:0 config/ config/
COPY --chown=0:0 qualification/ qualification/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp TMPDIR=/tmp
USER 10001:10001
ENTRYPOINT ["python", "-m", "scripts.cn001_maxwell_reference"]
