# Milestone 6 — SHACL + Provenance (teaching notes)

## What Ontology concept is being implemented?

**SHACL** (Shapes Constraint Language) — rules that say what valid instance data must look like.

Example rule:

> Every Battery must have a battery ID.

Also reinforced: **provenance** — who/what produced a fact (`dcterms:source`, `dcterms:created`, `prov:wasGeneratedBy`).

## Why is it required?

RDF can store anything. Without constraints, a Battery with no ID can enter the graph and break downstream reporting. SHACL is the open-standard way to enforce quality.

Provenance answers: “Which source file created this fact, and when?”

## How does the Python code work?

1. Shapes live in `data/shacl/automotive_eol_shapes.ttl`.
2. `governance.py` loads the latest instance Turtle and runs **pySHACL**.
3. Validation results are translated into business messages for the UI.
4. The “missing battery ID” demo adds a temporary invalid Battery to a **copy** of the graph so you can see a failure without damaging Oxigraph.

## What happens to the RDF triples?

Validation reads triples; it does not rewrite them (except the demo, which only mutates an in-memory copy). Provenance triples were already written by Graph Builder in Milestone 4; this page surfaces them.

## How does this relate to Graph.Build?

Enterprise graph platforms usually include a validation / quality gate before publishing. Milestone 6 is that gate, using W3C SHACL.

## How would this look in an enterprise environment?

- Shape libraries versioned with the ontology
- CI checks that reject non-conforming graph loads
- Data steward dashboards with severity / SLA
- Lineage systems linking each triple batch to source systems and approvals

## Try this yourself

1. Generate the Vehicles Batteries graph (Graph Builder).
2. Open **Data Governance** → **Validate current graph** (should mostly conform).
3. Click **Demo: missing battery ID failure** and read the business message.
4. Open **Provenance** and find `dcterms:source = vehicles_batteries.csv`.
