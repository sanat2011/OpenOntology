"""
Data Governance — Milestone 6.

SHACL validation with business-friendly messages, plus provenance summaries.
Uses pySHACL on RDFLib graphs (ontology stays independent of the store).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pyshacl import validate
from rdflib import RDF, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS

import graph_builder as gb
import graph_engine as ge
from config import (
    GRAPHS_DIR,
    ONTOLOGY_NS,
    RESOURCE_NS,
    SHACL_DIR,
    SHACL_FILE,
    LAST_VALIDATION_FILE,
)

OO = Namespace(ONTOLOGY_NS)
RES = Namespace(RESOURCE_NS)
SH = Namespace("http://www.w3.org/ns/shacl#")


def ensure_governance_dirs() -> None:
    """Create SHACL / graph folders if missing."""
    SHACL_DIR.mkdir(parents=True, exist_ok=True)
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)


def load_shapes(path: Path | None = None) -> Graph:
    """Load SHACL shapes Turtle."""
    path = path or SHACL_FILE
    if not path.exists():
        raise FileNotFoundError(f"SHACL shapes file not found: {path}")
    g = Graph()
    g.parse(path, format="turtle")
    return g


def load_instance_graph() -> Graph:
    """
    Load the latest generated instance Turtle into RDFLib.
    Falls back to an empty graph if nothing has been generated yet.
    """
    ensure_governance_dirs()
    latest = GRAPHS_DIR / "latest_instances.ttl"
    g = Graph()
    g.bind("oo", OO)
    g.bind("res", RES)
    if latest.exists():
        g.parse(latest, format="turtle")
    return g


def _local_name(uri: Any) -> str:
    text = str(uri)
    if "#" in text:
        return text.rsplit("#", 1)[-1]
    return text.rstrip("/").rsplit("/", 1)[-1]


def _business_message(raw_message: str, path: str, focus: str) -> str:
    """Prefer the SHACL sh:message; otherwise build a plain-English fallback."""
    msg = (raw_message or "").strip()
    if msg:
        return msg
    prop = _local_name(path) if path else "required property"
    entity = _local_name(focus) if focus else "entity"
    return f"{entity} is missing required value for {prop}."


def parse_shacl_results(results_graph: Graph) -> list[dict[str, str]]:
    """Turn SHACL ValidationReport triples into simple row dicts."""
    rows: list[dict[str, str]] = []
    for result in results_graph.subjects(RDF.type, SH.ValidationResult):
        focus = results_graph.value(result, SH.focusNode)
        path = results_graph.value(result, SH.resultPath)
        message = results_graph.value(result, SH.resultMessage)
        severity = results_graph.value(result, SH.resultSeverity)
        source = results_graph.value(result, SH.sourceShape)
        rows.append(
            {
                "entity": str(focus) if focus else "",
                "entity_label": _local_name(focus) if focus else "",
                "property": _local_name(path) if path else "",
                "message": _business_message(
                    str(message) if message else "",
                    str(path) if path else "",
                    str(focus) if focus else "",
                ),
                "severity": _local_name(severity) if severity else "Violation",
                "shape": _local_name(source) if source else "",
            }
        )
    return sorted(rows, key=lambda r: (r["entity_label"], r["property"], r["message"]))


def validate_data_graph(
    data_graph: Graph | None = None,
    shapes_graph: Graph | None = None,
) -> dict[str, Any]:
    """
    Run pySHACL validation and return a summary for the UI.
    """
    ensure_governance_dirs()
    data_graph = data_graph if data_graph is not None else load_instance_graph()
    shapes_graph = shapes_graph if shapes_graph is not None else load_shapes()

    conforms, results_graph, results_text = validate(
        data_graph=data_graph,
        shacl_graph=shapes_graph,
        ont_graph=None,
        inference="rdfs",
        abort_on_first=False,
        meta_shacl=False,
        advanced=False,
        js=False,
        debug=False,
    )
    failures = [] if conforms else parse_shacl_results(results_graph)
    payload = {
        "conforms": bool(conforms),
        "failure_count": len(failures),
        "failures": failures,
        "results_text": results_text,
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "data_triples": len(data_graph),
        "shapes_file": str(SHACL_FILE),
    }
    LAST_VALIDATION_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def read_last_validation() -> dict[str, Any] | None:
    """Load the last SHACL validation summary if present."""
    if not LAST_VALIDATION_FILE.exists():
        return None
    try:
        return json.loads(LAST_VALIDATION_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def list_shapes_summary() -> list[dict[str, str]]:
    """Human-readable summary of NodeShapes and required properties."""
    shapes = load_shapes()
    rows: list[dict[str, str]] = []
    for shape in shapes.subjects(RDF.type, SH.NodeShape):
        target = shapes.value(shape, SH.targetClass)
        for prop_bn in shapes.objects(shape, SH.property):
            path = shapes.value(prop_bn, SH.path)
            message = shapes.value(prop_bn, SH.message)
            min_count = shapes.value(prop_bn, SH.minCount)
            rows.append(
                {
                    "shape": _local_name(shape),
                    "applies_to": _local_name(target) if target else "",
                    "required_property": _local_name(path) if path else "",
                    "min_count": str(min_count) if min_count is not None else "",
                    "business_rule": str(message) if message else "",
                }
            )
    return sorted(rows, key=lambda r: (r["applies_to"], r["required_property"]))


def list_provenance(limit: int = 200) -> list[dict[str, str]]:
    """Return provenance facts attached to instance entities."""
    query = (
        gb.SPARQL_PREFIXES
        + f"""
