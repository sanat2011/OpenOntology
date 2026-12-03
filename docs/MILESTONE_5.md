# Milestone 5 — Explorer + SPARQL (teaching notes)

## What Ontology concept is being implemented?

**SPARQL** — the standard query language for RDF graphs.

Also practiced:

- **Instance browsing** — look at real `res:` entities
- **Graph patterns** — `?vehicle oo:hasBattery ?battery`
- **OPTIONAL** — keep results when a property is missing
- **FILTER** — narrow results (used internally for search)

## Why is it required?

Once triples exist, people need two ways to explore them:

1. Visual / form-based explorer for business users
2. SPARQL for precise questions developers and analysts ask

## How does the Python code work?

1. `graph_builder.run_sparql()` sends SELECT queries to the Oxigraph store.
2. Explorer helpers wrap common questions (list types, search VIN, entity details).
3. The Explorer page shows attributes + neighbours and draws relationships with PyVis.
4. The SPARQL page loads beginner example queries and shows a result table.

## What happens to the RDF triples?

They are not rewritten. Milestone 5 only **reads** the graph produced in Milestone 4.

## How does this relate to Graph.Build?

After materialisation, Graph.Build-style platforms provide browsing and query consoles. Milestone 5 is that exploration layer.

## How would this look in an enterprise environment?

- Role-based query portals and saved query libraries
- Federated SPARQL across multiple graphs
- Query governance / cost limits
- Graph visualisation products integrated with catalogues

## Try this yourself

1. Ensure Graph Builder has generated the sample CSV graph.
2. In **Knowledge Graph Explorer**, search `BAT-UK-1001`.
3. Open the battery entity and inspect outgoing/incoming links.
4. In **SPARQL Query**, run “Find recyclers assigned to EOL cases”.
