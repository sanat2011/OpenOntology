# Milestone 4 — Graph Builder + Oxigraph (teaching notes)

## What Ontology concept is being implemented?

**Instance data** (ABox) as RDF triples, separate from the **ontology** (TBox).

- `oo:Vehicle` is a class (schema)
- `res:Vehicle/WBA8E9G50JNU12345` is a real vehicle (instance)
- `oo:hasBattery` links two instances
- `dcterms:source` / `prov:wasGeneratedBy` record **provenance**

## Why is it required?

An ontology alone is a dictionary. A Knowledge Graph needs facts about real business objects. Graph Builder materialises those facts using mapping rules so the code stays generic.

## How does the Python code work?

1. Load mapping JSON + source rows + ontology.
2. For each identifier mapping, mint a URI: `http://openontology.local/resource/{Class}/{id}`.
3. Add `rdf:type` and datatype property triples from field mappings.
4. Add object-property links from relationship mappings when both ends exist in the row.
5. Attach provenance (source file, timestamp, generation activity).
6. Write Turtle under `data/graphs/`.
7. Load triples into a local **Oxigraph** store (`pyoxigraph`). Optionally POST to Docker Oxigraph on `:7878`.

## What happens to the RDF triples?

They move from “configuration + tables” into a queryable graph:

```turtle
res:Vehicle/WBA8E9G50JNU12345 a oo:Vehicle ;
    oo:vin "WBA8E9G50JNU12345" ;
    oo:hasBattery res:Battery/BAT-UK-1001 ;
    dcterms:source "vehicles_batteries.csv" .
```

## How does this relate to Graph.Build?

This is the **materialise / publish graph** step after mapping: transform sources into RDF and load a graph database.

## How would this look in an enterprise environment?

- Incremental loads and named graphs per batch
- Separate staging vs curated graphs
- Strong provenance and data lineage platforms
- Clustered RDF stores / graph warehouses with monitoring and access control

## Try this yourself

1. Open **Graph Builder**.
2. Select `Vehicles Batteries CSV`.
3. Click **Generate Knowledge Graph**.
4. Download the Turtle file and find a `hasBattery` triple.
5. Run the sample SPARQL check for vehicles with batteries.
