# Official Linux Codex CLI; the target platform selects x64 or arm64 automatically.
FROM node:22-bookworm-slim AS codex-cli
ARG CODEX_VERSION=0.160.0
RUN npm install --global @openai/codex@${CODEX_VERSION} && npm cache clean --force

# Use a lightweight Python image
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Copy requirements and install dependencies
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends tzdata libstdc++6 && \
    pip install --no-cache-dir -r requirements.txt && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

COPY --from=codex-cli /usr/local/bin/node /usr/local/bin/node
COPY --from=codex-cli /usr/local/lib/node_modules/ /usr/local/lib/node_modules/
RUN ln -s /usr/local/lib/node_modules/@openai/codex/bin/codex.js /usr/local/bin/codex

# Copy the rest of the application
COPY main.py .
COPY apps/ ./apps/
COPY scripts/ ./scripts/

ENV PYTHONUNBUFFERED=1

# Command to run the application
CMD ["python", "main.py"]
