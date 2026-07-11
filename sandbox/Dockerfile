# Tiny Hermes image for OMNI sandboxed workers (Phase 9).
# Usage:  docker build -t hermes-agent:latest .
FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash
ENV HERMES_HOME=/hermes
ENTRYPOINT ["hermes"]
