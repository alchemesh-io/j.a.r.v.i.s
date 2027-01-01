# Build from the repository root:
#   docker build -f services/architecture-builder/Dockerfile -t architecture-builder .
FROM python:3.12-slim
# Interface blocks show the schema of the CRDs they reference (PyYAML parses them).
RUN pip install --no-cache-dir pyyaml==6.0.5

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin builder
WORKDIR /app
# The front matter parser is the one of the governance referential: one implementation, not two.
COPY governance/design-architecture/architecture/work-units/workunits ./workunits
COPY services/architecture-builder/architecture_builder ./architecture_builder
COPY services/architecture-builder/static ./static

ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/healthz',timeout=2)"
ENTRYPOINT ["python", "-m", "architecture_builder", "--host", "0.0.0.0"]
