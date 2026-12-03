# OpenOntology — Architecture (Milestone 7)

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ Streamlit: … Governance │ AI Knowledge Assistant                         │
└───────────────┬───────────────────────────┬──────────────────────────────┘
                │                           │
                ▼                           ▼
         governance.py                 ai_assistant.py
         (SHACL / prov)                 │
                                        ├─ intent → SPARQL
                                        ├─ Oxigraph results
                                        └─ optional Ollama rephrase
                                               (facts only)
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

## Design rule

The LLM is a **narrator**, not a **source of truth**. The Knowledge Graph is the source of truth.
