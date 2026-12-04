# AI Business Discovery

Guided path from a plain-English business problem to a reviewable intermediate JSON model and then OWL via the existing `graph_engine`.

## Journey

1. Create New Project — choose **documents** or **business problem only**
2. Download sample input template / view completed Automotive Vehicle Inventory example (optional)
3. Enter guided fields with contextual help, or upload supporting files
4. AI assesses explicit / suggested / missing / conflicting / unknown information
5. Completeness dashboard (no fake %); progressive discovery questions
6. Accept, edit, or reject domains, entities, relationships
7. Review business model → intermediate JSON
8. Confirm concepts → Generate OWL Turtle via existing `graph_engine`
9. Validation report (technical vs business warnings vs open questions)
10. Save / resume drafts; version / publish lifecycle

## Module

| File | Role |
|------|------|
| `discovery.py` | Projects, analysis, gaps, assessment, completeness, OWL commit |
| `discovery_docs.py` | Templates, upload guidance, text extraction |
| `data/templates/` | Blank template + Automotive Vehicle Inventory sample (`.docx` / `.md`) |
| `data/discovery/*.json` | Saved sessions |
| `data/discovery_uploads/` | Supporting documents for discovery |
| `app.py` → **AI Business Discovery** | Guided Streamlit UI |

## AI rules

- Every suggestion is marked **AI-generated and unconfirmed** until the user confirms.
- Inferred items are not treated as established facts.
- Unknown answers remain open questions and do not block further discovery.
- Domains are suggested from capabilities / ownership — not app or database names.
- Commit uses `graph_engine` only (no second ontology engine).

## Tests

```bash
.venv/bin/python -m pytest tests/test_discovery.py -q
```

## Assessment

See [DISCOVERY_AGENT_ASSESSMENT.md](DISCOVERY_AGENT_ASSESSMENT.md) for the Phase-1 fit analysis.
