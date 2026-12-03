# Milestone 3 — Semantic Mapping (teaching notes)

## What Ontology concept is being implemented?

**Semantic mapping** (also called schema mapping or R2RML-style thinking):

- Take a **source field** from a business file (`VIN`, `Battery_Number`)
- Point it at an **ontology class + property** (`Vehicle` + `vin`, `Battery` + `batteryId`)

Also introduced:

- **Entity identifier** — which source field uniquely identifies an instance of a class (needed to mint stable URIs later)
- **Relationship mapping** — which Object Property should connect two classes when both appear in the same row

## Why is it required?

Source systems never agree on names. One feed says `Battery_Number`, another says `battery_number`. The ontology says `batteryId`. Mapping keeps transformation **data-driven** instead of burying column names inside Python `if` statements.

## How does the Python code work?

1. `data_sources.py` discovers the real column names from the selected file.
2. `mappings.py` stores rules in JSON under `data/mappings/`.
3. The Semantic Mapping page lets you pick: Source field → Class → Property.
4. Example mapping files are optional starters; the app does not hardcode those field names in transformation logic.

Example stored rule:

```json
{
  "source_field": "VIN",
  "ontology_class": "Vehicle",
  "ontology_property": "vin",
  "property_kind": "datatype",
  "is_identifier": true
}
```

## What happens to the RDF triples?

Still no instance triples. Mapping JSON is configuration only. Milestone 4 will read these rules to generate RDF.

## How does this relate to Graph.Build?

Graph.Build-style tools have a mapping designer: bind source columns to ontology elements, save the mapping, reuse it on the next file drop. Milestone 3 is that designer in a simple form.

## How would this look in an enterprise environment?

- Versioned mapping projects with approval workflows
- Separate mappings per source system / country / brand
- Automated impact analysis when the ontology changes
- Standards such as R2RML or custom mapping DSLs executed by ETL/graph pipelines

## Try this yourself

1. Open **Semantic Mapping** → **Load example mappings**.
2. Edit `Vehicles Batteries CSV` and confirm `VIN → Vehicle.vin`.
3. Edit `EOL Cases JSON` and confirm `vin → Vehicle.vin` (same ontology, different source name).
4. Create a new mapping for `recyclers.csv` if you want to practice from scratch.
