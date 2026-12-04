"""
Discovery document helpers — templates, uploads and text extraction.

Reuses CSV/JSON/Excel loading patterns from data_sources where possible.
Supports ordinary business documents without requiring the sample template.
"""

from __future__ import annotations

import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pandas as pd

from config import DISCOVERY_UPLOAD_DIR, TEMPLATES_DIR, UPLOADS_DIR

# Template is guidance only — never mandatory
TEMPLATE_BLANK_DOCX = "Ontology_Business_Input_Template.docx"
TEMPLATE_BLANK_MD = "Ontology_Business_Input_Template.md"
TEMPLATE_EXAMPLE_DOCX = "Automotive_Vehicle_Inventory_Sample_Input.docx"
TEMPLATE_EXAMPLE_MD = "Automotive_Vehicle_Inventory_Sample_Input.md"

DISCOVERY_SUFFIXES = {".csv", ".json", ".xlsx", ".xls", ".txt", ".md", ".docx"}


def ensure_dirs() -> None:
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    DISCOVERY_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


def list_templates() -> list[dict[str, Any]]:
    ensure_dirs()
    rows = []
    for name, label, kind in (
        (TEMPLATE_BLANK_DOCX, "Download Sample Input Template", "blank"),
        (TEMPLATE_BLANK_MD, "Sample Input Template (Markdown)", "blank"),
        (
            TEMPLATE_EXAMPLE_DOCX,
            "View Completed Automotive Vehicle Inventory Example",
            "example",
        ),
        (
            TEMPLATE_EXAMPLE_MD,
            "Completed Automotive Vehicle Inventory Example (Markdown)",
            "example",
        ),
    ):
        path = TEMPLATES_DIR / name
        if path.exists():
            rows.append(
                {
                    "name": name,
                    "label": label,
                    "kind": kind,
                    "path": str(path),
                    "size_bytes": path.stat().st_size,
                }
            )
    return rows


def template_path(name: str) -> Path:
    path = (TEMPLATES_DIR / name).resolve()
    if not str(path).startswith(str(TEMPLATES_DIR.resolve())):
        raise ValueError("Invalid template path")
    if not path.exists():
        raise FileNotFoundError(name)
    return path


def _safe_stem(name: str) -> str:
    stem = Path(name).stem
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "upload"
    return clean[:80]


def save_discovery_upload(filename: str, raw_bytes: bytes) -> Path:
    """Save a supporting document for discovery (does not require template format)."""
    ensure_dirs()
    suffix = Path(filename).suffix.lower()
    if suffix not in DISCOVERY_SUFFIXES:
        raise ValueError(
            f"Unsupported file type '{suffix}'. "
            f"Supported: {', '.join(sorted(DISCOVERY_SUFFIXES))}"
        )
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    target = DISCOVERY_UPLOAD_DIR / f"{_safe_stem(filename)}_{stamp}{suffix}"
    target.write_bytes(raw_bytes)
    # Smoke-extract so broken files fail early
    extract_text(target)
    return target


