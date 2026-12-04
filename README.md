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
- **AI Business Discovery** — guided start (documents or problem-only), sample templates, input assessment, completeness dashboard, conversational discovery → JSON → OWL via existing engine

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

## Hosting notes

This MVP is a **Streamlit + Python** app (RDFLib, Oxigraph, pySHACL). It is **not compatible with Vercel** (Vercel does not run long-lived Streamlit servers).

Recommended showcase hosts:

1. **Streamlit Community Cloud** — connect the GitHub repo and set main file to `app.py`
2. **Cloud Run (Arthavi)** — `bash deploy.sh` uses project `arthavi-492410` / `asia-south1` with **scale-to-zero**, **max 1 instance**, **1Gi** (low idle cost for short demos). Delete the service after the showcase.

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
discovery.py           AI Business Discovery (draft JSON → OWL)
data/                  Samples, ontology, mappings, graphs, SHACL, discovery
docs/                  Architecture + discovery notes
tests/                 Discovery and regression tests
```

Discovery notes: [docs/DISCOVERY_AGENT.md](docs/DISCOVERY_AGENT.md).

## Licence notes

See [LICENSES.md](LICENSES.md).
