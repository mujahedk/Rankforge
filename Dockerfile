FROM python:3.12-slim

WORKDIR /app

# Install dependencies first (cached layer when source changes)
COPY pyproject.toml .
RUN pip install --no-cache-dir -e ".[standard]" 2>/dev/null || \
    pip install --no-cache-dir fastapi "uvicorn[standard]" httpx jinja2 python-multipart

# Copy source
COPY src/ src/
COPY data/ data/
COPY scripts/ scripts/

RUN pip install --no-cache-dir -e .

# var/ is mounted at runtime (contains SQLite shard databases)
RUN mkdir -p var

EXPOSE 8000
