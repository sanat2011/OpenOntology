# Milestone 2 — Data Sources (teaching notes)

## What Ontology concept is being implemented?

None yet — and that is intentional.

Milestone 2 is about **source data**: the raw business files that exist *before* semantic modelling is applied. In enterprise architecture this sits outside the ontology.

Related vocabulary you will use next:

- **Source schema** — column / field names from CSV or JSON
- **Instance data** — real rows about vehicles, batteries, cases
- **Separation of concerns** — keep source systems independent from the ontology

## Why is it required?

Real companies already have spreadsheets and JSON feeds with names like `Battery_Number` or `VIN`. You must be able to **see and understand those fields** before you map them to ontology properties such as `batteryId` or `vin`.

If you hardcode column names into transformation code, every new feed needs a code change. Milestone 2 stores files and describes their fields so Milestone 3 can map them generically.

## How does the Python code work?

1. Sample files live in `data/samples/`.
2. User uploads are saved to `data/uploads/`.
3. `data_sources.py` loads CSV with pandas and JSON with `json` + `pandas.json_normalize`.
4. The Data Sources page shows metadata, a field catalogue, and a preview table.
5. No RDF triples are created from these rows yet.

## What happens to the RDF triples?

Nothing new. The ontology Turtle from Milestone 1 is unchanged. Source rows are still tabular data on disk.

## How does this relate to Graph.Build?

Graph.Build-style platforms usually have a **data source / dataset** step: connect or upload files, inspect schema, then map. Milestone 2 is that inspect step.

## How would this look in an enterprise environment?

- Connectors to databases, object storage, or APIs instead of only file upload
- Data catalogues (schema registry) with owners and freshness SLAs
- PII classification before graph materialisation
- Versioned snapshots of each extract for audit / replay

## Sample files included

| File | Format | Purpose |
|------|--------|---------|
| `vehicles_batteries.csv` | CSV | Denormalised vehicle + battery + case journey |
| `eol_cases.json` | JSON | EOL case records with related business fields |
| `recyclers.csv` | CSV | Recycler reference list |

## Try this yourself

1. Open **Data Sources**.
2. Select `vehicles_batteries.csv` and note fields such as `VIN` and `Battery_Number`.
3. Open `eol_cases.json` and compare field names (`vin`, `battery_number`) — same business ideas, different source naming.
4. Upload your own small CSV and confirm it appears under kind `upload`.
