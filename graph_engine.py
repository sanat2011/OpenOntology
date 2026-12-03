"""
Graph engine — Milestone 1: Ontology definitions with RDFLib.

This file talks only about the *schema* (classes and properties).
Instance data and Oxigraph storage come in later milestones.

Simple mental model:
  Class           = a type of thing (Vehicle, Battery)
  Object Property = a link between two things (Vehicle hasBattery Battery)
  Datatype Property = a simple attribute (vin is a string)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rdflib import OWL, RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS

from config import ONTOLOGY_FILE, ONTOLOGY_NS, RESOURCE_NS

# Short prefixes used in Turtle and SPARQL
OO = Namespace(ONTOLOGY_NS)
RES = Namespace(RESOURCE_NS)

# Built-in XSD types users can pick for datatype properties
XSD_TYPES = {
    "string": XSD.string,
    "integer": XSD.integer,
    "decimal": XSD.decimal,
    "boolean": XSD.boolean,
    "date": XSD.date,
    "dateTime": XSD.dateTime,
}


def _local_name(uri: URIRef | str) -> str:
    """Return the short name after # or / (e.g. Vehicle from .../Vehicle)."""
    text = str(uri)
    if "#" in text:
        return text.rsplit("#", 1)[-1]
    return text.rstrip("/").rsplit("/", 1)[-1]


def _class_uri(name: str) -> URIRef:
    """Build a stable class URI from a short name."""
    return OO[name.strip()]


def _prop_uri(name: str) -> URIRef:
    """Build a stable property URI from a short name."""
    return OO[name.strip()]


def create_empty_ontology() -> Graph:
    """Create a new RDF graph with standard prefixes (no triples yet)."""
    g = Graph()
    g.bind("oo", OO)
    g.bind("res", RES)
    g.bind("owl", OWL)
    g.bind("rdfs", RDFS)
    g.bind("rdf", RDF)
    g.bind("xsd", XSD)
    g.bind("dcterms", DCTERMS)
    # Declare this document as an OWL Ontology
    g.add((OO[""], RDF.type, OWL.Ontology))
    g.add((OO[""], RDFS.label, Literal("OpenOntology Automotive Battery EOL")))
    g.add(
        (
            OO[""],
            RDFS.comment,
            Literal(
                "Learning ontology for Automotive Battery End-of-Life workflows."
            ),
        )
    )
    # Annotation used to mark mandatory datatype properties (SHACL comes later)
    g.add((OO.mandatory, RDF.type, OWL.AnnotationProperty))
    g.add((OO.mandatory, RDFS.label, Literal("mandatory")))
    return g


def load_ontology(path: Path | None = None) -> Graph:
    """Load ontology Turtle from disk, or create an empty one if missing."""
    path = path or ONTOLOGY_FILE
    if path.exists():
        g = Graph()
        g.parse(path, format="turtle")
        # Ensure prefixes are always bound for clean exports
        g.bind("oo", OO)
        g.bind("res", RES)
        g.bind("owl", OWL)
        g.bind("rdfs", RDFS)
        g.bind("rdf", RDF)
        g.bind("xsd", XSD)
        g.bind("dcterms", DCTERMS)
        return g
    g = create_empty_ontology()
    save_ontology(g, path)
    return g


def save_ontology(graph: Graph, path: Path | None = None) -> Path:
    """Write the ontology graph to a Turtle (.ttl) file."""
    path = path or ONTOLOGY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    graph.serialize(destination=path, format="turtle")
    return path


def export_ontology_turtle(graph: Graph) -> str:
    """Return the ontology as a Turtle string (for download in the UI)."""
    return graph.serialize(format="turtle")


# ---------------------------------------------------------------------------
# Classes (OWL Classes)
# ---------------------------------------------------------------------------


def list_classes(graph: Graph) -> list[dict[str, Any]]:
    """Return all OWL classes defined in our ontology namespace."""
    rows: list[dict[str, Any]] = []
    for cls in graph.subjects(RDF.type, OWL.Class):
        if not str(cls).startswith(ONTOLOGY_NS):
            continue
        rows.append(
            {
                "name": _local_name(cls),
                "uri": str(cls),
                "label": str(graph.value(cls, RDFS.label) or _local_name(cls)),
                "description": str(graph.value(cls, RDFS.comment) or ""),
            }
        )
    return sorted(rows, key=lambda r: r["name"].lower())


