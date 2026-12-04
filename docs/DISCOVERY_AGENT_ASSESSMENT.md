# Implementation Assessment — AI Business Discovery Agent

**Status:** Assessment complete; implementation landed in `discovery.py` + **AI Business Discovery** UI (`v1.1.0`).  
**Goal:** Extend OpenOntology so a business user can start from a plain-English problem and progressively discover a reviewable business model before committing OWL to disk.

---

## 1. Existing architecture

| Layer | Implementation |
|-------|----------------|
| UI | Single Streamlit app (`app.py`, ~1.3k lines) with sidebar page radio |
| Ontology CRUD | `graph_engine.py` via RDFLib (OWL Class / ObjectProperty / DatatypeProperty) |
| Sources | `data_sources.py` — CSV/JSON upload + preview (`data/samples`, `data/uploads`) |
| Mapping | `mappings.py` — reusable JSON field/relationship maps |
| Graph materialisation | `graph_builder.py` — mapping → RDF instances + provenance → Turtle + Oxigraph |
| Validation | `governance.py` — pySHACL + provenance listing |
| AI today | `ai_assistant.py` — SPARQL-grounded Q&A; optional Ollama **rephrase only** |
| Config | `config.py` — paths, `oo:` / `res:` namespaces, Ollama URL/model |
| Deploy | Docker / Cloud Run (`deploy.sh`), not Vercel-compatible |

There is **no FastAPI**, **no separate frontend**, **no SQL/Mongo ontology DB**, and **no LangChain/LangGraph**. That keeps the POC simple and should stay the default.

```text
Streamlit (app.py)
  ├─ Ontology Studio ──► graph_engine ──► data/ontology/*.ttl
  ├─ Data Sources ─────► data_sources ──► samples/uploads
  ├─ Semantic Mapping ─► mappings JSON
  ├─ Graph Builder ────► RDF instances ──► Oxigraph (+ Turtle)
  ├─ Explorer / SPARQL ► read Oxigraph
  ├─ Governance ───────► pySHACL
  └─ AI Assistant ─────► SPARQL facts (+ optional Ollama narrative)
```

---

## 2. Current features (preserve)

1. Ontology Studio — create/edit/delete classes & properties; Turtle export; class map  
2. Data Sources — CSV/JSON browse/upload/preview  
3. Semantic Mapping — source field → class/property; relationship rules  
4. Graph Builder — generate KG, Oxigraph persist, Turtle download  
5. Knowledge Graph Explorer — search/filter entities, neighbourhood PyVis  
6. SPARQL Query — editor + examples  
7. Data Governance — SHACL + provenance  
8. AI Knowledge Assistant — grounded answers over existing graph  

Demo domain today: **Automotive Battery EOL** (seeded ontology, samples, mappings, SHACL).

---

## 3. Existing ontology data structure

**Namespaces**

- Schema: `http://openontology.local/ontology/` (`oo:`)
- Instances: `http://openontology.local/resource/` (`res:`)

**Representation (RDF/OWL)**

| Business idea | RDF construct | API |
|---------------|---------------|-----|
| Entity type | `owl:Class` + `rdfs:label` / `rdfs:comment` | `add_class`, `list_classes`, … |
| Relationship | `owl:ObjectProperty` + `rdfs:domain` / `rdfs:range` | `add_object_property`, … |
| Attribute | `owl:DatatypeProperty` + XSD range + `oo:mandatory` | `add_datatype_property`, … |

Storage of schema: Turtle file (`data/ontology/automotive_eol.ttl`), loaded into an in-memory RDFLib `Graph` in Streamlit session.

There is **no first-class Domain / Sub-domain / Project / Business-rule model** in RDF today. Those concepts exist only informally (seed comments, UI copy). Discovery will need a **draft JSON model** before OWL commit.

---

## 4. Existing storage mechanism

| Asset | Store |
|-------|--------|
| Ontology schema | Turtle on disk + session RDFLib graph |
| Source files | Filesystem (`data/samples`, `data/uploads`) |
| Mappings | JSON under `data/mappings/` |
| Instance KG | Local Oxigraph store (`data/graphs/oxigraph_store`) + `latest_instances.ttl` |
| SHACL | `data/shacl/automotive_eol_shapes.ttl` |
| Run / validation status | JSON under `data/graphs/` |

Reusable pattern for Discovery drafts: **JSON project files under a new folder** (e.g. `data/discovery/`), then call `graph_engine` only after user acceptance.

---

## 5. Components that can be reused

| Component | Reuse for Discovery |
|-----------|---------------------|
| Streamlit nav + page pattern | Add **AI Business Discovery** page |
| `graph_engine.add_*` | Commit accepted entities/attrs/relationships to OWL |
| Ontology Studio UI patterns | Review/edit tables, accept/reject rows |
| `data_sources.save_upload` / preview | Optional supporting CSV/JSON (extend types carefully) |
| `ai_assistant.check_ollama` + `/api/chat` | Structured LLM analysis (new prompts; not SPARQL rephrase) |
| PyVis class map | Visualise proposed entity/relationship draft |
| `config.OLLAMA_*` | Same optional local LLM; app must work if Ollama is down |
| Turtle export | After commit, user already has Studio export |

