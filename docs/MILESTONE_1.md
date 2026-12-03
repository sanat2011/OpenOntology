# Milestone 1 — Ontology Studio (teaching notes)

## What Ontology concept is being implemented?

- **OWL Class** — a type of business thing (`Vehicle`, `Battery`).
- **Object Property** — a relationship between two classes (`Vehicle hasBattery Battery`).
- **Datatype Property** — a simple attribute (`Vehicle vin xsd:string`).
- **Namespace** — a shared URI prefix so every concept has a stable identity.
- **Turtle (.ttl)** — a readable text format for writing RDF triples.

## Why is it required?

Without a shared vocabulary, every spreadsheet invents its own column names. An ontology is the agreed dictionary. Mapping, validation and SPARQL all depend on it.

## How does the Python code work?

1. `config.py` stores namespaces and file paths.
2. `graph_engine.py` uses RDFLib to add triples such as:
   - `(oo:Vehicle, rdf:type, owl:Class)`
   - `(oo:hasBattery, rdfs:domain, oo:Vehicle)`
   - `(oo:hasBattery, rdfs:range, oo:Battery)`
3. `app.py` is a Streamlit form UI that calls those functions and saves Turtle to disk.

## What happens to the RDF triples?

They live only in the ontology file (`data/ontology/automotive_eol.ttl`). No instance data and no Oxigraph writes yet. Export downloads the same triples as Turtle.

## How does this relate to Graph.Build?

In Graph.Build-like workflows you first design the semantic model, then map sources, then generate the graph. Milestone 1 is the model-design step.

## How would this look in an enterprise environment?

- Ontology governed in Git with review/approval.
- Versioned OWL files (or a catalogue such as TopBraid / Protégé server).
- Separate environments for draft vs published vocabularies.
- Change control so mappings and SHACL rules pin to an ontology version.

## Try this yourself

1. Open **Ontology Studio**.
2. Add a class `Warehouse`.
3. Add object property `storedAt` with domain `Battery` and range `Warehouse`.
4. Export Turtle and find `oo:Warehouse` and `oo:storedAt` in the file.
5. Click **Reload seed ontology** to restore the Automotive EOL starter model.
