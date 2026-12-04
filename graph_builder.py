"""
Graph Builder — Milestone 4.

Reads source data + ontology + semantic mappings, generates RDF instance triples,
adds provenance, writes Turtle, and persists into Oxigraph.

Transformation rules come from mapping JSON — no domain field names are hardcoded.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import pyoxigraph as ox
import requests
from rdflib import DCTERMS, RDF, XSD, Graph, Literal, Namespace, URIRef

import data_sources as ds
import graph_engine as ge
import mappings as mp
from config import (
    GRAPHS_DIR,
    LAST_RUN_FILE,
    ONTOLOGY_NS,
    OXIGRAPH_DIR,
    OXIGRAPH_URL,
    RESOURCE_NS,
)

OO = Namespace(ONTOLOGY_NS)
RES = Namespace(RESOURCE_NS)
PROV = Namespace("http://www.w3.org/ns/prov#")

# One Oxigraph Store per process — opening the same on-disk store twice corrupts/locks.
_STORE: ox.Store | None = None
_STORE_LOCK = threading.Lock()


def ensure_graph_dirs() -> None:
    """Create folders used for generated graphs and the local Oxigraph store."""
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    OXIGRAPH_DIR.mkdir(parents=True, exist_ok=True)


def get_store() -> ox.Store:
    """Return the shared local Oxigraph store (created once per process)."""
    global _STORE
    ensure_graph_dirs()
    with _STORE_LOCK:
        if _STORE is None:
            try:
                _STORE = ox.Store(str(OXIGRAPH_DIR))
            except OSError as err:
                raise RuntimeError(
                    "Oxigraph store is locked by another process "
                    f"({OXIGRAPH_DIR}). Only one OpenOntology / Streamlit "
                    "instance can use the local graph store at a time. "
                    "Stop the other `streamlit run app.py` (often an older "
                    "window on port 8501/8502) and refresh this page."
                ) from err
        return _STORE


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _slug(value: Any) -> str:
    """Make a stable URI-safe local name from an identifier value."""
    text = str(value).strip()
    text = re.sub(r"\s+", "_", text)
    text = re.sub(r"[^A-Za-z0-9._\-]+", "_", text)
    return text[:120] or "unknown"


def _cell(row: pd.Series, field: str) -> Any:
    """Read one cell; treat NaN / blank as missing."""
    if field not in row.index:
        return None
    value = row[field]
    if pd.isna(value):
        return None
    text = str(value).strip()
    return text if text else None


def _literal_for_property(ontology: Graph, property_name: str, value: Any) -> Literal:
    """Create an RDF literal using the datatype declared on the ontology property."""
    props = {p["name"]: p for p in ge.list_datatype_properties(ontology)}
    dtype = props.get(property_name, {}).get("datatype", "string")
    xsd = ge.XSD_TYPES.get(dtype, XSD.string)
    if dtype == "integer":
        return Literal(int(float(str(value))), datatype=XSD.integer)
    if dtype == "decimal":
        return Literal(float(str(value)), datatype=XSD.decimal)
    if dtype == "boolean":
        return Literal(str(value).lower() in {"1", "true", "yes"}, datatype=XSD.boolean)
    if dtype == "date":
        return Literal(str(value)[:10], datatype=XSD.date)
    if dtype == "dateTime":
        return Literal(str(value), datatype=XSD.dateTime)
    return Literal(str(value), datatype=xsd)


def resource_uri(class_name: str, identifier: Any) -> URIRef:
    """Build a stable instance URI: resource/{Class}/{id}."""
    return RES[f"{class_name}/{_slug(identifier)}"]


def resolve_source_path(mapping: dict[str, Any]) -> Path:
    """Find the source file for a mapping (path field, then samples/uploads by name)."""
    raw = mapping.get("source_path") or ""
    if raw:
        path = Path(raw)
        if not path.is_absolute():
            path = Path(__file__).resolve().parent / path
        if path.exists():
            return path
    name = mapping.get("source_name") or ""
    for item in ds.list_source_files():
        if item["name"] == name:
            return Path(item["path"])
    raise FileNotFoundError(f"Source file for mapping not found: {name or raw}")


def build_instance_graph(
    ontology: Graph,
    mapping: dict[str, Any],
    df: pd.DataFrame,
) -> tuple[Graph, dict[str, Any]]:
    """
    Generate RDF instance triples from one dataframe using mapping rules.

    Returns (graph, stats).
    """
    g = Graph()
    g.bind("oo", OO)
    g.bind("res", RES)
    g.bind("rdf", RDF)
    g.bind("xsd", XSD)
    g.bind("dcterms", DCTERMS)
    g.bind("prov", PROV)

    generated_at = _now()
    source_name = mapping.get("source_name") or "unknown-source"
    run_uri = RES[f"GraphRun/{generated_at.strftime('%Y%m%dT%H%M%SZ')}"]
    g.add((run_uri, RDF.type, PROV.Activity))
    g.add((run_uri, DCTERMS.created, Literal(generated_at.isoformat(), datatype=XSD.dateTime)))
    g.add((run_uri, DCTERMS.source, Literal(source_name)))
    g.add((run_uri, DCTERMS.identifier, Literal(mapping.get("id") or mapping.get("name") or "")))

    field_maps = mapping.get("field_mappings") or []
    rel_maps = mapping.get("relationship_mappings") or []
    id_maps = [m for m in field_maps if m.get("is_identifier")]
    value_maps = [m for m in field_maps if m.get("property_kind") == "datatype"]

    stats: dict[str, Any] = {
        "records_processed": 0,
        "successful_records": 0,
        "failed_records": 0,
        "triples_generated": 0,
        "entities_created": 0,
        "relationships_created": 0,
        "validation_failures": 0,
        "errors": [],
        "validation_messages": [],
    }
    seen_entities: set[str] = set()

    for idx, row in df.iterrows():
        stats["records_processed"] += 1
        row_errors: list[str] = []
        entities: dict[str, URIRef] = {}

        # 1) Mint resource URIs from identifier mappings
        for rule in id_maps:
            cls = rule["ontology_class"]
            field = rule["source_field"]
            value = _cell(row, field)
            if value is None:
                # Fail only when other mapped values for this class exist in the row
                has_other = False
                for other in value_maps:
                    if other["ontology_class"] != cls:
                        continue
                    if _cell(row, other["source_field"]) is not None:
                        has_other = True
                        break
                if has_other:
                    msg = (
                        f"Row {idx}: missing identifier '{field}' "
                        f"for class {cls}"
                    )
                    row_errors.append(msg)
                    stats["validation_messages"].append(msg)
                    stats["validation_failures"] += 1
                continue
            uri = resource_uri(cls, value)
            entities[cls] = uri
            if str(uri) not in seen_entities:
                seen_entities.add(str(uri))
                stats["entities_created"] += 1
            g.add((uri, RDF.type, OO[cls]))
            g.add((uri, DCTERMS.source, Literal(source_name)))
            g.add(
                (
                    uri,
                    DCTERMS.created,
                    Literal(generated_at.isoformat(), datatype=XSD.dateTime),
                )
            )
            g.add((uri, PROV.wasGeneratedBy, run_uri))

        if row_errors:
            stats["failed_records"] += 1
            stats["errors"].extend(row_errors)
            # Still try to assert what we can for partial rows
        else:
            stats["successful_records"] += 1

        # 2) Datatype property triples
        for rule in value_maps:
            cls = rule["ontology_class"]
            uri = entities.get(cls)
            if uri is None:
                continue
            value = _cell(row, rule["source_field"])
            if value is None:
                continue
            prop = rule["ontology_property"]
            try:
                literal = _literal_for_property(ontology, prop, value)
                g.add((uri, OO[prop], literal))
            except Exception as err:  # noqa: BLE001
                msg = f"Row {idx}: could not convert {rule['source_field']} ({err})"
                stats["errors"].append(msg)
                stats["validation_failures"] += 1
                stats["validation_messages"].append(msg)

        # 3) Object property links when both ends exist in this row
        for rel in rel_maps:
            subj = entities.get(rel["subject_class"])
            obj = entities.get(rel["object_class"])
            if subj is None or obj is None:
                continue
            g.add((subj, OO[rel["object_property"]], obj))
            stats["relationships_created"] += 1

    stats["triples_generated"] = len(g)
    return g, stats


def save_turtle(graph: Graph, mapping_id: str, stamp: datetime | None = None) -> Path:
    """Write generated instance graph to data/graphs/*.ttl."""
    ensure_graph_dirs()
    stamp = stamp or _now()
    path = GRAPHS_DIR / f"{mapping_id}_{stamp.strftime('%Y%m%dT%H%M%SZ')}.ttl"
    graph.serialize(destination=path, format="turtle")
    latest = GRAPHS_DIR / "latest_instances.ttl"
    graph.serialize(destination=latest, format="turtle")
    return path


def persist_to_oxigraph(turtle_path: Path, clear_first: bool = True) -> dict[str, Any]:
    """
    Load Turtle into a local pyoxigraph Store.
    Also try the Docker Oxigraph HTTP endpoint when available.
    """
    ensure_graph_dirs()
    result = {
        "local_store": str(OXIGRAPH_DIR),
        "local_ok": False,
        "triple_count": 0,
        "remote_url": OXIGRAPH_URL,
        "remote_ok": False,
        "remote_error": "",
    }

    store = get_store()
    with _STORE_LOCK:
        if clear_first:
            store.clear()
        store.load(path=str(turtle_path), format=ox.RdfFormat.TURTLE)
        store.flush()
        result["triple_count"] = sum(
            1 for _ in store.quads_for_pattern(None, None, None, None)
        )
        result["local_ok"] = True

    try:
        with turtle_path.open("rb") as handle:
            response = requests.post(
                f"{OXIGRAPH_URL.rstrip('/')}/store",
                params={"default": ""},
                data=handle.read(),
                headers={"Content-Type": "text/turtle"},
                timeout=3,
            )
        if response.status_code < 300:
            result["remote_ok"] = True
        else:
            result["remote_error"] = f"HTTP {response.status_code}: {response.text[:200]}"
    except requests.RequestException as err:
        result["remote_error"] = str(err)

    return result


def count_store_triples() -> int:
    """Count quads currently in the local Oxigraph store."""
    store = get_store()
    with _STORE_LOCK:
        return sum(1 for _ in store.quads_for_pattern(None, None, None, None))


def run_sparql(query: str) -> list[dict[str, str]]:
    """Run a SPARQL SELECT against the local Oxigraph store (used later by UI)."""
    store = get_store()
    with _STORE_LOCK:
        result = store.query(query)
        rows: list[dict[str, str]] = []
        variables = list(getattr(result, "variables", []))
        for solution in result:
            row: dict[str, str] = {}
            for var in variables:
                name = getattr(var, "value", str(var).lstrip("?"))
                term = solution[var]
                if term is None:
                    row[name] = ""
                elif hasattr(term, "value"):
                    row[name] = str(term.value)
                else:
                    row[name] = str(term)
            rows.append(row)
        return rows


def write_run_status(payload: dict[str, Any]) -> Path:
    """Persist latest generation status for the Dashboard."""
    ensure_graph_dirs()
    LAST_RUN_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return LAST_RUN_FILE


def read_run_status() -> dict[str, Any] | None:
    """Load latest generation status if present."""
    if not LAST_RUN_FILE.exists():
        return None
    try:
        return json.loads(LAST_RUN_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def generate_knowledge_graph(
    mapping_id: str,
    ontology: Graph | None = None,
    clear_store: bool = True,
) -> dict[str, Any]:
    """
    End-to-end Milestone 4 pipeline:
    mapping → source rows → RDF triples → Turtle file → Oxigraph.
    """
    ontology = ontology or ge.load_ontology()
    mapping = mp.load_mapping(mapping_id)
    source_path = resolve_source_path(mapping)
    df = ds.load_dataframe(source_path)

    graph, stats = build_instance_graph(ontology, mapping, df)
    stamp = _now()
    turtle_path = save_turtle(graph, mapping.get("id") or mapping_id, stamp)
    store_info = persist_to_oxigraph(turtle_path, clear_first=clear_store)

    payload = {
        "status": "success" if stats["failed_records"] == 0 else "completed_with_errors",
        "mapping_id": mapping.get("id") or mapping_id,
        "mapping_name": mapping.get("name"),
        "source_name": mapping.get("source_name"),
        "source_path": str(source_path),
        "generated_at": stamp.isoformat(),
        "turtle_path": str(turtle_path),
        "oxigraph": store_info,
        "store_triples": store_info.get("triple_count", 0),
        **stats,
    }
    write_run_status(payload)
    return payload


# ---------------------------------------------------------------------------
# Milestone 5 — Explorer + SPARQL helpers
# ---------------------------------------------------------------------------

SPARQL_PREFIXES = f"""PREFIX oo: <{ONTOLOGY_NS}>
PREFIX res: <{RESOURCE_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX dcterms: <http://purl.org/dc/terms/>
"""

EXAMPLE_SPARQL_QUERIES: dict[str, str] = {
    "Find all vehicles": SPARQL_PREFIXES
    + """
SELECT ?vehicle ?vin ?model WHERE {
  ?vehicle rdf:type oo:Vehicle .
  OPTIONAL { ?vehicle oo:vin ?vin . }
  OPTIONAL { ?vehicle oo:vehicleModel ?model . }
}
ORDER BY ?vin
""",
    "Find batteries associated with a vehicle": SPARQL_PREFIXES
    + """
SELECT ?vehicle ?vin ?battery ?batteryId WHERE {
  ?vehicle rdf:type oo:Vehicle .
  ?vehicle oo:vin ?vin .
  ?vehicle oo:hasBattery ?battery .
  OPTIONAL { ?battery oo:batteryId ?batteryId . }
}
ORDER BY ?vin
""",
    "Find all EOL cases": SPARQL_PREFIXES
    + """
SELECT ?case ?caseId ?status WHERE {
  ?case rdf:type oo:EOLCase .
  OPTIONAL { ?case oo:caseId ?caseId . }
  OPTIONAL { ?case oo:caseStatus ?status . }
}
ORDER BY ?caseId
""",
    "Find recyclers assigned to EOL cases": SPARQL_PREFIXES
    + """
SELECT ?case ?caseId ?recycler ?recyclerName WHERE {
  ?case rdf:type oo:EOLCase .
  OPTIONAL { ?case oo:caseId ?caseId . }
  ?case oo:assignedTo ?recycler .
  OPTIONAL { ?recycler oo:recyclerName ?recyclerName . }
}
ORDER BY ?caseId
""",
    "Find certificates associated with EOL cases": SPARQL_PREFIXES
    + """
SELECT ?case ?caseId ?certificate ?certNo WHERE {
  ?case rdf:type oo:EOLCase .
  OPTIONAL { ?case oo:caseId ?caseId . }
  ?case oo:generatesCertificate ?certificate .
  OPTIONAL { ?certificate oo:certificateNumber ?certNo . }
}
ORDER BY ?caseId
""",
}


def ensure_store_has_data() -> bool:
    """
    If the Oxigraph store is empty but a latest Turtle exists, load it.
    Returns True when the store has at least one triple.
    """
    if count_store_triples() > 0:
        return True
    latest = GRAPHS_DIR / "latest_instances.ttl"
    if not latest.exists():
        return False
    persist_to_oxigraph(latest, clear_first=True)
    return count_store_triples() > 0


def _local_name(uri: str) -> str:
    text = str(uri)
    if "#" in text:
        return text.rsplit("#", 1)[-1]
    return text.rstrip("/").rsplit("/", 1)[-1]


def list_entity_types() -> list[dict[str, Any]]:
    """Return ontology classes that have at least one instance in the store."""
    rows = run_sparql(
        SPARQL_PREFIXES
        + """
SELECT ?type (COUNT(?entity) AS ?count) WHERE {
  ?entity rdf:type ?type .
  FILTER(STRSTARTS(STR(?type), STR(oo:)))
  FILTER(?type != oo:mandatory)
}
GROUP BY ?type
ORDER BY DESC(?count)
"""
    )
    out = []
    for row in rows:
        type_uri = row.get("type") or ""
        # Skip annotation / ontology resource noise
        name = _local_name(type_uri)
        if name in {"", "Ontology", "mandatory"}:
            continue
        try:
            count = int(float(row.get("count") or "0"))
        except ValueError:
            count = 0
        out.append({"type": name, "type_uri": type_uri, "count": count})
    return out


def list_entities(
    entity_type: str | None = None,
    search: str = "",
    limit: int = 200,
) -> list[dict[str, str]]:
    """
    List instance entities, optionally filtered by type and free-text search
    (matches URI local name or common id properties: vin, batteryId, caseId).
    """
    type_filter = ""
    if entity_type:
        safe = re.sub(r"[^A-Za-z0-9_]", "", entity_type)
        type_filter = f"?entity rdf:type oo:{safe} ."

    search = (search or "").strip()
    search_filter = ""
    if search:
        # Escape quotes for SPARQL string literal
        needle = search.replace("\\", "\\\\").replace('"', '\\"')
        search_filter = f"""
  OPTIONAL {{ ?entity oo:vin ?vin . }}
  OPTIONAL {{ ?entity oo:batteryId ?batteryId . }}
  OPTIONAL {{ ?entity oo:caseId ?caseId . }}
  OPTIONAL {{ ?entity oo:certificateNumber ?certificateNumber . }}
  OPTIONAL {{ ?entity oo:recyclerName ?recyclerName . }}
  FILTER(
    CONTAINS(LCASE(STR(?entity)), LCASE("{needle}")) ||
    CONTAINS(LCASE(STR(?vin)), LCASE("{needle}")) ||
    CONTAINS(LCASE(STR(?batteryId)), LCASE("{needle}")) ||
    CONTAINS(LCASE(STR(?caseId)), LCASE("{needle}")) ||
    CONTAINS(LCASE(STR(?certificateNumber)), LCASE("{needle}")) ||
    CONTAINS(LCASE(STR(?recyclerName)), LCASE("{needle}"))
  )
"""

    query = (
        SPARQL_PREFIXES
        + f"""
SELECT DISTINCT ?entity ?type WHERE {{
  ?entity rdf:type ?type .
  FILTER(STRSTARTS(STR(?type), STR(oo:)))
  FILTER(?type != oo:mandatory)
  {type_filter}
  {search_filter}
}}
ORDER BY ?type ?entity
LIMIT {int(limit)}
"""
    )
    rows = run_sparql(query)
    out = []
    for row in rows:
        entity = row.get("entity") or ""
        typ = _local_name(row.get("type") or "")
        if typ in {"Ontology", "mandatory"}:
            continue
        out.append(
            {
                "uri": entity,
                "label": _local_name(entity),
                "type": typ,
            }
        )
    return out


def get_entity_details(entity_uri: str) -> dict[str, Any]:
    """Return types, literal attributes and linked entities for one resource."""
    uri = entity_uri.strip()
    if not uri:
        raise ValueError("Entity URI is required.")
    safe_uri = uri.replace("\\", "\\\\").replace('"', '\\"')

    types = run_sparql(
        SPARQL_PREFIXES
        + f"""
SELECT ?type WHERE {{
  <{safe_uri}> rdf:type ?type .
  FILTER(STRSTARTS(STR(?type), STR(oo:)))
}}
"""
    )
    attrs = run_sparql(
        SPARQL_PREFIXES
        + f"""
SELECT ?property ?value WHERE {{
  <{safe_uri}> ?property ?value .
  FILTER(STRSTARTS(STR(?property), STR(oo:)))
  FILTER(isLiteral(?value))
}}
ORDER BY ?property
"""
    )
    outgoing = run_sparql(
        SPARQL_PREFIXES
        + f"""
SELECT ?property ?target ?targetType WHERE {{
  <{safe_uri}> ?property ?target .
  FILTER(STRSTARTS(STR(?property), STR(oo:)))
  FILTER(isIRI(?target))
  OPTIONAL {{ ?target rdf:type ?targetType .
    FILTER(STRSTARTS(STR(?targetType), STR(oo:))) }}
}}
ORDER BY ?property
"""
    )
    incoming = run_sparql(
        SPARQL_PREFIXES
        + f"""
SELECT ?property ?source ?sourceType WHERE {{
  ?source ?property <{safe_uri}> .
  FILTER(STRSTARTS(STR(?property), STR(oo:)))
  FILTER(isIRI(?source))
  OPTIONAL {{ ?source rdf:type ?sourceType .
    FILTER(STRSTARTS(STR(?sourceType), STR(oo:))) }}
}}
ORDER BY ?property
"""
    )

    return {
        "uri": uri,
        "label": _local_name(uri),
        "types": [_local_name(r["type"]) for r in types if r.get("type")],
        "attributes": [
            {
                "property": _local_name(r.get("property") or ""),
                "value": r.get("value") or "",
            }
            for r in attrs
        ],
        "outgoing": [
            {
                "property": _local_name(r.get("property") or ""),
                "uri": r.get("target") or "",
                "label": _local_name(r.get("target") or ""),
                "type": _local_name(r.get("targetType") or ""),
            }
            for r in outgoing
        ],
        "incoming": [
            {
                "property": _local_name(r.get("property") or ""),
                "uri": r.get("source") or "",
                "label": _local_name(r.get("source") or ""),
                "type": _local_name(r.get("sourceType") or ""),
            }
            for r in incoming
        ],
    }


def explorer_edges(limit: int = 150) -> list[dict[str, str]]:
    """Return object-property edges between instance resources for visualisation."""
    rows = run_sparql(
        SPARQL_PREFIXES
        + f"""
SELECT ?source ?property ?target ?sourceType ?targetType WHERE {{
  ?source ?property ?target .
  FILTER(STRSTARTS(STR(?property), STR(oo:)))
  FILTER(isIRI(?source) && isIRI(?target))
  FILTER(STRSTARTS(STR(?source), STR(res:)))
  FILTER(STRSTARTS(STR(?target), STR(res:)))
  OPTIONAL {{ ?source rdf:type ?sourceType .
    FILTER(STRSTARTS(STR(?sourceType), STR(oo:))) }}
  OPTIONAL {{ ?target rdf:type ?targetType .
    FILTER(STRSTARTS(STR(?targetType), STR(oo:))) }}
}}
LIMIT {int(limit)}
"""
    )
    edges = []
    for row in rows:
        edges.append(
            {
                "source": row.get("source") or "",
                "source_label": _local_name(row.get("source") or ""),
                "source_type": _local_name(row.get("sourceType") or ""),
                "target": row.get("target") or "",
                "target_label": _local_name(row.get("target") or ""),
                "target_type": _local_name(row.get("targetType") or ""),
                "property": _local_name(row.get("property") or ""),
            }
        )
    return edges


def neighborhood_edges(entity_uri: str, limit: int = 50) -> list[dict[str, str]]:
    """Return edges connected to one entity (incoming + outgoing)."""
    uri = entity_uri.replace("\\", "\\\\").replace('"', '\\"')
    rows = run_sparql(
        SPARQL_PREFIXES
        + f"""
SELECT ?source ?property ?target ?sourceType ?targetType WHERE {{
  {{
    <{uri}> ?property ?target .
    BIND(<{uri}> AS ?source)
    FILTER(isIRI(?target))
  }} UNION {{
    ?source ?property <{uri}> .
    BIND(<{uri}> AS ?target)
    FILTER(isIRI(?source))
  }}
  FILTER(STRSTARTS(STR(?property), STR(oo:)))
  OPTIONAL {{ ?source rdf:type ?sourceType .
    FILTER(STRSTARTS(STR(?sourceType), STR(oo:))) }}
  OPTIONAL {{ ?target rdf:type ?targetType .
    FILTER(STRSTARTS(STR(?targetType), STR(oo:))) }}
}}
LIMIT {int(limit)}
"""
    )
    return [
        {
            "source": r.get("source") or "",
            "source_label": _local_name(r.get("source") or ""),
            "source_type": _local_name(r.get("sourceType") or ""),
            "target": r.get("target") or "",
            "target_label": _local_name(r.get("target") or ""),
            "target_type": _local_name(r.get("targetType") or ""),
            "property": _local_name(r.get("property") or ""),
        }
        for r in rows
    ]
