# Base image for Error Twin containers.
# Twins run with: --network none, CPU/memory/PID limits, --read-only rootfs, --cap-drop ALL,
# no-new-privileges, non-root user 10001. The Docker socket is NEVER mounted into a twin.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1

# Common test/runtime packages so most Python web projects can be tested without network access.
RUN pip install --no-cache-dir \
      pytest==8.3.4 httpx==0.28.1 fastapi==0.115.6 flask==3.1.0 sqlalchemy==2.0.36 \
      requests==2.32.4 jinja2==3.1.6 pydantic==2.10.4 \
 && useradd --uid 10001 --create-home --shell /usr/sbin/nologin twin

USER 10001:10001
WORKDIR /twin
