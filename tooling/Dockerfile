# Build tooling (SDK mp-build, pytest). Base image pinned by digest; Python packages locked with hashes in
# requirements.txt (pip-compile --generate-hashes from requirements.in). Dependabot proposes updates to both.
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e
RUN apt-get update && apt-get install -y --no-install-recommends docker.io git && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt && rm /tmp/requirements.txt
WORKDIR /work
