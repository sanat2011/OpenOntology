FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    STREAMLIT_SERVER_HEADLESS=true

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.py graph_engine.py data_sources.py mappings.py graph_builder.py governance.py ai_assistant.py app.py discovery.py discovery_docs.py ./
COPY data ./data
COPY docs ./docs
COPY tests ./tests

# Seed sample mappings at image build so demo works on first open
RUN python -c "from graph_engine import seed_automotive_eol_ontology; seed_automotive_eol_ontology()" \
 && python -c "from mappings import seed_example_mappings; seed_example_mappings(force=True)"

EXPOSE 8080

# Cloud Run sets PORT; default to 8080 locally in containers
CMD ["sh", "-c", "streamlit run app.py --server.address=0.0.0.0 --server.port=${PORT:-8080} --browser.gatherUsageStats=false"]