SELECT ?entity ?type ?source ?created ?activity WHERE {{
  ?entity rdf:type ?type .
  FILTER(STRSTARTS(STR(?type), STR(oo:)))
  FILTER(STRSTARTS(STR(?entity), STR(res:)))
  OPTIONAL {{ ?entity dcterms:source ?source . }}
  OPTIONAL {{ ?entity dcterms:created ?created . }}
  OPTIONAL {{ ?entity <http://www.w3.org/ns/prov#wasGeneratedBy> ?activity . }}
}}
ORDER BY ?type ?entity
LIMIT {int(limit)}
"""
    )
    rows: list[dict[str, str]] = []
    try:
        if gb.ensure_store_has_data():
            rows = gb.run_sparql(query)
    except OSError:
        rows = []

    # Fallback: read provenance from the Turtle file (no Oxigraph lock needed)
    if not rows:
        g = load_instance_graph()
        PROV = Namespace("http://www.w3.org/ns/prov#")
        count = 0
        for entity, _, typ in g.triples((None, RDF.type, None)):
            if not str(typ).startswith(ONTOLOGY_NS):
                continue
            if not str(entity).startswith(RESOURCE_NS):
                continue
            rows.append(
                {
                    "entity": str(entity),
                    "type": str(typ),
                    "source": str(g.value(entity, DCTERMS.source) or ""),
                    "created": str(g.value(entity, DCTERMS.created) or ""),
                    "activity": str(g.value(entity, PROV.wasGeneratedBy) or ""),
                }
            )
            count += 1
            if count >= limit:
                break

    out = []
    for row in rows:
        out.append(
            {
                "entity": _local_name(row.get("entity") or ""),
                "entity_uri": row.get("entity") or "",
                "type": _local_name(row.get("type") or ""),
                "source_system": row.get("source") or row.get("source_system") or "",
                "created_at": row.get("created") or row.get("created_at") or "",
                "generated_by": _local_name(
                    row.get("activity") or row.get("generated_by") or ""
                ),
            }
        )
    return out


def build_missing_battery_id_demo_graph() -> Graph:
    """
    Copy the current instance graph and add a Battery without batteryId.
    Used to demonstrate a clear SHACL failure for learning.
    """
    g = load_instance_graph()
    bad = RES["Battery/DEMO-MISSING-ID"]
    g.add((bad, RDF.type, OO.Battery))
    g.add((bad, DCTERMS.source, Literal("governance-demo")))
    # Intentionally no oo:batteryId triple
    g.add((bad, OO.batteryStatus, Literal("EOL")))
    return g


def run_missing_battery_id_demo() -> dict[str, Any]:
    """Validate the demo graph that is missing a battery ID."""
    demo = build_missing_battery_id_demo_graph()
    result = validate_data_graph(data_graph=demo)
    result["demo"] = True
    result["demo_entity"] = str(RES["Battery/DEMO-MISSING-ID"])
    result["demo_note"] = (
        "A temporary Battery entity without batteryId was added to a copy of the graph. "
        "The live Oxigraph store was not changed."
    )
    return result


def ontology_mandatory_properties() -> list[dict[str, str]]:
    """List datatype properties marked mandatory in the ontology (oo:mandatory)."""
    graph = ge.load_ontology()
    rows = []
    for prop in ge.list_datatype_properties(graph):
        if prop.get("mandatory"):
            rows.append(
                {
                    "class": prop["domain"],
                    "property": prop["name"],
                    "datatype": prop["datatype"],
                    "description": prop.get("description") or "",
                }
            )
    return rows