def add_class(graph: Graph, name: str, description: str = "") -> URIRef:
    """Create a new OWL Class. Raises ValueError if the name already exists."""
    name = name.strip()
    if not name:
        raise ValueError("Class name cannot be empty.")
    uri = _class_uri(name)
    if (uri, RDF.type, OWL.Class) in graph:
        raise ValueError(f"Class '{name}' already exists.")
    graph.add((uri, RDF.type, OWL.Class))
    graph.add((uri, RDFS.label, Literal(name)))
    if description.strip():
        graph.add((uri, RDFS.comment, Literal(description.strip())))
    return uri


def update_class(graph: Graph, name: str, description: str) -> None:
    """Update the description (rdfs:comment) of an existing class."""
    uri = _class_uri(name)
    if (uri, RDF.type, OWL.Class) not in graph:
        raise ValueError(f"Class '{name}' does not exist.")
    graph.remove((uri, RDFS.comment, None))
    if description.strip():
        graph.add((uri, RDFS.comment, Literal(description.strip())))


def delete_class(graph: Graph, name: str) -> None:
    """Delete a class and clear domain/range references that pointed to it."""
    uri = _class_uri(name)
    if (uri, RDF.type, OWL.Class) not in graph:
        raise ValueError(f"Class '{name}' does not exist.")
    # Remove domain/range links that used this class
    for prop in list(graph.subjects(RDFS.domain, uri)):
        graph.remove((prop, RDFS.domain, uri))
    for prop in list(graph.subjects(RDFS.range, uri)):
        graph.remove((prop, RDFS.range, uri))
    # Remove all triples where this class is the subject
    graph.remove((uri, None, None))


# ---------------------------------------------------------------------------
# Object Properties (links between two entities)
# ---------------------------------------------------------------------------


def list_object_properties(graph: Graph) -> list[dict[str, Any]]:
    """Return all OWL Object Properties in our ontology namespace."""
    rows: list[dict[str, Any]] = []
    for prop in graph.subjects(RDF.type, OWL.ObjectProperty):
        if not str(prop).startswith(ONTOLOGY_NS):
            continue
        domain = graph.value(prop, RDFS.domain)
        range_ = graph.value(prop, RDFS.range)
        rows.append(
            {
                "name": _local_name(prop),
                "uri": str(prop),
                "label": str(graph.value(prop, RDFS.label) or _local_name(prop)),
                "description": str(graph.value(prop, RDFS.comment) or ""),
                "domain": _local_name(domain) if domain else "",
                "range": _local_name(range_) if range_ else "",
            }
        )
    return sorted(rows, key=lambda r: r["name"].lower())


def add_object_property(
    graph: Graph,
    name: str,
    domain: str,
    range_: str,
    description: str = "",
) -> URIRef:
    """Create an Object Property with domain and range classes."""
    name = name.strip()
    if not name:
        raise ValueError("Property name cannot be empty.")
    uri = _prop_uri(name)
    if (uri, RDF.type, OWL.ObjectProperty) in graph or (
        uri,
        RDF.type,
        OWL.DatatypeProperty,
    ) in graph:
        raise ValueError(f"Property '{name}' already exists.")

    domain_uri = _class_uri(domain)
    range_uri = _class_uri(range_)
    if (domain_uri, RDF.type, OWL.Class) not in graph:
        raise ValueError(f"Domain class '{domain}' does not exist.")
    if (range_uri, RDF.type, OWL.Class) not in graph:
        raise ValueError(f"Range class '{range_}' does not exist.")

    graph.add((uri, RDF.type, OWL.ObjectProperty))
    graph.add((uri, RDFS.label, Literal(name)))
    graph.add((uri, RDFS.domain, domain_uri))
    graph.add((uri, RDFS.range, range_uri))
    if description.strip():
        graph.add((uri, RDFS.comment, Literal(description.strip())))
    return uri


def update_object_property(
    graph: Graph,
    name: str,
    domain: str,
    range_: str,
    description: str = "",
) -> None:
    """Update domain, range and description of an Object Property."""
    uri = _prop_uri(name)
    if (uri, RDF.type, OWL.ObjectProperty) not in graph:
        raise ValueError(f"Object property '{name}' does not exist.")

    domain_uri = _class_uri(domain)
    range_uri = _class_uri(range_)
    if (domain_uri, RDF.type, OWL.Class) not in graph:
        raise ValueError(f"Domain class '{domain}' does not exist.")
    if (range_uri, RDF.type, OWL.Class) not in graph:
        raise ValueError(f"Range class '{range_}' does not exist.")

    graph.remove((uri, RDFS.domain, None))
    graph.remove((uri, RDFS.range, None))
    graph.remove((uri, RDFS.comment, None))
    graph.add((uri, RDFS.domain, domain_uri))
    graph.add((uri, RDFS.range, range_uri))
    if description.strip():
        graph.add((uri, RDFS.comment, Literal(description.strip())))


