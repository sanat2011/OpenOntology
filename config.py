"""
OpenOntology configuration.
Keeps namespaces and file paths in one place so the rest of the code stays simple.
"""

from pathlib import Path

# Project root (folder that contains this file)
ROOT = Path(__file__).resolve().parent

# Where we store files on disk
DATA_DIR = ROOT / "data"
ONTOLOGY_DIR = DATA_DIR / "ontology"
SAMPLES_DIR = DATA_DIR / "samples"
UPLOADS_DIR = DATA_DIR / "uploads"
MAPPINGS_DIR = DATA_DIR / "mappings"
GRAPHS_DIR = DATA_DIR / "graphs"
OXIGRAPH_DIR = GRAPHS_DIR / "oxigraph_store"
LAST_RUN_FILE = GRAPHS_DIR / "last_run.json"
LAST_VALIDATION_FILE = GRAPHS_DIR / "last_validation.json"
SHACL_DIR = DATA_DIR / "shacl"
SHACL_FILE = SHACL_DIR / "automotive_eol_shapes.ttl"
DISCOVERY_DIR = DATA_DIR / "discovery"
TEMPLATES_DIR = DATA_DIR / "templates"
DISCOVERY_UPLOAD_DIR = DATA_DIR / "discovery_uploads"

# Default ontology file used by Ontology Studio
ONTOLOGY_FILE = ONTOLOGY_DIR / "automotive_eol.ttl"

# RDF namespaces — ontology definitions vs real-world instances
ONTOLOGY_NS = "http://openontology.local/ontology/"
RESOURCE_NS = "http://openontology.local/resource/"

# Oxigraph HTTP endpoint (Docker Compose). Local pyoxigraph store is always used.
OXIGRAPH_URL = "http://localhost:7878"

# Optional local LLM. App works if Ollama is down.
OLLAMA_URL = "http://localhost:11434"
OLLAMA_MODEL = "qwen2.5:7b"

# App metadata
APP_NAME = "OpenOntology"
APP_VERSION = "1.2.0"
APP_TAGLINE = "Enterprise Ontology & Knowledge Graph"
