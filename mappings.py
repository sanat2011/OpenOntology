"""
Semantic Mapping helpers — Milestone 3.

A mapping links source fields (CSV/JSON columns) to ontology classes/properties.
Mappings are stored as reusable JSON files. Source field names are never
hardcoded in Python — they always come from the selected data file.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rdflib import Graph

import graph_engine as ge
from config import MAPPINGS_DIR


def ensure_mappings_dir() -> None:
    """Create the mappings folder if missing."""
    MAPPINGS_DIR.mkdir(parents=True, exist_ok=True)


def _safe_id(name: str) -> str:
    """Build a filesystem-safe mapping id from a display name."""
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", name.strip()).strip("._")
    return (clean or "mapping")[:80]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def empty_mapping(
    name: str,
    source_name: str,
    source_path: str = "",
) -> dict[str, Any]:
    """Create a blank mapping document structure."""
    return {
        "id": _safe_id(name),
        "name": name.strip() or "Untitled mapping",
        "source_name": source_name,
        "source_path": source_path,
        "created_at": _now(),
        "updated_at": _now(),
        "field_mappings": [],
        "relationship_mappings": [],
    }


def list_mappings() -> list[dict[str, Any]]:
    """List saved mapping files (summary only)."""
    ensure_mappings_dir()
    rows: list[dict[str, Any]] = []
    for path in sorted(MAPPINGS_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        rows.append(
            {
                "id": data.get("id") or path.stem,
                "name": data.get("name") or path.stem,
                "source_name": data.get("source_name") or "",
                "path": str(path),
                "field_count": len(data.get("field_mappings") or []),
                "relationship_count": len(data.get("relationship_mappings") or []),
                "updated_at": data.get("updated_at") or "",
            }
        )
    return rows


def mapping_path(mapping_id: str) -> Path:
    """Return the JSON path for a mapping id."""
    return MAPPINGS_DIR / f"{_safe_id(mapping_id)}.json"


def load_mapping(mapping_id: str | Path) -> dict[str, Any]:
    """Load a mapping JSON document by id or path."""
    path = Path(mapping_id)
    if not path.suffix:
        path = mapping_path(str(mapping_id))
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("field_mappings", [])
    data.setdefault("relationship_mappings", [])
    return data


def save_mapping(mapping: dict[str, Any]) -> Path:
    """Validate lightly and write a mapping JSON file."""
    ensure_mappings_dir()
    name = str(mapping.get("name") or "").strip()
    if not name:
        raise ValueError("Mapping name is required.")
    source_name = str(mapping.get("source_name") or "").strip()
    if not source_name:
        raise ValueError("Mapping must reference a source file name.")

    mapping["id"] = _safe_id(str(mapping.get("id") or name))
    mapping["name"] = name
    mapping["source_name"] = source_name
    mapping["updated_at"] = _now()
    mapping.setdefault("created_at", mapping["updated_at"])
    mapping.setdefault("field_mappings", [])
    mapping.setdefault("relationship_mappings", [])

    path = mapping_path(mapping["id"])
    path.write_text(json.dumps(mapping, indent=2), encoding="utf-8")
    return path


def delete_mapping(mapping_id: str) -> None:
    """Delete a saved mapping file."""
    path = mapping_path(mapping_id)
    if not path.exists():
        raise ValueError(f"Mapping '{mapping_id}' not found.")
    path.unlink()


def properties_for_class(graph: Graph, class_name: str) -> list[dict[str, str]]:
    """
    Return datatype + object properties whose domain is the given class.
    Used to populate the Ontology Property dropdown.
    """
    rows: list[dict[str, str]] = []
    for prop in ge.list_datatype_properties(graph):
        if prop["domain"] == class_name:
            rows.append(
                {
                    "name": prop["name"],
                    "kind": "datatype",
                    "label": f"{prop['name']} (datatype · {prop['datatype']})",
                }
            )
    for prop in ge.list_object_properties(graph):
        if prop["domain"] == class_name:
            rows.append(
                {
                    "name": prop["name"],
                    "kind": "object",
                    "label": f"{prop['name']} (object → {prop['range']})",
                }
            )
    return rows


def infer_property_kind(graph: Graph, property_name: str) -> str:
    """Return 'datatype' or 'object' for an ontology property name."""
    for prop in ge.list_datatype_properties(graph):
        if prop["name"] == property_name:
            return "datatype"
    for prop in ge.list_object_properties(graph):
        if prop["name"] == property_name:
            return "object"
    raise ValueError(f"Unknown ontology property '{property_name}'.")


def upsert_field_mapping(
    mapping: dict[str, Any],
    source_field: str,
    ontology_class: str,
    ontology_property: str,
    property_kind: str,
    is_identifier: bool = False,
) -> dict[str, Any]:
    """Add or replace a field mapping for one source column."""
    source_field = source_field.strip()
    if not source_field:
        raise ValueError("Source field is required.")
    if not ontology_class:
        raise ValueError("Ontology class is required.")
    if not ontology_property:
        raise ValueError("Ontology property is required.")

    rows = [
        row
        for row in mapping.get("field_mappings", [])
        if row.get("source_field") != source_field
    ]
    # Only one identifier per class
    if is_identifier:
        for row in rows:
            if row.get("ontology_class") == ontology_class:
                row["is_identifier"] = False

    rows.append(
        {
            "source_field": source_field,
            "ontology_class": ontology_class,
            "ontology_property": ontology_property,
            "property_kind": property_kind,
            "is_identifier": bool(is_identifier),
        }
    )
    mapping["field_mappings"] = sorted(rows, key=lambda r: r["source_field"].lower())
    return mapping


def remove_field_mapping(mapping: dict[str, Any], source_field: str) -> dict[str, Any]:
    """Remove the mapping for one source field."""
    mapping["field_mappings"] = [
        row
        for row in mapping.get("field_mappings", [])
        if row.get("source_field") != source_field
    ]
    return mapping


def upsert_relationship_mapping(
    mapping: dict[str, Any],
    object_property: str,
    subject_class: str,
    object_class: str,
) -> dict[str, Any]:
    """
    Declare that when both classes appear in the same source row,
    create this object-property link (used later by Graph Builder).
    """
    rows = [
        row
        for row in mapping.get("relationship_mappings", [])
        if not (
            row.get("object_property") == object_property
            and row.get("subject_class") == subject_class
            and row.get("object_class") == object_class
        )
    ]
    rows.append(
        {
            "object_property": object_property,
            "subject_class": subject_class,
            "object_class": object_class,
        }
    )
    mapping["relationship_mappings"] = rows
    return mapping


def remove_relationship_mapping(
    mapping: dict[str, Any],
    object_property: str,
    subject_class: str,
    object_class: str,
) -> dict[str, Any]:
    """Remove one relationship mapping rule."""
    mapping["relationship_mappings"] = [
        row
        for row in mapping.get("relationship_mappings", [])
        if not (
            row.get("object_property") == object_property
            and row.get("subject_class") == subject_class
            and row.get("object_class") == object_class
        )
    ]
    return mapping


def validate_mapping_against_source(
    mapping: dict[str, Any],
    source_fields: list[str],
) -> list[str]:
    """Return warnings when mapped fields are missing from the selected source."""
    warnings: list[str] = []
    available = set(source_fields)
    for row in mapping.get("field_mappings", []):
        field = row.get("source_field")
        if field not in available:
            warnings.append(f"Source field '{field}' is not in the selected file.")
    return warnings


def _build_mapping(
    mapping_id: str,
    name: str,
    source_name: str,
    source_path: str,
    field_rows: list[tuple[str, str, str, str, bool]],
    relationships: list[tuple[str, str, str]],
) -> dict[str, Any]:
    """Internal helper to assemble an example mapping document."""
    doc = empty_mapping(name, source_name, source_path)
    doc["id"] = mapping_id
    for source_field, cls, prop, kind, ident in field_rows:
        upsert_field_mapping(doc, source_field, cls, prop, kind, ident)
    for prop, subject, obj in relationships:
        upsert_relationship_mapping(doc, prop, subject, obj)
    return doc


def seed_example_mappings(force: bool = False) -> list[Path]:
    """
    Write reusable example mappings for the sample Automotive EOL files.

    Important: concrete source field names live only in these JSON documents.
    Application code always reads field names from the chosen source file.
    """
    ensure_mappings_dir()
    examples = [
        _build_mapping(
            "vehicles_batteries_csv",
            "Vehicles Batteries CSV",
            "vehicles_batteries.csv",
            "data/samples/vehicles_batteries.csv",
            [
                ("VIN", "Vehicle", "vin", "datatype", True),
                ("Vehicle_Model", "Vehicle", "vehicleModel", "datatype", False),
                ("Retailer_Name", "Retailer", "retailerName", "datatype", True),
                ("Battery_Number", "Battery", "batteryId", "datatype", True),
                ("Battery_Status", "Battery", "batteryStatus", "datatype", False),
                ("Case_ID", "EOLCase", "caseId", "datatype", True),
                ("Case_Status", "EOLCase", "caseStatus", "datatype", False),
                ("Recycler_Name", "Recycler", "recyclerName", "datatype", True),
                ("Collection_Date", "Collection", "collectionDate", "datatype", True),
                ("Certificate_Number", "Certificate", "certificateNumber", "datatype", True),
            ],
            [
                ("hasBattery", "Vehicle", "Battery"),
                ("registeredWith", "Vehicle", "Retailer"),
                ("hasEOLCase", "Battery", "EOLCase"),
                ("assignedTo", "EOLCase", "Recycler"),
                ("generatesCertificate", "EOLCase", "Certificate"),
            ],
        ),
        _build_mapping(
            "eol_cases_json",
            "EOL Cases JSON",
            "eol_cases.json",
            "data/samples/eol_cases.json",
            [
                ("case_id", "EOLCase", "caseId", "datatype", True),
                ("vin", "Vehicle", "vin", "datatype", True),
                ("battery_number", "Battery", "batteryId", "datatype", True),
                ("case_status", "EOLCase", "caseStatus", "datatype", False),
                ("recycler_name", "Recycler", "recyclerName", "datatype", True),
                ("collection_date", "Collection", "collectionDate", "datatype", True),
                ("certificate_number", "Certificate", "certificateNumber", "datatype", True),
                ("retailer_name", "Retailer", "retailerName", "datatype", True),
                ("vehicle_model", "Vehicle", "vehicleModel", "datatype", False),
            ],
            [
                ("hasBattery", "Vehicle", "Battery"),
                ("registeredWith", "Vehicle", "Retailer"),
                ("hasEOLCase", "Battery", "EOLCase"),
                ("assignedTo", "EOLCase", "Recycler"),
                ("generatesCertificate", "EOLCase", "Certificate"),
            ],
        ),
        _build_mapping(
            "recyclers_csv",
            "Recyclers CSV",
            "recyclers.csv",
            "data/samples/recyclers.csv",
            [
                ("Recycler_Name", "Recycler", "recyclerName", "datatype", True),
            ],
            [],
        ),
    ]

    written: list[Path] = []
    for doc in examples:
        path = mapping_path(doc["id"])
        if path.exists() and not force:
            written.append(path)
            continue
        written.append(save_mapping(doc))
    return written
