FROM python:3.12-slim
WORKDIR /app
COPY orqevia_backend/requirements*.txt .
RUN pip install --no-cache-dir -r requirements-pilot.txt && pip check
COPY orqevia_backend/ /app/
COPY tests/fixtures/orqevia-portable-inventory-v1.json /tests/fixtures/
RUN groupadd --gid 10001 oq && useradd --system --uid 10001 --gid 10001 oq && test -f workspace/_canonical_scaffolding.py && test -f workspace/_canonical_source_catalog.json
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
# Qualification image; no listener or public signup by default.
CMD ["python", "manage.py", "check"]
