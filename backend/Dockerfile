# Backend image for Render (or any Docker host). Build from the repository root:
#   docker build -f backend/Dockerfile -t claims-ai-api .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CLAIMS_QDRANT_PATH=/srv/data/qdrant

WORKDIR /srv
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

# Code, the policy knowledge base, and the synthetic sample inputs served by /api/v1/samples.
COPY backend/app backend/app
COPY backend/knowledge_base backend/knowledge_base
COPY evaluation/claims evaluation/claims

# Run as a normal user; the search index is rebuilt here at startup when missing.
RUN useradd --create-home app && mkdir -p /srv/data && chown app /srv/data
USER app

EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