def _extract_docx(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/document.xml")
    root = ET.fromstring(xml)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    texts = []
    for node in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"):
        if node.text:
            texts.append(node.text)
        if node.tail:
            texts.append(node.tail)
    # Prefer paragraph breaks
    paras = []
    for p in root.findall(".//w:p", ns):
        bits = [t.text or "" for t in p.findall(".//w:t", ns)]
        line = "".join(bits).strip()
        if line:
            paras.append(line)
    return "\n".join(paras) if paras else " ".join(texts)


def extract_text(path: Path | str, max_chars: int = 20000) -> str:
    """Extract plain text from a discovery document for AI analysis."""
    path = Path(path)
    suffix = path.suffix.lower()
    text = ""
    if suffix in {".txt", ".md"}:
        text = path.read_text(encoding="utf-8", errors="replace")
    elif suffix == ".csv":
        df = pd.read_csv(path)
        text = f"CSV columns: {', '.join(map(str, df.columns))}\n"
        text += df.head(50).to_csv(index=False)
    elif suffix == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        text = json.dumps(payload, indent=2)[:max_chars]
    elif suffix in {".xlsx", ".xls"}:
        df = pd.read_excel(path)
        text = f"Excel columns: {', '.join(map(str, df.columns))}\n"
        text += df.head(50).to_csv(index=False)
    elif suffix == ".docx":
        text = _extract_docx(path)
    else:
        raise ValueError(f"Unsupported file type: {suffix}")
    text = text.strip()
    if len(text) > max_chars:
        text = text[: max_chars - 20] + "\n…[truncated]"
    return text


UPLOAD_GUIDANCE = {
    "what_to_upload": [
        "Business requirement documents",
        "Business problem statements",
        "Business process documents",
        "Process flow descriptions (or exported diagram notes)",
        "Business capability documents",
        "Business glossary",
        "Data dictionaries",
        "Entity and attribute lists",
        "Existing architecture documents (business view)",
        "Business rules and policies",
        "Excel files containing business information",
        "API or system data specifications",
    ],
    "what_makes_good_input": [
        "What the business is trying to achieve",
        "What problem needs to be solved",
        "Which activities are performed",
        "Which people or organisations are involved",
        "What important business objects are used",
        "How those objects interact",
        "What business rules apply",
        "What information needs to be tracked",
    ],
    "incomplete_ok": (
        "That's perfectly fine. Upload whatever information you have. "
        "AI will analyse it, identify what is available, highlight what is missing "
        "and ask you relevant questions."
    ),
}

FIELD_HELP = {
    "project_name": {
        "title": "What should I enter?",
        "body": "Give your project a meaningful name that business colleagues will recognise.",
        "example": "Vehicle Inventory Optimisation",
    },
    "business_area": {
        "title": "What should I enter?",
        "body": "Which business area does this problem relate to?",
        "example": "Automotive, Banking, Retail, Healthcare, Logistics.",
    },
    "business_problem": {
        "title": "What should I enter?",
        "body": (
            "Explain the current challenge, who is affected and what outcome is needed. "
            "Write in your own words. You do not need to know the technical solution."
        ),
        "example": (
            "We currently have limited visibility of vehicle inventory across manufacturing "
            "plants, logistics compounds, ports and retailers. Vehicles can take around 45 days "
            "to move from a plant to a logistics depot and another 45 days to reach retailers. "
            "We want to improve visibility, predict delivery delays and make better inventory decisions."
        ),
    },
    "expected_outcome": {
        "title": "What should I enter?",
        "body": "Describe what a successful outcome would look like for the business.",
        "example": "Reduce delivery delays, improve stock allocation and avoid excess inventory.",
    },
    "additional_context": {
        "title": "What should I enter?",
        "body": (
            "Add anything else you know about the process, people involved, "
            "business constraints or current challenges."
        ),
        "example": "Allocation is decided weekly by the logistics planning team.",
    },
    "business_process": {
        "title": "What should I enter?",
        "body": "Describe the activities that happen from the beginning to the end of the process.",
        "example": "Manufacture → hold at compound → ship via port → allocate to market → deliver to retailer.",
    },
    "business_entity": {
        "title": "What does this mean?",
        "body": (
            "An important business object or concept — for example Vehicle, Customer, "
            "Order, Plant or Invoice. You do not need to invent these now; AI can suggest them."
        ),
        "example": "Vehicle",
    },
    "attribute": {
        "title": "What does this mean?",
        "body": "A detail that describes an entity. For example, a Vehicle may have VIN, model and colour.",
        "example": "VIN",
    },
    "relationship": {
        "title": "What does this mean?",
        "body": "How two business concepts are connected. For example, a Customer places an Order.",
        "example": "Plant produces Vehicle",
    },
    "business_rule": {
        "title": "What should I enter?",
        "body": "A condition or requirement that the business must follow.",
        "example": "A vehicle cannot be delivered to a retailer until it is allocated to a market.",
    },
    "lifecycle": {
        "title": "What should I enter?",
        "body": "The different stages an entity passes through during its lifetime.",
        "example": "Manufactured → In transit → At retailer",
    },
}

BUSINESS_AREA_OPTIONS = [
    "Automotive",
    "Banking",
    "Retail",
    "Healthcare",
    "Logistics",
    "Manufacturing",
    "Insurance",
    "Telecom",
    "Public sector",
    "Other / cross-domain",
]
