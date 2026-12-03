# OpenOntology

Open-source **Enterprise Ontology and Knowledge Graph** MVP inspired by Graph.Build-style workflows.

Demo domain: **Automotive Battery End-of-Life (EOL)**.

## Features

- **Ontology Studio** — define classes, object properties, datatype properties; export Turtle
- **Data Sources** — upload/preview CSV and JSON
- **Semantic Mapping** — map source fields to ontology properties (reusable JSON)
- **Graph Builder** — generate RDF triples with provenance; persist in Oxigraph
- **Knowledge Graph Explorer** — browse entities, relationships, search by VIN / Battery ID / Case ID
- **SPARQL Query** — query editor with starter examples
- **Data Governance** — SHACL validation + provenance view
- **AI Knowledge Assistant** — natural-language Q&A grounded in SPARQL (optional Ollama)

## Quick start (local)

```bash
cd /Users/sanat/OpenOntology
uv venv --python 3.11 .venv
source .venv/bin/activate
uv pip install -r requirements.txt

python -c "from graph_engine import seed_automotive_eol_ontology; seed_automotive_eol_ontology()"
python -c "from mappings import seed_example_mappings; seed_example_mappings(force=True)"

streamlit run app.py
```

Open http://localhost:8501 (or 8502 if 8501 is busy).

## Docker

```bash
docker compose up --build
```

- App: http://localhost:8501  
- Oxigraph: http://localhost:7878  

## Google Cloud Run

```bash
# Deploys to Arthavi GCP project (asia-south1) as Cloud Run service "openontology"
export GCP_PROJECT=arthavi-492410
export REGION=asia-south1
bash deploy.sh
```

## Namespaces

| Purpose | URI |
|---------|-----|
| Ontology | `http://openontology.local/ontology/` |
| Instances | `http://openontology.local/resource/` |

## Project layout

```text
app.py                 Streamlit UI
graph_engine.py        Ontology (RDFLib)
data_sources.py        CSV/JSON sources
mappings.py            Semantic mappings
graph_builder.py       RDF generation + Oxigraph
governance.py          SHACL + provenance
ai_assistant.py        SPARQL-grounded Q&A
data/                  Samples, ontology, mappings, graphs, SHACL
docs/                  Architecture notes
```

## Licence notes

See [LICENSES.md](LICENSES.md).