def delete_object_property(graph: Graph, name: str) -> None:
    """Delete an Object Property and all its triples."""
    uri = _prop_uri(name)
    if (uri, RDF.type, OWL.ObjectProperty) not in graph:
        raise ValueError(f"Object property '{name}' does not exist.")
    graph.remove((uri, None, None))


# ---------------------------------------------------------------------------
# Datatype Properties (simple attributes like VIN or batteryId)
# ---------------------------------------------------------------------------


def list_datatype_properties(graph: Graph) -> list[dict[str, Any]]:
    """Return all OWL Datatype Properties in our ontology namespace."""
    rows: list[dict[str, Any]] = []
    for prop in graph.subjects(RDF.type, OWL.DatatypeProperty):
        if not str(prop).startswith(ONTOLOGY_NS):
            continue
        domain = graph.value(prop, RDFS.domain)
        range_ = graph.value(prop, RDFS.range)
        mandatory = graph.value(prop, OO.mandatory)
        rows.append(
            {
                "name": _local_name(prop),
                "uri": str(prop),
                "label": str(graph.value(prop, RDFS.label) or _local_name(prop)),
                "description": str(graph.value(prop, RDFS.comment) or ""),
                "domain": _local_name(domain) if domain else "",
                "datatype": _local_name(range_) if range_ else "string",
                "mandatory": bool(mandatory) and str(mandatory).lower() in (
                    "true",
                    "1",
                ),
            }
        )
    return sorted(rows, key=lambda r: r["name"].lower())


def add_datatype_property(
    graph: Graph,
    name: str,
    domain: str,
    datatype: str = "string",
    mandatory: bool = False,
    description: str = "",
) -> URIRef:
    """Create a Datatype Property (attribute) on a class."""
    name = name.strip()
    if not name:
        raise ValueError("Property name cannot be empty.")
    uri = _prop_uri(name)
    if (uri, RDF.type, OWL.DatatypeProperty) in graph or (
        uri,
        RDF.type,
        OWL.ObjectProperty,
    ) in graph:
        raise ValueError(f"Property '{name}' already exists.")

    domain_uri = _class_uri(domain)
    if (domain_uri, RDF.type, OWL.Class) not in graph:
        raise ValueError(f"Domain class '{domain}' does not exist.")

    xsd_type = XSD_TYPES.get(datatype, XSD.string)
    graph.add((uri, RDF.type, OWL.DatatypeProperty))
    graph.add((uri, RDFS.label, Literal(name)))
    graph.add((uri, RDFS.domain, domain_uri))
    graph.add((uri, RDFS.range, xsd_type))
    graph.add((uri, OO.mandatory, Literal(mandatory)))
    if description.strip():
        graph.add((uri, RDFS.comment, Literal(description.strip())))
    return uri


def update_datatype_property(
    graph: Graph,
    name: str,
    domain: str,
    datatype: str = "string",
    mandatory: bool = False,
    description: str = "",
) -> None:
    """Update domain, datatype, mandatory flag and description."""
    uri = _prop_uri(name)
    if (uri, RDF.type, OWL.DatatypeProperty) not in graph:
        raise ValueError(f"Datatype property '{name}' does not exist.")

    domain_uri = _class_uri(domain)
    if (domain_uri, RDF.type, OWL.Class) not in graph:
        raise ValueError(f"Domain class '{domain}' does not exist.")

    xsd_type = XSD_TYPES.get(datatype, XSD.string)
    graph.remove((uri, RDFS.domain, None))
    graph.remove((uri, RDFS.range, None))
    graph.remove((uri, OO.mandatory, None))
    graph.remove((uri, RDFS.comment, None))
    graph.add((uri, RDFS.domain, domain_uri))
    graph.add((uri, RDFS.range, xsd_type))
    graph.add((uri, OO.mandatory, Literal(mandatory)))
    if description.strip():
        graph.add((uri, RDFS.comment, Literal(description.strip())))


def delete_datatype_property(graph: Graph, name: str) -> None:
    """Delete a Datatype Property and all its triples."""
    uri = _prop_uri(name)
    if (uri, RDF.type, OWL.DatatypeProperty) not in graph:
        raise ValueError(f"Datatype property '{name}' does not exist.")
    graph.remove((uri, None, None))