**Do not reuse blindly:** `answer_question` intent→SPARQL path (graph QA ≠ business discovery). Keep Discovery as a separate module.

---

## 6. Gaps vs the new requirement

| Requirement | Today | Change needed |
|-------------|-------|---------------|
| Project from plain-English problem | Missing | New Discovery wizard + project store |
| Domains / sub-domains | Missing as model | Draft JSON schema + UI |
| Missing-info questions / progressive dialogue | Missing | Clarifying-question loop in Discovery service |
| Review accept/reject before ontology write | Partial (Studio is manual only) | Staging draft → explicit “Commit to Ontology” |
| Supporting PDF/Word/Excel | CSV/JSON/Excel via pandas/openpyxl only | Phase 1: text+CSV/XLSX/JSON; PDF/DOCX later if needed |
| Multi-ontology / multi-project | Single default TTL | Per-project draft JSON; commit can target new or current ontology file |
| Deterministic offline mode | Ollama optional for QA | Discovery needs heuristic fallback if Ollama unavailable |

---

## 7. Recommended design (extend, don’t rebuild)

### New files (minimal)

- `discovery.py` — project CRUD, draft schema, Ollama analysis, clarifying questions, commit-to-ontology  
- `data/discovery/*.json` — saved discovery projects  
- Streamlit page in `app.py`: **AI Business Discovery**  
- Optional: `docs/DISCOVERY_AGENT.md` teaching/run notes  

### Draft project JSON (business language first)

```json
{
  "id": "vehicle-inventory-visibility",
  "name": "Vehicle Inventory Visibility",
  "business_area": "Automotive logistics",
  "problem": "...",
  "expected_outcome": "...",
  "documents": [],
  "status": "draft|reviewed|committed",
  "analysis": {
    "objectives": [],
    "challenges": [],
    "outcomes": [],
    "capabilities": [],
    "domains": [{"name": "Inventory", "sub_domains": ["Finished Vehicle Stock"], "status": "proposed|accepted|rejected"}],
    "entities": [{"name": "Vehicle", "definition": "...", "status": "proposed"}],
    "attributes": [{"entity": "Vehicle", "name": "vin", "datatype": "string", "status": "proposed"}],
    "relationships": [{"name": "storedAt", "from": "Vehicle", "to": "Compound", "status": "proposed"}],
    "events": [],
    "lifecycle_stages": [],
    "rules": [],
    "data_requirements": [],
    "roles": []
  },
  "open_questions": [{"id": "q1", "question": "...", "answer": null}],
  "committed_ontology_path": null
}
```

### Commit path (only after accept)

For each **accepted** item:

1. Domain/sub-domain → store as annotations or `rdfs:comment` / lightweight `oo:domain` tags (avoid inventing a heavy meta-ontology in v1)  
2. Entity → `graph_engine.add_class`  
3. Attribute → `add_datatype_property`  
4. Relationship → `add_object_property` (domain/range = accepted entity classes)  
5. `save_ontology` to a project-specific or selected TTL  
6. User continues in Ontology Studio / Mapping / Graph Builder unchanged  

### AI behaviour

- Prefer **JSON-schema-constrained** Ollama responses.  
- Present **business wording** in UI; map to OWL only at commit.  
- User must edit/accept/reject; never auto-write OWL.  
- If Ollama down: keyword/template bootstrap from problem text + empty slots + clarifying questions (POC still usable).

---

## 8. Implementation phases (proposed)

| Phase | Scope |
|-------|--------|
| **A** | Assessment (this doc) + nav stub + project create/save UI |
| **B** | Stage 1 input + Stage 2 AI analysis (structured draft) + accept/reject UI |
| **C** | Clarifying questions / progressive refinement |
| **D** | Commit accepted draft → `graph_engine` OWL + open in Ontology Studio |
| **E** | Richer docs (PDF/DOCX) + optional SHACL stubs from accepted mandatory attrs |

Do **not** introduce React, FastAPI, Kafka, LangChain, or a second graph DB unless a concrete limitation appears.

---

## 9. Risks / decisions to confirm

1. **Ontology file strategy:** overwrite `automotive_eol.ttl` vs create `data/ontology/<project>.ttl` (recommend **new file per project**).  
2. **Domain modelling depth:** annotation-only in v1 vs full SKOS/OWL domain classes.  
3. **Cloud Run:** Ollama usually unavailable remotely — Discovery must degrade gracefully (same as AI Assistant).  
4. Prompt text was cut off mid Stage 2 (“Vehicle moves…”); Stages 3+ (dialogue, commit UX) should be confirmed before coding beyond Phase B.

---

## 10. Verdict

The existing POC is a good base: Streamlit + RDFLib ontology CRUD + Oxigraph instance graph + optional Ollama.  
**AI Business Discovery** should be a **new draft-and-review module** that feeds the existing Ontology Studio APIs on explicit user commit—without replacing Graph Builder, Mapping, SPARQL, Governance, or grounded QA.
