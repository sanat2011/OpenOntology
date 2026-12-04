# OpenOntology — Architecture

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ Streamlit: Discovery │ Studio │ Sources │ Mapping │ Graph │ … │ AI QA   │
└───────┬───────────────────────────────┬─────────────────────┬────────────┘
        │                               │                     │
        ▼                               ▼                     ▼
  discovery.py                   graph_engine.py        ai_assistant.py
  draft JSON → OWL               RDFLib schema          SPARQL + optional
  (Ollama / heuristic)           graph_builder.py       Ollama rephrase
                                 governance.py (SHACL)
```

## Business Discovery path

```text
Business problem
   │
   ▼
AI analysis (suggested only) ──► gap questions (few at a time)
   │
   ▼
User accept / edit / reject / answer / unknown / skip
   │
   ▼
Intermediate business JSON (validated) ──► review screen
   │
   ▼
Confirmed concepts → graph_engine OWL/Turtle + version history
```

## Grounded QA path

```text
User question
   │
   ▼
Intent detect (keywords)
   │
   ▼
SPARQL on Oxigraph  ──► rows + entities + relationships
   │
   ├─ deterministic answer (always)
   └─ optional Ollama rephrase(rows)  [never invent facts]
```

## Design rules

- Knowledge Graph Assistant: LLM is a **narrator**, not a **source of truth**.
- Business Discovery: LLM suggestions are **unconfirmed** until the user accepts; OWL is written only on explicit commit via the existing ontology engine.
