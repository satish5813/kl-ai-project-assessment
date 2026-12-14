# Sandbox for running a team's own Python tests. Started with no network, a read-only file system,
# no privileges and tight memory, CPU and time limits. See app/pipeline/sandbox.py.
FROM python:3.12-slim
RUN pip install --no-cache-dir pytest pytest-timeout requests httpx flask fastapi sqlalchemy pydantic numpy pandas \
    && useradd --uid 1000 --create-home runner
USER runner
WORKDIR /work