# ---------------------------------------------------------------------------
# Stats and visualisation helpers
# ---------------------------------------------------------------------------


def ontology_stats(graph: Graph) -> dict[str, int]:
    """Count classes and properties for the Dashboard."""
    return {
        "classes": len(list_classes(graph)),
        "object_properties": len(list_object_properties(graph)),
        "datatype_properties": len(list_datatype_properties(graph)),
        # Instance / validation stats arrive in later milestones
        "entities": 0,
        "relationships": 0,
        "validation_failures": 0,
    }


def class_relationship_edges(graph: Graph) -> list[dict[str, str]]:
    """
    Build simple edges for a class diagram:
    DomainClass --propertyName--> RangeClass
    """
    edges: list[dict[str, str]] = []
    for prop in list_object_properties(graph):
        if prop["domain"] and prop["range"]:
            edges.append(
                {
                    "source": prop["domain"],
                    "target": prop["range"],
                    "label": prop["name"],
                }
            )
    return edges


def ensure_case_id_property(graph: Graph) -> bool:
    """
    Older Milestone 1 files may lack caseId.
    Add it when EOLCase exists so Milestone 3 mappings stay valid.
    Returns True if a change was made.
    """
    class_names = {c["name"] for c in list_classes(graph)}
    prop_names = {p["name"] for p in list_datatype_properties(graph)}
    if "EOLCase" in class_names and "caseId" not in prop_names:
        add_datatype_property(
            graph,
            "caseId",
            "EOLCase",
            "string",
            True,
            "Unique end-of-life case identifier.",
        )
        return True
    return False


def seed_automotive_eol_ontology(path: Path | None = None) -> Graph:
    """
    Create the starter Automotive Battery EOL ontology.
    Safe to call repeatedly: overwrites the ontology file with a clean seed.
    """
    path = path or ONTOLOGY_FILE
    g = create_empty_ontology()

    classes = [
        ("Vehicle", "A car or other vehicle that contains a battery."),
        ("Battery", "A traction or auxiliary battery fitted in a vehicle."),
        ("Retailer", "Dealer or shop where the vehicle/battery was sold or registered."),
        ("Recycler", "Organisation that receives and recycles end-of-life batteries."),
        ("TransportProvider", "Company that moves batteries between sites."),
        ("EOLCase", "An end-of-life case opened when a battery needs collection."),
        ("Collection", "A physical collection event for a battery."),
        ("Certificate", "Proof that an EOL battery was handled correctly."),
    ]
    for name, desc in classes:
        add_class(g, name, desc)

    object_props = [
        ("hasBattery", "Vehicle", "Battery", "Vehicle contains this battery."),
        ("registeredWith", "Vehicle", "Retailer", "Vehicle is registered with a retailer."),
        ("hasEOLCase", "Battery", "EOLCase", "Battery has an open or closed EOL case."),
        ("assignedTo", "EOLCase", "Recycler", "EOL case is assigned to a recycler."),
        ("collectedBy", "Collection", "TransportProvider", "Collection performed by transporter."),
        ("transportedBy", "EOLCase", "TransportProvider", "EOL case transported by provider."),
        ("generatesCertificate", "EOLCase", "Certificate", "EOL case produces a certificate."),
    ]
    for name, domain, range_, desc in object_props:
        add_object_property(g, name, domain, range_, desc)

    datatype_props = [
        ("vin", "Vehicle", "string", True, "Vehicle Identification Number."),
        ("vehicleModel", "Vehicle", "string", False, "Model name of the vehicle."),
        ("batteryId", "Battery", "string", True, "Unique battery identifier."),
        ("batteryStatus", "Battery", "string", False, "Status such as Active or EOL."),
        ("retailerName", "Retailer", "string", False, "Display name of the retailer."),
        ("recyclerName", "Recycler", "string", False, "Display name of the recycler."),
        ("caseId", "EOLCase", "string", True, "Unique end-of-life case identifier."),
        ("caseStatus", "EOLCase", "string", False, "Status of the EOL case."),
        ("collectionDate", "Collection", "date", False, "Date the battery was collected."),
        ("certificateNumber", "Certificate", "string", True, "Unique certificate number."),
    ]
    for name, domain, dtype, mandatory, desc in datatype_props:
        add_datatype_property(g, name, domain, dtype, mandatory, desc)

    save_ontology(g, path)
    return g
