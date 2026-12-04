"""
AI Business Discovery — draft business model before OWL commit.

Stages covered here:
  problem input → AI analysis → gap questions → conversational updates →
  domain/entity review → intermediate JSON → ontology commit → validation → versions.

All AI output is marked suggested / unconfirmed until the user confirms.
Uses optional Ollama; falls back to heuristic extraction when the LLM is unavailable.
"""

from __future__ import annotations

import copy
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from rdflib import Literal, RDFS

import graph_engine as ge
from ai_assistant import check_ollama
from config import DISCOVERY_DIR, OLLAMA_MODEL, OLLAMA_URL, ONTOLOGY_DIR

# Review statuses (business language)
STATUS_SUGGESTED = "suggested"
STATUS_CONFIRMED = "confirmed"
STATUS_REJECTED = "rejected"
STATUS_OPEN = "open_question"

# Project lifecycle
LIFE_DRAFT = "Draft"
LIFE_UNDER_REVIEW = "Under Review"
LIFE_APPROVED = "Approved"
LIFE_PUBLISHED = "Published"

PRIORITIES = ("High", "Medium", "Low")

AI_DISCLAIMER = (
    "AI-generated and unconfirmed — review before treating as a business fact."
)


# ---------------------------------------------------------------------------
# Paths / I/O
# ---------------------------------------------------------------------------


def ensure_discovery_dir() -> Path:
    DISCOVERY_DIR.mkdir(parents=True, exist_ok=True)
    return DISCOVERY_DIR


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return cleaned[:48] or "project"


def _new_id(prefix: str = "id") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _item(
    name: str,
    *,
    definition: str = "",
    status: str = STATUS_SUGGESTED,
    **extra: Any,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": _new_id("item"),
        "name": name.strip(),
        "definition": definition.strip(),
        "status": status,
        "provenance": "ai",
        "ai_generated": True,
        "disclaimer": AI_DISCLAIMER,
    }
    row.update(extra)
    return row


def empty_project(
    name: str,
    business_problem: str = "",
    *,
    business_domain: str = "",
    expected_outcome: str = "",
    additional_context: str = "",
    start_mode: str = "problem",
) -> dict[str, Any]:
    """Create an empty discovery project (no hardcoded sample model)."""
    project_id = f"{_slug(name)}-{uuid.uuid4().hex[:6]}"
    mode = start_mode if start_mode in ("problem", "documents") else "problem"
    return {
        "id": project_id,
        "schema_version": "1.1",
        "lifecycle_status": LIFE_DRAFT,
        "created_at": _now(),
        "updated_at": _now(),
        "version": 1,
        "versions": [],
        "start_mode": mode,
        "project": {
            "name": name.strip() or "Untitled Discovery",
            "businessDomain": business_domain.strip(),
            "businessProblem": business_problem.strip(),
            "expectedOutcome": expected_outcome.strip(),
            "additionalContext": additional_context.strip(),
        },
        "documents": [],
        "upload_checklist": {
            "document_uploaded": False,
            "content_extracted": False,
            "business_problem_identified": bool(business_problem.strip()),
            "key_concepts_identified": False,
            "missing_information_identified": False,
            "user_review_pending": True,
        },
        "objectives": [],
        "capabilities": [],
        "domains": [],
        "entities": [],
        "relationships": [],
        "businessRules": [],
        "lifecycle": [],
        "openQuestions": [],
        "assumptions": [],
        "gapAnalysis": [],
        "inputAssessment": {
            "explicit": [],
            "suggested": [],
            "missing": [],
            "conflicting": [],
            "unknown": [],
        },
        "collectionSuggestions": [],
        "conversation": [],
        "provenance": [
            {
                "at": _now(),
                "event": "project_created",
                "detail": f"Project created via start mode '{mode}'.",
            }
        ],
        "changeHistory": [],
        "analysis_meta": {
            "source": None,
            "model": None,
            "disclaimer": AI_DISCLAIMER,
            "analysed_at": None,
        },
        "validation_report": None,
        "committed_ontology_path": None,
        "approval": None,
    }


def project_path(project_id: str) -> Path:
    ensure_discovery_dir()
    safe = re.sub(r"[^a-zA-Z0-9_\-]", "_", project_id)
    return DISCOVERY_DIR / f"{safe}.json"


def update_problem_text(project: dict[str, Any], text: str) -> dict[str, Any]:
    project = copy.deepcopy(project)
    project.setdefault("project", {})["businessProblem"] = (text or "").strip()
    project.setdefault("upload_checklist", {})["business_problem_identified"] = bool(
        (text or "").strip()
    )
    _record_change(project, "problem_updated", "User edited problem text")
    return project


def update_project_fields(
    project: dict[str, Any],
    *,
    name: str | None = None,
    business_domain: str | None = None,
    expected_outcome: str | None = None,
    additional_context: str | None = None,
    business_problem: str | None = None,
    start_mode: str | None = None,
) -> dict[str, Any]:
    project = copy.deepcopy(project)
    proj = project.setdefault("project", {})
    if name is not None:
        proj["name"] = name.strip()
    if business_domain is not None:
        proj["businessDomain"] = business_domain.strip()
    if expected_outcome is not None:
        proj["expectedOutcome"] = expected_outcome.strip()
    if additional_context is not None:
        proj["additionalContext"] = additional_context.strip()
    if business_problem is not None:
        proj["businessProblem"] = business_problem.strip()
        project.setdefault("upload_checklist", {})["business_problem_identified"] = bool(
            business_problem.strip()
        )
    if start_mode in ("problem", "documents"):
        project["start_mode"] = start_mode
    _record_change(project, "project_fields_updated", "User updated project input fields")
    return project


def attach_document(
    project: dict[str, Any],
    *,
    path: str | Path,
    original_name: str,
    extracted_text: str,
) -> dict[str, Any]:
    """
    Attach a supporting document without wiping prior answers.
    New content is stored for the next analysis pass.
    """
    project = copy.deepcopy(project)
    doc = {
        "id": _new_id("doc"),
        "name": original_name,
        "path": str(path),
        "attached_at": _now(),
        "extracted_chars": len(extracted_text or ""),
        "excerpt": (extracted_text or "")[:1200],
        "status": "extracted" if (extracted_text or "").strip() else "upload_only",
    }
    project.setdefault("documents", []).append(doc)
    checklist = project.setdefault("upload_checklist", {})
    checklist["document_uploaded"] = True
    checklist["content_extracted"] = bool((extracted_text or "").strip())
    checklist["user_review_pending"] = True
    _record_change(project, "document_attached", original_name)
    project.setdefault("conversation", []).append(
        {
            "role": "assistant",
            "at": _now(),
            "text": (
                f"Attached '{original_name}'. Previous answers are kept. "
                "Re-run analysis when ready — I will highlight new findings for review."
            ),
        }
    )
    return project


def combined_input_text(project: dict[str, Any]) -> str:
    """Assemble problem + context + document excerpts for analysis."""
    proj = project.get("project") or {}
    parts = [
        f"Business problem:\n{proj.get('businessProblem') or ''}",
        f"Expected outcome:\n{proj.get('expectedOutcome') or ''}",
        f"Business area:\n{proj.get('businessDomain') or ''}",
        f"Additional context:\n{proj.get('additionalContext') or ''}",
    ]
    for doc in project.get("documents") or []:
        excerpt = doc.get("excerpt") or ""
        if excerpt:
            parts.append(f"Document '{doc.get('name')}':\n{excerpt}")
    return "\n\n".join(p for p in parts if p.split(":\n", 1)[-1].strip())


def dynamic_collection_suggestions(problem: str) -> list[dict[str, Any]]:
    """
    Suggest useful information to collect based on terms in the submitted problem.
    Triggered only by concepts present in the user text (not a fixed industry pack).
    """
    text = (problem or "").lower()
    suggestions: list[dict[str, Any]] = []

    def add(theme: str, questions: list[str]) -> None:
        suggestions.append(
            {
                "theme": theme,
                "questions": questions,
                "ai_generated": True,
                "disclaimer": AI_DISCLAIMER,
            }
        )

    if any(k in text for k in ("inventor", "stock", "warehouse", "allocation")):
        add(
            "Inventory-related signals in your problem",
            [
                "What items are being tracked?",
                "Where are they stored?",
                "Who owns them?",
                "What changes their availability?",
                "What events update inventory?",
                "What rules determine allocation?",
            ],
        )
    if any(k in text for k in ("onboard", "kyc", "know your customer", "customer registration")):
        add(
            "Customer onboarding signals in your problem",
            [
                "Who is the customer?",
                "What information identifies the customer?",
                "What steps are involved in onboarding?",
                "What checks must be completed?",
                "What determines successful onboarding?",
            ],
        )
    if "batter" in text or "recycl" in text or "eol" in text:
        add(
            "Battery / recycling signals in your problem",
            [
                "Which battery is being tracked?",
                "Which organisation raises the request?",
                "Who collects the battery?",
                "Where is the battery received?",
                "What confirms successful recycling?",
                "What certificate is required?",
            ],
        )
    if any(k in text for k in ("vehicle", "plant", "port", "retailer", "compound")):
        add(
            "Vehicle distribution signals in your problem",
            [
                "Is VIN the unique identifier throughout the journey?",
                "Can a vehicle move between multiple compounds?",
                "Who makes the stock allocation decision?",
                "What confirms that a vehicle has been delivered to a retailer?",
                "Is historical vehicle movement information available?",
            ],
        )
    if not suggestions:
        add(
            "General discovery prompts from your description",
            [
                "What are the most important business objects in this process?",
                "Who makes key decisions today?",
                "Which systems hold the current information?",
                "What would tell you the problem is solved?",
            ],
        )
    return suggestions


def _status_for_collection(items: list[dict[str, Any]]) -> str:
    active = [i for i in items if i.get("status") != STATUS_REJECTED]
    if not active:
        return "Missing"
    confirmed = sum(1 for i in active if i.get("status") == STATUS_CONFIRMED)
    suggested = sum(1 for i in active if i.get("status") == STATUS_SUGGESTED)
    openish = sum(1 for i in active if i.get("status") == STATUS_OPEN)
    if confirmed and not suggested and not openish:
        return "Confirmed"
    if confirmed and (suggested or openish):
        return "Partially available"
    if suggested and not confirmed:
        return "Suggested"
    if openish and not suggested and not confirmed:
        return "Needs review"
    return "Needs review"


def completeness_dashboard(project: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Input completeness view for business users.
    Does not invent a fake completion percentage.
    """
    proj = project.get("project") or {}
    problem = (proj.get("businessProblem") or "").strip()
    outcome = (proj.get("expectedOutcome") or "").strip()
    ownership = any((d.get("ownership") or "").strip() for d in project.get("domains") or [])
    source_known = any(
        "source" in ((a.get("name") or "") + (a.get("definition") or "")).lower()
        for a in project.get("assumptions") or []
    ) or any(
        "source system" in (q.get("concept") or "").lower()
        and q.get("status") == "answered"
        for q in project.get("openQuestions") or []
    )

    def row(area: str, status: str, detail: str, blocks: bool = False) -> dict[str, Any]:
        return {
            "area": area,
            "status": status,
            "detail": detail,
            "blocks_reliable_generation": blocks,
        }

    rows = [
        row(
            "Business problem",
            "Provided" if problem else "Missing",
            "User-provided problem statement" if problem else "Enter a business problem to continue",
            blocks=not bool(problem),
        ),
        row(
            "Business objectives",
            _status_for_collection(project.get("objectives") or [])
            if (project.get("objectives") or outcome)
            else ("Provided" if outcome else "Missing"),
            outcome or "Objectives from analysis or expected outcome field",
        ),
        row(
            "Business capabilities",
            _status_for_collection(project.get("capabilities") or []),
            f"{len(project.get('capabilities') or [])} capability suggestion(s)",
        ),
        row(
            "Business domains",
            _status_for_collection(project.get("domains") or []),
            f"{len([d for d in project.get('domains') or [] if d.get('status') != STATUS_REJECTED])} domain(s)",
        ),
        row(
            "Business entities",
            _status_for_collection(project.get("entities") or []),
            f"{len([e for e in project.get('entities') or [] if e.get('status') != STATUS_REJECTED])} entity(ies)",
            blocks=not any(
                e.get("status") == STATUS_CONFIRMED for e in project.get("entities") or []
            ),
        ),
        row(
            "Attributes",
            (
                "Partially available"
                if any((e.get("attributes") or []) for e in project.get("entities") or [])
                else "Missing"
            ),
            "Attribute suggestions on entities",
        ),
        row(
            "Relationships",
            _status_for_collection(project.get("relationships") or []),
            f"{len(project.get('relationships') or [])} relationship suggestion(s)",
        ),
        row(
            "Business rules",
            _status_for_collection(project.get("businessRules") or []),
            "Rules may remain open for later review",
        ),
        row(
            "Lifecycle",
            _status_for_collection(project.get("lifecycle") or []),
            "Lifecycle stages / events",
        ),
        row(
            "Source systems",
            "Provided" if source_known else "Unknown",
            "Where data lives today",
        ),
        row(
            "Business ownership",
            "Provided" if ownership else "Unknown",
            "Domain / process ownership",
        ),
        row(
            "Supporting documents",
            "Provided" if project.get("documents") else "Missing",
            f"{len(project.get('documents') or [])} file(s) attached (optional)",
        ),
    ]
    return rows


def build_input_assessment(project: dict[str, Any]) -> dict[str, Any]:
    """
    Separate explicit / suggested / missing / conflicting / unknown information.
    Never labels AI suggestions as confirmed facts.
    """
    proj = project.get("project") or {}
    explicit: list[str] = []
    suggested: list[str] = []
    missing: list[str] = []
    conflicting: list[str] = []
    unknown: list[str] = []

    if (proj.get("businessProblem") or "").strip():
        explicit.append(f"Business problem: {proj['businessProblem'][:240]}")
    if (proj.get("expectedOutcome") or "").strip():
        explicit.append(f"Expected outcome: {proj['expectedOutcome'][:240]}")
    if (proj.get("businessDomain") or "").strip():
        explicit.append(f"Business area: {proj['businessDomain']}")
    if (proj.get("additionalContext") or "").strip():
        explicit.append(f"Additional context: {proj['additionalContext'][:240]}")
    for doc in project.get("documents") or []:
        explicit.append(f"Document attached: {doc.get('name')}")

    for kind, key in (
        ("Objective", "objectives"),
        ("Capability", "capabilities"),
        ("Domain", "domains"),
        ("Entity", "entities"),
        ("Relationship", "relationships"),
        ("Rule", "businessRules"),
        ("Lifecycle", "lifecycle"),
    ):
        for item in project.get(key) or []:
            status = item.get("status")
            name = item.get("name") or item.get("relationship") or kind
            if status == STATUS_CONFIRMED:
                explicit.append(f"{kind} confirmed: {name}")
            elif status == STATUS_SUGGESTED or item.get("ai_generated"):
                suggested.append(f"{kind} suggested: {name} — {AI_DISCLAIMER}")
            elif status == STATUS_OPEN:
                missing.append(f"{kind} needs clarification: {name}")

    for gap in project.get("gapAnalysis") or []:
        miss = gap.get("missing") or ""
        if miss:
            missing.append(f"{gap.get('area')}: {miss}")

    for q in project.get("openQuestions") or []:
        if q.get("status") == STATUS_OPEN:
            if q.get("unknown"):
                unknown.append(q.get("question") or q.get("id"))
            else:
                missing.append(q.get("question") or q.get("id"))

    for a in project.get("assumptions") or []:
        if a.get("status") == STATUS_SUGGESTED:
            suggested.append(f"Assumption: {a.get('name')} — {AI_DISCLAIMER}")

    # Soft conflict: same entity name with differing definitions in conversation notes
    by_name: dict[str, list[str]] = {}
    for e in project.get("entities") or []:
        if e.get("status") == STATUS_REJECTED:
            continue
        key = (e.get("name") or "").lower()
        by_name.setdefault(key, []).append((e.get("definition") or "").strip())
    for name, defs in by_name.items():
        uniq = {d for d in defs if d}
        if len(uniq) > 1:
            conflicting.append(
                f"Entity '{name}' has differing definitions in the draft — please reconcile."
            )

    return {
        "explicit": explicit,
        "suggested": suggested,
        "missing": missing,
        "conflicting": conflicting,
        "unknown": unknown,
        "disclaimer": AI_DISCLAIMER,
        "generated_at": _now(),
    }


def upload_checklist_view(project: dict[str, Any]) -> list[dict[str, str]]:
    cl = project.get("upload_checklist") or {}
    analysed = bool((project.get("analysis_meta") or {}).get("analysed_at"))
    return [
        {
            "step": "Document uploaded",
            "status": "Done" if cl.get("document_uploaded") else "Optional / pending",
        },
        {
            "step": "Content extracted",
            "status": "Done" if cl.get("content_extracted") else "Pending",
        },
        {
            "step": "Business problem identified",
            "status": "Done" if cl.get("business_problem_identified") else "Needed",
        },
        {
            "step": "Key concepts identified",
            "status": "Done" if analysed or cl.get("key_concepts_identified") else "Pending analysis",
        },
        {
            "step": "Missing information identified",
            "status": "Done"
            if analysed or cl.get("missing_information_identified")
            else "Pending analysis",
        },
        {
            "step": "User review pending",
            "status": "Yes" if cl.get("user_review_pending", True) else "Review complete",
        },
    ]


def save_project(project: dict[str, Any]) -> Path:
    project = copy.deepcopy(project)
    project["updated_at"] = _now()
    path = project_path(project["id"])
    path.write_text(json.dumps(project, indent=2), encoding="utf-8")
    return path


def load_project(project_id: str) -> dict[str, Any]:
    path = project_path(project_id)
    if not path.exists():
        raise FileNotFoundError(f"Discovery project not found: {project_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def list_projects() -> list[dict[str, Any]]:
    ensure_discovery_dir()
    rows: list[dict[str, Any]] = []
    for path in sorted(DISCOVERY_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        rows.append(
            {
                "id": data.get("id", path.stem),
                "name": (data.get("project") or {}).get("name", path.stem),
                "lifecycle_status": data.get("lifecycle_status", LIFE_DRAFT),
                "updated_at": data.get("updated_at", ""),
                "version": data.get("version", 1),
                "open_questions": len(
                    [q for q in data.get("openQuestions", []) if q.get("status") == STATUS_OPEN]
                ),
            }
        )
    return rows


def _record_change(project: dict[str, Any], action: str, detail: str) -> None:
    project.setdefault("changeHistory", []).append(
        {"at": _now(), "action": action, "detail": detail}
    )
    project.setdefault("provenance", []).append(
        {"at": _now(), "event": action, "detail": detail}
    )


# ---------------------------------------------------------------------------
# Schema validation (lightweight — no extra dependency)
# ---------------------------------------------------------------------------


REQUIRED_TOP_KEYS = (
    "id",
    "project",
    "domains",
    "entities",
    "relationships",
    "businessRules",
    "lifecycle",
    "openQuestions",
    "assumptions",
    "provenance",
)


def validate_draft_schema(project: dict[str, Any]) -> dict[str, Any]:
    """Validate intermediate JSON shape. Returns {ok, errors}."""
    errors: list[str] = []
    if not isinstance(project, dict):
        return {"ok": False, "errors": ["Project must be a JSON object."]}
    for key in REQUIRED_TOP_KEYS:
        if key not in project:
            errors.append(f"Missing top-level key: {key}")
    proj = project.get("project")
    if not isinstance(proj, dict):
        errors.append("project must be an object")
    else:
        if not str(proj.get("businessProblem") or "").strip():
            errors.append("project.businessProblem is required")
        if not str(proj.get("name") or "").strip():
            errors.append("project.name is required")
    for list_key in (
        "domains",
        "entities",
        "relationships",
        "businessRules",
        "lifecycle",
        "openQuestions",
        "assumptions",
    ):
        if list_key in project and not isinstance(project[list_key], list):
            errors.append(f"{list_key} must be a list")
    for ent in project.get("entities") or []:
        if not isinstance(ent, dict) or not ent.get("name"):
            errors.append("Each entity needs a name")
            break
        for attr in ent.get("attributes") or []:
            if not isinstance(attr, dict) or not attr.get("name"):
                errors.append(f"Entity {ent.get('name')}: attribute missing name")
                break
    for rel in project.get("relationships") or []:
        if not isinstance(rel, dict):
            errors.append("relationships entries must be objects")
            break
        for field in ("source", "relationship", "target"):
            if not rel.get(field):
                errors.append(f"Relationship missing {field}")
                break
    return {"ok": not errors, "errors": errors}


def intermediate_business_model(project: dict[str, Any]) -> dict[str, Any]:
    """Export the Stage-7 intermediate JSON (confirmed + suggested; exclude rejected)."""

    def keep(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [copy.deepcopy(i) for i in items if i.get("status") != STATUS_REJECTED]

    return {
        "project": copy.deepcopy(project.get("project") or {}),
        "lifecycle_status": project.get("lifecycle_status"),
        "version": project.get("version"),
        "domains": keep(project.get("domains") or []),
        "entities": keep(project.get("entities") or []),
        "relationships": keep(project.get("relationships") or []),
        "businessRules": keep(project.get("businessRules") or []),
        "lifecycle": keep(project.get("lifecycle") or []),
        "openQuestions": [
            copy.deepcopy(q)
            for q in (project.get("openQuestions") or [])
            if q.get("status") == STATUS_OPEN
        ],
        "assumptions": keep(project.get("assumptions") or []),
        "provenance": copy.deepcopy(project.get("provenance") or []),
        "analysis_meta": copy.deepcopy(project.get("analysis_meta") or {}),
        "disclaimer": AI_DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# Heuristic analysis (offline fallback)
# ---------------------------------------------------------------------------


_ENTITY_HINTS = [
    ("vehicle", "Vehicle", "A finished vehicle tracked through manufacturing and distribution."),
    ("plant", "Plant", "A manufacturing location where vehicles are produced."),
    ("compound", "Compound", "A storage yard or holding area for vehicles."),
    ("port", "Port", "A port location used in vehicle shipping."),
    ("market", "Market", "A sales market or region to which vehicles may be allocated."),
    ("retailer", "Retailer", "A retail outlet that receives vehicles for sale."),
    ("dealer", "Dealer", "A dealer location that receives vehicles."),
    ("inventory", "InventoryPosition", "A view of stock held at a location."),
    ("battery", "Battery", "A vehicle battery asset tracked for lifecycle events."),
    ("customer", "Customer", "A party that purchases or receives a vehicle."),
    ("shipment", "Shipment", "A logistics movement of one or more vehicles."),
    ("order", "SalesOrder", "A commercial order influencing allocation."),
]

_DOMAIN_HINTS = [
    ("vehicle", "Vehicle", "Vehicle identity, configuration and lifecycle."),
    ("inventor", "Inventory", "Stock visibility, allocation and optimisation."),
    ("logistic", "Logistics", "Movement, transportation and delivery."),
    ("port", "Logistics", "Movement, transportation and delivery."),
    ("compound", "Logistics", "Movement, transportation and delivery."),
    ("market", "Commercial", "Markets, retailers and commercial allocation."),
    ("retail", "Commercial", "Markets, retailers and commercial allocation."),
    ("manufactur", "Manufacturing", "Plant production and release."),
    ("plant", "Manufacturing", "Plant production and release."),
]


def _unique_by_name(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in items:
        key = (item.get("name") or "").strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def heuristic_analyse(problem: str) -> dict[str, Any]:
    """
    Deterministic bootstrap from problem text.
    Marks every item as AI-suggested / unconfirmed.
    """
    text = (problem or "").lower()
    objectives: list[dict[str, Any]] = []
    if "visib" in text:
        objectives.append(
            _item(
                "Improve inventory visibility",
                definition="Make vehicle stock visible across locations in the chain.",
            )
        )
    if "delay" in text or "predict" in text:
        objectives.append(
            _item(
                "Predict delivery delays",
                definition="Anticipate late movements using movement and location data.",
            )
        )
    if "optim" in text or "stock level" in text:
        objectives.append(
            _item(
                "Optimise stock levels",
                definition="Support decisions that balance stock across locations and markets.",
            )
        )
    if "allocat" in text or "decision" in text:
        objectives.append(
            _item(
                "Improve inventory decisions",
                definition="Improve allocation and redistribution decisions.",
            )
        )
    if not objectives:
        objectives.append(
            _item(
                "Clarify business outcome",
                definition="Problem statement is thin — confirm the primary business objective.",
                status=STATUS_OPEN,
            )
        )

    entities: list[dict[str, Any]] = []
    for needle, name, definition in _ENTITY_HINTS:
        if needle in text:
            attrs: list[dict[str, Any]] = []
            if name == "Vehicle":
                if "vin" in text:
                    attrs.append(
                        {
                            "name": "VIN",
                            "type": "string",
                            "required": True,
                            "status": STATUS_SUGGESTED,
                            "ai_generated": True,
                            "disclaimer": AI_DISCLAIMER,
                        }
                    )
                else:
                    attrs.append(
                        {
                            "name": "VIN",
                            "type": "string",
                            "required": True,
                            "status": STATUS_OPEN,
                            "ai_generated": True,
                            "disclaimer": AI_DISCLAIMER,
                            "note": "Identity attribute inferred as likely needed; not stated explicitly.",
                        }
                    )
                attrs.append(
                    {
                        "name": "Location",
                        "type": "string",
                        "required": False,
                        "status": STATUS_SUGGESTED,
                        "ai_generated": True,
                        "disclaimer": AI_DISCLAIMER,
                    }
                )
            entities.append(
                _item(name, definition=definition, attributes=attrs, domain="")
            )

    domains: list[dict[str, Any]] = []
    for needle, name, definition in _DOMAIN_HINTS:
        if needle in text:
            domains.append(
                _item(
                    name,
                    definition=definition,
                    subdomains=[],
                    ownership="",
                    rationale=(
                        "Suggested from business capabilities and concepts in the problem text, "
                        "not from application or database names."
                    ),
                )
            )
    domains = _unique_by_name(domains)
    if not domains and entities:
        domains.append(
            _item(
                "Core Business",
                definition="Holding domain until capabilities are clarified.",
                subdomains=[],
                ownership="",
                rationale="Fallback domain because few capability signals were found.",
            )
        )

    # Light subdomain suggestions
    for dom in domains:
        if dom["name"] == "Vehicle":
            dom["subdomains"] = [
                {"name": "Vehicle Identity", "status": STATUS_SUGGESTED},
                {"name": "Vehicle Lifecycle", "status": STATUS_SUGGESTED},
            ]
        elif dom["name"] == "Logistics":
            dom["subdomains"] = [
                {"name": "Transportation", "status": STATUS_SUGGESTED},
                {"name": "Vehicle Movement", "status": STATUS_SUGGESTED},
                {"name": "Delivery Management", "status": STATUS_SUGGESTED},
            ]
        elif dom["name"] == "Inventory":
            dom["subdomains"] = [
                {"name": "Stock Visibility", "status": STATUS_SUGGESTED},
                {"name": "Inventory Allocation", "status": STATUS_SUGGESTED},
                {"name": "Stock Optimisation", "status": STATUS_SUGGESTED},
            ]

    # Assign entities to domains when obvious
    name_to_domain = {
        "Vehicle": "Vehicle",
        "Battery": "Vehicle",
        "Plant": "Manufacturing",
        "Compound": "Logistics",
        "Port": "Logistics",
        "Shipment": "Logistics",
        "Market": "Commercial",
        "Retailer": "Commercial",
        "Dealer": "Commercial",
        "InventoryPosition": "Inventory",
        "SalesOrder": "Commercial",
        "Customer": "Commercial",
    }
    domain_names = {d["name"] for d in domains}
    for ent in entities:
        suggested = name_to_domain.get(ent["name"], "")
        if suggested and suggested in domain_names:
            ent["domain"] = suggested

    relationships: list[dict[str, Any]] = []
    names = {e["name"] for e in entities}

    def rel(source: str, name: str, target: str, definition: str) -> None:
        if source in names and target in names:
            relationships.append(
                _item(
                    name,
                    definition=definition,
                    source=source,
                    relationship=name,
                    target=target,
                    cardinality="",
                )
            )

    rel("Plant", "produces", "Vehicle", "Plant manufactures a vehicle.")
    rel("Vehicle", "storedAt", "Compound", "Vehicle may be held at a compound.")
    rel("Vehicle", "movesThrough", "Port", "Vehicle may pass through a port.")
    rel("Vehicle", "allocatedTo", "Market", "Vehicle may be allocated to a market.")
    rel("Retailer", "receives", "Vehicle", "Retailer receives a vehicle.")
    rel("Dealer", "receives", "Vehicle", "Dealer receives a vehicle.")
    rel("Vehicle", "heldAs", "InventoryPosition", "Vehicle contributes to inventory position.")

    capabilities = []
    if "visib" in text:
        capabilities.append(_item("Inventory visibility", definition="See stock by location."))
    if "predict" in text or "delay" in text:
        capabilities.append(_item("Delay prediction", definition="Forecast late deliveries."))
    if "optim" in text:
        capabilities.append(_item("Stock optimisation", definition="Balance inventory levels."))
    if "allocat" in text:
        capabilities.append(_item("Allocation management", definition="Allocate vehicles to markets."))

    lifecycle = []
    if "Vehicle" in names and any(x in text for x in ("move", "port", "compound", "plant", "retail")):
        lifecycle.append(
            _item(
                "Vehicle movement",
                definition="Suggested movement lifecycle — states not fully specified.",
                entity="Vehicle",
                stages=["Manufactured", "InCompound", "InTransit", "AtPort", "AtRetailer"],
                events=["Released", "Shipped", "Arrived", "Allocated", "Delivered"],
                status=STATUS_SUGGESTED,
            )
        )

    rules = []
    if "allocat" in text or "optim" in text:
        rules.append(
            _item(
                "Allocation rules required",
                definition="Business rules for market allocation are not yet specified.",
                entity="Vehicle",
                status=STATUS_OPEN,
            )
        )

    assumptions = [
        _item(
            "Location chain is linear",
            definition="Assumed vehicles typically flow Plant → Compound → Port → Market → Retailer; unconfirmed.",
        )
    ]

    return {
        "objectives": _unique_by_name(objectives),
        "capabilities": _unique_by_name(capabilities),
        "domains": domains,
        "entities": _unique_by_name(entities),
        "relationships": relationships,
        "businessRules": rules,
        "lifecycle": lifecycle,
        "assumptions": assumptions,
        "source": "heuristic",
    }


# ---------------------------------------------------------------------------
# Ollama structured analysis
# ---------------------------------------------------------------------------


ANALYSIS_SYSTEM = """You are an experienced Business Analyst and Enterprise Architect.
Analyse the business problem and return ONLY valid JSON (no markdown) with this shape:
{
  "objectives": [{"name": "...", "definition": "..."}],
  "capabilities": [{"name": "...", "definition": "..."}],
  "domains": [{"name": "...", "definition": "...", "rationale": "...", "subdomains": [{"name": "..."}]}],
  "entities": [{"name": "...", "definition": "...", "domain": "...", "attributes": [{"name": "...", "type": "string", "required": false}]}],
  "relationships": [{"source": "...", "relationship": "...", "target": "...", "definition": "...", "cardinality": ""}],
  "lifecycle": [{"name": "...", "entity": "...", "definition": "...", "stages": [], "events": []}],
  "businessRules": [{"name": "...", "definition": "...", "entity": "..."}],
  "assumptions": [{"name": "...", "definition": "..."}],
  "openQuestions": [{"question": "...", "why": "...", "concept": "...", "priority": "High|Medium|Low", "mandatory": true}]
}
Rules:
- Do NOT invent business facts as confirmed. Everything is a suggestion.
- Prefer concepts explicitly mentioned; mark inferences carefully in definitions.
- Domains must reflect business capabilities/responsibilities, NOT apps or databases.
- Keep lists focused (max ~8 entities, ~6 domains).
"""


def _ollama_json(system: str, user: str, model: str, timeout: float = 90.0) -> dict[str, Any]:
    response = requests.post(
        f"{OLLAMA_URL.rstrip('/')}/api/chat",
        json={
            "model": model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "options": {"temperature": 0.2},
        },
        timeout=timeout,
    )
    response.raise_for_status()
    content = (response.json().get("message") or {}).get("content") or ""
    # Strip accidental fences
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*", "", content)
        content = re.sub(r"\s*```$", "", content)
    return json.loads(content)


def _normalise_analysis_payload(raw: dict[str, Any], source: str) -> dict[str, Any]:
    def as_items(key: str, extra_map: dict[str, str] | None = None) -> list[dict[str, Any]]:
        rows = []
        for entry in raw.get(key) or []:
            if isinstance(entry, str):
                rows.append(_item(entry))
                continue
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or entry.get("question") or "").strip()
            if not name and key != "openQuestions":
                continue
            if key == "openQuestions":
                rows.append(
                    {
                        "id": _new_id("q"),
                        "question": str(entry.get("question") or "").strip(),
                        "why": str(entry.get("why") or "").strip(),
                        "concept": str(entry.get("concept") or "").strip(),
                        "priority": entry.get("priority")
                        if entry.get("priority") in PRIORITIES
                        else "Medium",
                        "mandatory": bool(entry.get("mandatory", True)),
                        "status": STATUS_OPEN,
                        "answer": None,
                        "ai_generated": True,
                        "disclaimer": AI_DISCLAIMER,
                    }
                )
                continue
            kwargs: dict[str, Any] = {
                "definition": str(entry.get("definition") or "").strip(),
            }
            if extra_map:
                for src_key, dest_key in extra_map.items():
                    if src_key in entry:
                        kwargs[dest_key] = entry[src_key]
            # Pass through common nested fields
            for field in (
                "subdomains",
                "attributes",
                "source",
                "relationship",
                "target",
                "cardinality",
                "entity",
                "stages",
                "events",
                "domain",
                "ownership",
                "rationale",
            ):
                if field in entry and field not in kwargs:
                    kwargs[field] = entry[field]
            if key == "relationships":
                kwargs.setdefault("source", entry.get("source"))
                kwargs.setdefault("relationship", entry.get("relationship") or name)
                kwargs.setdefault("target", entry.get("target"))
                name = str(kwargs.get("relationship") or name)
            item = _item(name, **kwargs)
            # Ensure attributes carry status
            if "attributes" in item and isinstance(item["attributes"], list):
                fixed = []
                for attr in item["attributes"]:
                    if isinstance(attr, str):
                        fixed.append(
                            {
                                "name": attr,
                                "type": "string",
                                "required": False,
                                "status": STATUS_SUGGESTED,
                                "ai_generated": True,
                                "disclaimer": AI_DISCLAIMER,
                            }
                        )
                    elif isinstance(attr, dict) and attr.get("name"):
                        attr = dict(attr)
                        attr.setdefault("status", STATUS_SUGGESTED)
                        attr.setdefault("type", "string")
                        attr.setdefault("required", False)
                        attr.setdefault("ai_generated", True)
                        attr.setdefault("disclaimer", AI_DISCLAIMER)
                        fixed.append(attr)
                item["attributes"] = fixed
            if "subdomains" in item and isinstance(item["subdomains"], list):
                subs = []
                for sub in item["subdomains"]:
                    if isinstance(sub, str):
                        subs.append({"name": sub, "status": STATUS_SUGGESTED})
                    elif isinstance(sub, dict) and sub.get("name"):
                        sub = dict(sub)
                        sub.setdefault("status", STATUS_SUGGESTED)
                        subs.append(sub)
                item["subdomains"] = subs
            rows.append(item)
        return _unique_by_name(rows) if key != "openQuestions" and key != "relationships" else rows

    return {
        "objectives": as_items("objectives"),
        "capabilities": as_items("capabilities"),
        "domains": as_items("domains"),
        "entities": as_items("entities"),
        "relationships": as_items("relationships"),
        "businessRules": as_items("businessRules"),
        "lifecycle": as_items("lifecycle"),
        "assumptions": as_items("assumptions"),
        "openQuestions": as_items("openQuestions"),
        "source": source,
    }


def analyse_business_problem(
    problem: str,
    *,
    use_ollama: bool = True,
    expected_outcome: str = "",
    business_domain: str = "",
    additional_context: str = "",
    document_text: str = "",
) -> dict[str, Any]:
    """
    Run Stage 2 analysis. Returns normalised draft sections + meta.
    Never treats suggestions as confirmed facts.
    """
    meta = {
        "source": "heuristic",
        "model": None,
        "disclaimer": AI_DISCLAIMER,
        "analysed_at": _now(),
        "error": "",
    }
    payload: dict[str, Any] | None = None
    combined = problem or ""
    if additional_context.strip():
        combined = f"{combined}\n\nAdditional context:\n{additional_context}"
    if document_text.strip():
        combined = f"{combined}\n\nSupporting documents:\n{document_text}"

    if use_ollama:
        info = check_ollama()
        if info.get("available"):
            model = info.get("model") or OLLAMA_MODEL
            user = (
                f"Business domain (optional): {business_domain or 'unspecified'}\n"
                f"Expected outcome (optional): {expected_outcome or 'unspecified'}\n"
                f"Additional context (optional):\n{additional_context or 'none'}\n"
                f"Business problem and supporting notes:\n{combined}\n"
                "Mark inferences clearly. Do not invent confirmed business facts."
            )
            try:
                raw = _ollama_json(ANALYSIS_SYSTEM, user, model)
                payload = _normalise_analysis_payload(raw, "ollama")
                meta["source"] = "ollama"
                meta["model"] = model
            except (requests.RequestException, json.JSONDecodeError, ValueError, TypeError) as err:
                meta["error"] = f"Ollama analysis failed ({err}); used heuristic fallback."

    if payload is None:
        payload = heuristic_analyse(combined)
        meta["source"] = "heuristic"
        if not meta.get("error") and use_ollama:
            meta["error"] = "Ollama unavailable; used heuristic fallback."

    payload["meta"] = meta
    payload["collectionSuggestions"] = dynamic_collection_suggestions(combined)
    return payload


def analyse_project(project: dict[str, Any], *, use_ollama: bool = True) -> dict[str, Any]:
    """Analyse using the project's problem, context and document excerpts."""
    proj = project.get("project") or {}
    doc_bits = []
    for doc in project.get("documents") or []:
        if doc.get("excerpt"):
            doc_bits.append(f"{doc.get('name')}:\n{doc.get('excerpt')}")
    return analyse_business_problem(
        proj.get("businessProblem") or "",
        use_ollama=use_ollama,
        expected_outcome=proj.get("expectedOutcome") or "",
        business_domain=proj.get("businessDomain") or "",
        additional_context=proj.get("additionalContext") or "",
        document_text="\n\n".join(doc_bits),
    )


def apply_analysis(project: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    """Merge analysis into project (replaces draft suggestions; keeps conversation & answers)."""
    project = copy.deepcopy(project)
    analysis = copy.deepcopy(analysis)
    meta = analysis.pop("meta", {})
    # Preserve previously answered / skipped questions by id/text
    prior_answers = {
        (q.get("question") or "").strip().lower(): q
        for q in project.get("openQuestions") or []
        if q.get("status") in ("answered", "skipped") or q.get("answer")
    }

    project["objectives"] = analysis.get("objectives") or []
    project["capabilities"] = analysis.get("capabilities") or []
    project["domains"] = analysis.get("domains") or []
    project["entities"] = analysis.get("entities") or []
    project["relationships"] = analysis.get("relationships") or []
    project["businessRules"] = analysis.get("businessRules") or []
    project["lifecycle"] = analysis.get("lifecycle") or []
    project["assumptions"] = analysis.get("assumptions") or []
    project["collectionSuggestions"] = analysis.get("collectionSuggestions") or dynamic_collection_suggestions(
        (project.get("project") or {}).get("businessProblem") or ""
    )
    existing_q = analysis.get("openQuestions") or []
    project["openQuestions"] = existing_q
    project["analysis_meta"] = {
        "source": meta.get("source"),
        "model": meta.get("model"),
        "disclaimer": AI_DISCLAIMER,
        "analysed_at": meta.get("analysed_at") or _now(),
        "error": meta.get("error") or "",
    }
    project["lifecycle_status"] = LIFE_UNDER_REVIEW
    project["conversation"].append(
        {
            "role": "assistant",
            "at": _now(),
            "text": (
                f"I analysed the available information using {meta.get('source', 'AI')}. "
                "These are initial AI suggestions based on your description. Please review them. "
                "You can accept, edit or reject them. The application will use your feedback "
                f"to improve the business model. {AI_DISCLAIMER}"
            ),
        }
    )
    _record_change(project, "analysed", f"Analysis via {meta.get('source')}")
    project = refresh_gap_analysis(project)
    # Restore answered questions so we do not re-ask
    for q in project.get("openQuestions") or []:
        key = (q.get("question") or "").strip().lower()
        prior = prior_answers.get(key)
        if prior:
            q["status"] = prior.get("status")
            q["answer"] = prior.get("answer")
            q["unknown"] = prior.get("unknown", False)
    checklist = project.setdefault("upload_checklist", {})
    checklist["key_concepts_identified"] = bool(project.get("entities") or project.get("domains"))
    checklist["missing_information_identified"] = bool(project.get("gapAnalysis") or project.get("openQuestions"))
    checklist["business_problem_identified"] = bool(
        (project.get("project") or {}).get("businessProblem")
    )
    checklist["user_review_pending"] = True
    project["inputAssessment"] = build_input_assessment(project)
    return project


# ---------------------------------------------------------------------------
# Gap analysis + questions
# ---------------------------------------------------------------------------


def _entity_names(project: dict[str, Any]) -> set[str]:
    return {
        (e.get("name") or "").strip()
        for e in project.get("entities") or []
        if e.get("status") != STATUS_REJECTED
    }


def refresh_gap_analysis(project: dict[str, Any]) -> dict[str, Any]:
    """Stage 3 — identify missing information and prioritised questions."""
    project = copy.deepcopy(project)
    gaps: list[dict[str, Any]] = []
    questions: list[dict[str, Any]] = list(project.get("openQuestions") or [])
    asked = {(q.get("question") or "").strip().lower() for q in questions}

    def add_gap(area: str, identified: str, missing: str) -> None:
        gaps.append({"area": area, "identified": identified, "missing": missing})

    def add_q(
        question: str,
        why: str,
        concept: str,
        priority: str = "High",
        mandatory: bool = True,
        example: str = "",
        suggested_answers: list[str] | None = None,
    ) -> None:
        key = question.strip().lower()
        if not key or key in asked:
            return
        asked.add(key)
        questions.append(
            {
                "id": _new_id("q"),
                "question": question.strip(),
                "why": why,
                "concept": concept,
                "priority": priority if priority in PRIORITIES else "Medium",
                "mandatory": mandatory,
                "example": example
                or "Describe the current business practice in one or two sentences.",
                "suggested_answers": suggested_answers or [],
                "status": STATUS_OPEN,
                "answer": None,
                "ai_generated": True,
                "disclaimer": AI_DISCLAIMER,
            }
        )

    problem = (project.get("project") or {}).get("businessProblem") or ""
    objectives = [o for o in project.get("objectives") or [] if o.get("status") != STATUS_REJECTED]
    domains = [d for d in project.get("domains") or [] if d.get("status") != STATUS_REJECTED]
    entities = [e for e in project.get("entities") or [] if e.get("status") != STATUS_REJECTED]
    relationships = [
        r for r in project.get("relationships") or [] if r.get("status") != STATUS_REJECTED
    ]
    rules = [r for r in project.get("businessRules") or [] if r.get("status") != STATUS_REJECTED]
    lifecycle = [l for l in project.get("lifecycle") or [] if l.get("status") != STATUS_REJECTED]

    obj_names = ", ".join(o.get("name", "") for o in objectives) or "(none confirmed)"
    add_gap("Business objective", obj_names, "Success measures / KPIs")
    if not any("success" in (o.get("definition") or "").lower() for o in objectives):
        add_q(
            "How will you measure success for this initiative (KPIs or success measures)?",
            "Needed to validate that the ontology supports measurable outcomes.",
            "Business objective",
            "High",
            True,
        )

    dom_names = ", ".join(d.get("name", "") for d in domains) or "(none)"
    owners = [d for d in domains if d.get("ownership")]
    add_gap("Domain", dom_names, "Domain ownership" if not owners else "Ownership partially known")
    if domains and not owners:
        add_q(
            "Who owns the primary business domain for this problem?",
            "Domain ownership clarifies stewardship and change authority.",
            "Domain ownership",
            "Medium",
            False,
        )

    ent_names = ", ".join(e.get("name", "") for e in entities) or "(none)"
    missing_defs = [e.get("name") for e in entities if not (e.get("definition") or "").strip()]
    add_gap(
        "Entities",
        ent_names,
        "Entity definitions" if missing_defs else "Definitions present (still unconfirmed)",
    )
    for name in missing_defs[:3]:
        add_q(
            f"Please define what you mean by '{name}' in this business context.",
            "Entity definitions prevent ambiguous ontology classes.",
            name,
            "High",
            True,
        )

    # Attributes
    thin_attrs = []
    for e in entities:
        attrs = e.get("attributes") or []
        confirmed_or_suggested = [a for a in attrs if a.get("status") != STATUS_REJECTED]
        if e.get("name") == "Vehicle" and not any(
            (a.get("name") or "").upper() == "VIN" for a in confirmed_or_suggested
        ):
            thin_attrs.append("Vehicle identity (e.g. VIN)")
        if not confirmed_or_suggested:
            thin_attrs.append(f"Attributes for {e.get('name')}")
    add_gap(
        "Attributes",
        "Partial attribute suggestions" if any(e.get("attributes") for e in entities) else "(few)",
        ", ".join(thin_attrs) if thin_attrs else "Required attributes to confirm",
    )
    if any("VIN" in t for t in thin_attrs) or (
        "Vehicle" in _entity_names(project) and "vin" not in problem.lower()
    ):
        add_q(
            "Is VIN the unique business identifier for a Vehicle, or do you use another identifier?",
            "Identity attributes are required for inventory tracking across locations.",
            "Vehicle identity",
            "High",
            True,
            example="Yes — VIN is unique across plants, compounds, ports and retailers.",
            suggested_answers=[
                "Yes, VIN is the unique identifier throughout the journey.",
                "No — we use an internal stock number in addition to VIN.",
                "VIN is used at plants; retailers use a different local ID.",
            ],
        )

    rel_txt = ", ".join(
        f"{r.get('source')}-{r.get('relationship')}-{r.get('target')}" for r in relationships
    ) or "(none)"
    missing_card = [r for r in relationships if not r.get("cardinality")]
    add_gap(
        "Relationships",
        rel_txt,
        "Relationship cardinality" if missing_card else "Cardinality present (unconfirmed)",
    )
    if "Market" in _entity_names(project) and "Vehicle" in _entity_names(project):
        add_q(
            "Can one vehicle be allocated to multiple markets during its lifecycle?",
            "Cardinality drives whether allocation history and multi-market links are required.",
            "Vehicle Allocation",
            "High",
            True,
            example="Yes — a vehicle can be redirected to another market before delivery.",
            suggested_answers=[
                "Yes, it can be redirected to another market.",
                "No — once allocated, the market does not change.",
                "Only with planner approval.",
            ],
        )

    life_txt = ", ".join(l.get("name", "") for l in lifecycle) or "(none)"
    add_gap("Lifecycle", life_txt, "Complete lifecycle states")
    if lifecycle:
        add_q(
            "Are the suggested vehicle lifecycle stages complete for your business, or are stages missing?",
            "Incomplete lifecycles lead to invalid state transitions in the ontology.",
            "Lifecycle",
            "Medium",
            False,
        )
    elif "Vehicle" in _entity_names(project):
        add_q(
            "What are the main lifecycle stages of a vehicle from manufacture to retailer?",
            "Lifecycle modelling needs explicit business states.",
            "Lifecycle",
            "High",
            True,
        )

    rule_txt = ", ".join(r.get("name", "") for r in rules) or "(none)"
    add_gap("Business rules", rule_txt, "Allocation rules / inventory optimisation rules")
    if "allocat" in problem.lower() or "optim" in problem.lower():
        add_q(
            "What business rules govern vehicle allocation to markets?",
            "Rules become constraints and SHACL-style validations later.",
            "Allocation rules",
            "High",
            True,
        )

    add_gap("Data", "Historical data likely needed", "Source systems and availability")
    add_q(
        "Which source systems hold current vehicle location and inventory data?",
        "Data requirements drive mapping and graph materialisation later.",
        "Source systems",
        "High",
        True,
    )

    # Sort questions: High first, then mandatory
    priority_rank = {"High": 0, "Medium": 1, "Low": 2}

    def sort_key(q: dict[str, Any]) -> tuple:
        return (
            0 if q.get("status") == STATUS_OPEN else 1,
            priority_rank.get(q.get("priority"), 9),
            0 if q.get("mandatory") else 1,
            q.get("id") or "",
        )

    questions.sort(key=sort_key)
    project["gapAnalysis"] = gaps
    project["openQuestions"] = questions
    return project


def next_open_questions(project: dict[str, Any], limit: int = 3) -> list[dict[str, Any]]:
    open_qs = [q for q in project.get("openQuestions") or [] if q.get("status") == STATUS_OPEN]
    return open_qs[:limit]


def answer_question(
    project: dict[str, Any],
    question_id: str,
    *,
    answer: str | None = None,
    mark_unknown: bool = False,
    skip: bool = False,
) -> dict[str, Any]:
    """Apply a user response to one discovery question and update the model lightly."""
    project = copy.deepcopy(project)
    target = None
    for q in project.get("openQuestions") or []:
        if q.get("id") == question_id:
            target = q
            break
    if not target:
        raise KeyError(f"Question not found: {question_id}")

    if skip:
        target["status"] = "skipped"
        target["answer"] = None
        note = f"Skipped: {target.get('question')}"
        project["conversation"].append({"role": "user", "at": _now(), "text": note})
        _record_change(project, "question_skipped", note)
        return project

    if mark_unknown:
        # Remain open — do not block discovery
        target["status"] = STATUS_OPEN
        target["answer"] = None
        target["unknown"] = True
        note = f"Unknown for now: {target.get('question')}"
        project["conversation"].append({"role": "user", "at": _now(), "text": note})
        project["conversation"].append(
            {
                "role": "assistant",
                "at": _now(),
                "text": (
                    "Understood — I will keep this as an open question and continue with other topics."
                ),
            }
        )
        _record_change(project, "question_unknown", note)
        return project

    answer = (answer or "").strip()
    target["answer"] = answer
    target["status"] = "answered"
    target["unknown"] = False
    project["conversation"].append(
        {"role": "user", "at": _now(), "text": f"Q: {target.get('question')}\nA: {answer}"}
    )
    project = _update_model_from_answer(project, target, answer)
    _record_change(project, "question_answered", target.get("question", ""))
    return project


def _update_model_from_answer(
    project: dict[str, Any], question: dict[str, Any], answer: str
) -> dict[str, Any]:
    """Lightweight BA updates from answers — never auto-confirm without clear intent."""
    text = answer.lower()
    concept = (question.get("concept") or "").lower()
    qtext = (question.get("question") or "").lower()

    # Multi-market allocation
    if "multiple markets" in qtext or "allocated to multiple" in qtext:
        if any(w in text for w in ("yes", "can", "redirect", "multiple")):
            # Suggest allocation history concept
            names = _entity_names(project)
            if "VehicleAllocation" not in names:
                project.setdefault("entities", []).append(
                    _item(
                        "VehicleAllocation",
                        definition=(
                            "Suggested concept to record vehicle-to-market allocation over time, "
                            "including redirects. AI-generated — please review."
                        ),
                        attributes=[
                            {
                                "name": "allocatedAt",
                                "type": "datetime",
                                "required": True,
                                "status": STATUS_SUGGESTED,
                                "ai_generated": True,
                                "disclaimer": AI_DISCLAIMER,
                            }
                        ],
                        domain="Inventory",
                    )
                )
            project.setdefault("relationships", []).append(
                _item(
                    "hasAllocation",
                    definition="Vehicle has one or more market allocations over time.",
                    source="Vehicle",
                    relationship="hasAllocation",
                    target="VehicleAllocation",
                    cardinality="1..*",
                )
            )
            project["conversation"].append(
                {
                    "role": "assistant",
                    "at": _now(),
                    "text": (
                        "Based on this, I suggest introducing a Vehicle Allocation concept and "
                        "maintaining allocation history. Please review this suggestion. "
                        f"({AI_DISCLAIMER})"
                    ),
                    "suggestion_ids": [
                        e.get("id")
                        for e in project.get("entities") or []
                        if e.get("name") == "VehicleAllocation"
                    ],
                }
            )
        elif any(w in text for w in ("no", "single", "one market only")):
            for rel in project.get("relationships") or []:
                if rel.get("source") == "Vehicle" and rel.get("target") == "Market":
                    rel["cardinality"] = "0..1"
            project["conversation"].append(
                {
                    "role": "assistant",
                    "at": _now(),
                    "text": "Noted — I will model market allocation as at most one active market unless you change this later.",
                }
            )

    # VIN identity
    if "vin" in qtext or "identifier" in concept:
        for ent in project.get("entities") or []:
            if ent.get("name") == "Vehicle":
                attrs = ent.setdefault("attributes", [])
                if "vin" in text and "no" not in text[:10]:
                    if not any((a.get("name") or "").upper() == "VIN" for a in attrs):
                        attrs.append(
                            {
                                "name": "VIN",
                                "type": "string",
                                "required": True,
                                "status": STATUS_CONFIRMED,
                                "ai_generated": False,
                                "disclaimer": "",
                            }
                        )
                    else:
                        for a in attrs:
                            if (a.get("name") or "").upper() == "VIN":
                                a["status"] = STATUS_CONFIRMED
                                a["required"] = True
                                a["ai_generated"] = False
                project["conversation"].append(
                    {
                        "role": "assistant",
                        "at": _now(),
                        "text": "Updated Vehicle identity attributes from your answer. Please confirm other attributes.",
                    }
                )
                break

    # Success measures → objective annotation
    if "success" in qtext or "kpi" in qtext:
        project.setdefault("objectives", []).append(
            _item(
                "Success measures (user-provided)",
                definition=answer,
                status=STATUS_CONFIRMED,
            )
        )
        # Fix provenance for confirmed user content
        project["objectives"][-1]["ai_generated"] = False
        project["objectives"][-1]["provenance"] = "user"
        project["objectives"][-1]["disclaimer"] = ""
        project["conversation"].append(
            {
                "role": "assistant",
                "at": _now(),
                "text": "I captured your success measures as a confirmed objective statement.",
            }
        )

    # Source systems → assumption / data requirement
    if "source system" in qtext:
        project.setdefault("assumptions", []).append(
            {
                **_item("Source systems (user-provided)", definition=answer, status=STATUS_CONFIRMED),
                "ai_generated": False,
                "provenance": "user",
                "disclaimer": "",
            }
        )
        project["conversation"].append(
            {
                "role": "assistant",
                "at": _now(),
                "text": "Recorded source systems for later mapping. This remains editable.",
            }
        )

    # Domain ownership
    if "own" in qtext and "domain" in qtext:
        for d in project.get("domains") or []:
            if d.get("status") != STATUS_REJECTED and not d.get("ownership"):
                d["ownership"] = answer
                break
        project["conversation"].append(
            {
                "role": "assistant",
                "at": _now(),
                "text": "Updated domain ownership from your answer.",
            }
        )

    # Generic free-text note on matching concept entity
    for ent in project.get("entities") or []:
        if ent.get("name") and ent["name"].lower() in concept and "define" in qtext:
            ent["definition"] = answer
            ent["status"] = STATUS_CONFIRMED
            ent["ai_generated"] = False
            ent["disclaimer"] = ""
            project["conversation"].append(
                {
                    "role": "assistant",
                    "at": _now(),
                    "text": f"Updated the definition of {ent['name']} from your answer.",
                }
            )
            break

    return project


def add_user_note(project: dict[str, Any], text: str) -> dict[str, Any]:
    project = copy.deepcopy(project)
    text = text.strip()
    if not text:
        return project
    project["conversation"].append({"role": "user", "at": _now(), "text": text})
    # Detect "also need X" entity additions
    match = re.search(
        r"(?:also|add|need|include)\s+(?:a\s+|an\s+|the\s+)?([A-Z][A-Za-z0-9]+)",
        text,
    )
    if not match:
        match = re.search(r"\b([A-Z][a-zA-Z]{2,})\b", text)
    lowered = text.lower()
    for needle, name, definition in _ENTITY_HINTS:
        if needle in lowered and name not in _entity_names(project):
            if name.lower() in lowered or needle in lowered:
                project.setdefault("entities", []).append(
                    _item(name, definition=definition, status=STATUS_CONFIRMED)
                )
                project["entities"][-1]["ai_generated"] = False
                project["entities"][-1]["provenance"] = "user"
                project["entities"][-1]["disclaimer"] = ""
                project["conversation"].append(
                    {
                        "role": "assistant",
                        "at": _now(),
                        "text": f"I have added {name}. Does this look correct?",
                    }
                )
                _record_change(project, "entity_added_by_user", name)
                project = refresh_gap_analysis(project)
                return project

    project["conversation"].append(
        {
            "role": "assistant",
            "at": _now(),
            "text": "Thanks — I noted that information. You can also accept/edit suggestions in the review panels.",
        }
    )
    _record_change(project, "user_note", text[:200])
    return project


# ---------------------------------------------------------------------------
# Accept / edit / reject
# ---------------------------------------------------------------------------


def _find_collection(project: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    mapping = {
        "domain": "domains",
        "entity": "entities",
        "relationship": "relationships",
        "rule": "businessRules",
        "lifecycle": "lifecycle",
        "objective": "objectives",
        "capability": "capabilities",
        "assumption": "assumptions",
    }
    key = mapping.get(kind)
    if not key:
        raise KeyError(f"Unknown kind: {kind}")
    return project.setdefault(key, [])


def set_item_status(
    project: dict[str, Any],
    kind: str,
    item_id: str,
    status: str,
) -> dict[str, Any]:
    project = copy.deepcopy(project)
    if status not in (STATUS_SUGGESTED, STATUS_CONFIRMED, STATUS_REJECTED, STATUS_OPEN):
        raise ValueError(f"Invalid status: {status}")
    for item in _find_collection(project, kind):
        if item.get("id") == item_id:
            item["status"] = status
            if status == STATUS_CONFIRMED:
                item["ai_generated"] = False
                item["disclaimer"] = ""
                item["provenance"] = item.get("provenance") or "user"
            _record_change(project, f"{kind}_{status}", item.get("name", item_id))
            project["conversation"].append(
                {
                    "role": "assistant",
                    "at": _now(),
                    "text": f"Marked {kind} '{item.get('name')}' as {status}.",
                }
            )
            return project
    raise KeyError(f"{kind} not found: {item_id}")


def edit_item(
    project: dict[str, Any],
    kind: str,
    item_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    project = copy.deepcopy(project)
    allowed = {
        "name",
        "definition",
        "domain",
        "ownership",
        "source",
        "target",
        "relationship",
        "cardinality",
        "entity",
        "stages",
        "events",
        "subdomains",
        "attributes",
        "rationale",
    }
    for item in _find_collection(project, kind):
        if item.get("id") == item_id:
            for key, value in updates.items():
                if key in allowed:
                    item[key] = value
            item["status"] = STATUS_CONFIRMED
            item["ai_generated"] = False
            item["disclaimer"] = ""
            item["provenance"] = "user_edit"
            _record_change(project, f"{kind}_edited", item.get("name", item_id))
            return project
    raise KeyError(f"{kind} not found: {item_id}")


def move_entity_domain(project: dict[str, Any], entity_id: str, domain_name: str) -> dict[str, Any]:
    return edit_item(project, "entity", entity_id, {"domain": domain_name})


def merge_domains(project: dict[str, Any], keep_id: str, drop_id: str) -> dict[str, Any]:
    project = copy.deepcopy(project)
    keep = drop = None
    for d in project.get("domains") or []:
        if d.get("id") == keep_id:
            keep = d
        if d.get("id") == drop_id:
            drop = d
    if not keep or not drop:
        raise KeyError("Domain id not found for merge")
    # Move entities
    for ent in project.get("entities") or []:
        if ent.get("domain") == drop.get("name"):
            ent["domain"] = keep.get("name")
    drop["status"] = STATUS_REJECTED
    keep["status"] = STATUS_CONFIRMED
    _record_change(project, "domains_merged", f"{drop.get('name')} → {keep.get('name')}")
    return project


def rename_domain(project: dict[str, Any], domain_id: str, new_name: str) -> dict[str, Any]:
    project = copy.deepcopy(project)
    new_name = new_name.strip()
    for d in project.get("domains") or []:
        if d.get("id") == domain_id:
            old = d.get("name")
            d["name"] = new_name
            d["status"] = STATUS_CONFIRMED
            d["ai_generated"] = False
            for ent in project.get("entities") or []:
                if ent.get("domain") == old:
                    ent["domain"] = new_name
            _record_change(project, "domain_renamed", f"{old} → {new_name}")
            return project
    raise KeyError(domain_id)


# ---------------------------------------------------------------------------
# Business / technical validation
# ---------------------------------------------------------------------------


def validate_business_model(project: dict[str, Any]) -> dict[str, Any]:
    """
    Stage 9-style checks on the draft (before or after OWL).
    Separates technical errors, business warnings, and unresolved questions.
    """
    technical: list[str] = []
    warnings: list[str] = []
    unresolved: list[str] = []

    schema = validate_draft_schema(project)
    technical.extend(schema["errors"])

    entities = [e for e in project.get("entities") or [] if e.get("status") != STATUS_REJECTED]
    relationships = [
        r for r in project.get("relationships") or [] if r.get("status") != STATUS_REJECTED
    ]
    domains = [d for d in project.get("domains") or [] if d.get("status") != STATUS_REJECTED]

    # Duplicate entities
    seen: dict[str, int] = {}
    for e in entities:
        key = (e.get("name") or "").lower()
        seen[key] = seen.get(key, 0) + 1
    for name, count in seen.items():
        if name and count > 1:
            technical.append(f"Duplicate entity: {name}")

    names = {(e.get("name") or "") for e in entities}
    for e in entities:
        if not (e.get("definition") or "").strip():
            warnings.append(f"Missing definition for entity '{e.get('name')}'")
        if not e.get("domain"):
            warnings.append(f"Entity '{e.get('name')}' has no domain assignment")
        attrs = e.get("attributes") or []
        for attr in attrs:
            if attr.get("status") == STATUS_REJECTED:
                continue
            if not attr.get("name"):
                technical.append(f"Entity '{e.get('name')}' has an attribute without a name")
            if not attr.get("type"):
                warnings.append(
                    f"Attribute '{attr.get('name')}' on '{e.get('name')}' missing data type"
                )

    for r in relationships:
        src, tgt = r.get("source"), r.get("target")
        if src not in names:
            technical.append(f"Relationship '{r.get('relationship')}' has undefined source '{src}'")
        if tgt not in names:
            technical.append(f"Relationship '{r.get('relationship')}' has undefined target '{tgt}'")
        if not r.get("relationship"):
            technical.append("Relationship missing predicate name")

    # Orphans: entities with no relationships and no attributes
    related = set()
    for r in relationships:
        related.add(r.get("source"))
        related.add(r.get("target"))
    for e in entities:
        if e.get("name") not in related and not (e.get("attributes") or []):
            warnings.append(f"Orphan entity '{e.get('name')}' (no relationships or attributes)")

    if not domains:
        warnings.append("No domains defined")

    for q in project.get("openQuestions") or []:
        if q.get("status") == STATUS_OPEN:
            unresolved.append(q.get("question") or q.get("id"))

    for a in project.get("assumptions") or []:
        if a.get("status") == STATUS_SUGGESTED:
            warnings.append(f"Unconfirmed assumption: {a.get('name')}")

    # Conflicting definitions (same name different defs across rejected/suggested — soft)
    for life in project.get("lifecycle") or []:
        if life.get("status") == STATUS_REJECTED:
            continue
        stages = life.get("stages") or []
        if len(stages) != len(set(stages)):
            technical.append(f"Lifecycle '{life.get('name')}' has duplicate stages")

    confirmed_entities = [e for e in entities if e.get("status") == STATUS_CONFIRMED]
    report = {
        "ok_technical": not technical,
        "ok_for_publish": not technical and not unresolved and bool(confirmed_entities),
        "technical_errors": technical,
        "business_warnings": warnings,
        "unresolved_questions": unresolved,
        "counts": {
            "entities": len(entities),
            "confirmed_entities": len(confirmed_entities),
            "relationships": len(relationships),
            "domains": len(domains),
            "open_questions": len(unresolved),
        },
        "generated_at": _now(),
        "note": (
            "Technical validation passing does not mean the ontology is business-approved."
        ),
    }
    return report


# ---------------------------------------------------------------------------
# Ontology generation (reuse graph_engine)
# ---------------------------------------------------------------------------


def commit_to_ontology(
    project: dict[str, Any],
    *,
    only_confirmed: bool = True,
    ontology_filename: str | None = None,
) -> dict[str, Any]:
    """
    Stage 8 — generate OWL classes/properties from the approved business model
    using the existing graph_engine (no second ontology engine).
    """
    project = copy.deepcopy(project)
    schema = validate_draft_schema(project)
    if not schema["ok"]:
        raise ValueError("Draft schema invalid: " + "; ".join(schema["errors"]))

    report = validate_business_model(project)
    if report["technical_errors"]:
        raise ValueError("Cannot commit with technical errors: " + "; ".join(report["technical_errors"]))

    def include(item: dict[str, Any]) -> bool:
        if item.get("status") == STATUS_REJECTED:
            return False
        if only_confirmed:
            return item.get("status") == STATUS_CONFIRMED
        return item.get("status") in (STATUS_CONFIRMED, STATUS_SUGGESTED)

    entities = [e for e in project.get("entities") or [] if include(e)]
    relationships = [r for r in project.get("relationships") or [] if include(r)]
    if not entities:
        raise ValueError("No confirmed entities to commit. Confirm entities before generating OWL.")

    ONTOLOGY_DIR.mkdir(parents=True, exist_ok=True)
    fname = ontology_filename or f"{_slug(project['id'])}_v{project.get('version', 1)}.ttl"
    path = ONTOLOGY_DIR / fname

    graph = ge.create_empty_ontology()
    problem = (project.get("project") or {}).get("businessProblem") or ""
    graph.set(
        (
            ge.OO[""],
            RDFS.label,
            Literal((project.get("project") or {}).get("name") or "Discovery Ontology"),
        )
    )
    graph.set(
        (
            ge.OO[""],
            RDFS.comment,
            Literal(
                f"Generated from discovery project {project.get('id')}. Problem: {problem[:400]}"
            ),
        )
    )

    used_props: set[str] = set()
    for ent in entities:
        comment = ent.get("definition") or ""
        if ent.get("domain"):
            comment = f"[Domain: {ent['domain']}] {comment}".strip()
        comment = f"{comment} | source={ent.get('provenance', 'discovery')}".strip(" |")
        safe_class = re.sub(r"[^A-Za-z0-9_]", "", ent["name"]) or "Entity"
        ge.add_class(graph, safe_class, description=comment)
        for attr in ent.get("attributes") or []:
            if attr.get("status") == STATUS_REJECTED:
                continue
            if only_confirmed and attr.get("status") != STATUS_CONFIRMED:
                continue
            dtype = (attr.get("type") or "string").lower()
            xsd = {
                "string": "string",
                "integer": "integer",
                "int": "integer",
                "float": "decimal",
                "decimal": "decimal",
                "boolean": "boolean",
                "date": "date",
                "datetime": "dateTime",
            }.get(dtype, "string")
            raw_attr = re.sub(r"[^A-Za-z0-9_]", "", attr["name"]) or "attribute"
            prop_name = raw_attr
            if prop_name in used_props:
                prop_name = f"{safe_class}_{raw_attr}"
            used_props.add(prop_name)
            ge.add_datatype_property(
                graph,
                prop_name,
                domain=safe_class,
                datatype=xsd,
                description=attr.get("note")
                or f"From discovery ({attr.get('provenance', 'ai')})",
                mandatory=bool(attr.get("required")),
            )

    class_map = {
        e["name"]: re.sub(r"[^A-Za-z0-9_]", "", e["name"]) or "Entity" for e in entities
    }
    for rel in relationships:
        src = class_map.get(rel.get("source") or "")
        tgt = class_map.get(rel.get("target") or "")
        if not src or not tgt:
            continue
        raw = re.sub(r"[^A-Za-z0-9_]", "", rel.get("relationship") or rel.get("name") or "relatedTo")
        prop_name = f"{src}_{raw}_{tgt}"
        if prop_name in used_props:
            continue
        used_props.add(prop_name)
        ge.add_object_property(
            graph,
            prop_name,
            domain=src,
            range_=tgt,
            description=(
                f"{rel.get('definition') or ''} "
                f"(business relation: {rel.get('relationship') or rel.get('name')}; "
                f"cardinality: {rel.get('cardinality') or 'unspecified'})"
            ).strip(),
        )

    for dom in project.get("domains") or []:
        if not include(dom):
            continue
        dname = re.sub(r"[^A-Za-z0-9_]", "", dom["name"]) or "Domain"
        ge.add_class(
            graph,
            f"Domain_{dname}",
            description=(
                f"Business domain: {dom.get('definition') or ''} "
                f"Ownership: {dom.get('ownership') or 'unspecified'}. "
                f"Rationale: {dom.get('rationale') or ''}"
            ),
        )

    ge.save_ontology(graph, path)
    project["committed_ontology_path"] = str(path)
    project["validation_report"] = report
    project["lifecycle_status"] = LIFE_APPROVED
    project["approval"] = {
        "at": _now(),
        "version": project.get("version"),
        "ontology_path": str(path),
        "note": "Committed confirmed concepts via graph_engine",
    }
    _record_change(project, "ontology_committed", str(path))
    project["conversation"].append(
        {
            "role": "assistant",
            "at": _now(),
            "text": (
                f"Generated OWL ontology at {path.name} from confirmed concepts. "
                "Open Ontology Studio to inspect. Technical validation does not replace business approval."
            ),
        }
    )
    return project


def publish_project(project: dict[str, Any]) -> dict[str, Any]:
    project = copy.deepcopy(project)
    if not project.get("committed_ontology_path"):
        raise ValueError("Commit ontology before publishing.")
    project["lifecycle_status"] = LIFE_PUBLISHED
    _record_change(project, "published", project["committed_ontology_path"])
    return project


def bump_version(project: dict[str, Any], reason: str) -> dict[str, Any]:
    """Create a new editable version snapshot when the business model changes."""
    project = copy.deepcopy(project)
    snapshot = {
        "version": project.get("version", 1),
        "at": _now(),
        "reason": reason,
        "lifecycle_status": project.get("lifecycle_status"),
        "model": intermediate_business_model(project),
    }
    project.setdefault("versions", []).append(snapshot)
    project["version"] = int(project.get("version") or 1) + 1
    project["lifecycle_status"] = LIFE_DRAFT
    project["committed_ontology_path"] = None
    project["approval"] = None
    _record_change(project, "version_bumped", reason)
    return project


def review_summary(project: dict[str, Any]) -> dict[str, Any]:
    """Stage 6 review aggregates + outstanding work (no fake % complete)."""

    def tally(items: list[dict[str, Any]]) -> dict[str, int]:
        counts = {
            STATUS_SUGGESTED: 0,
            STATUS_CONFIRMED: 0,
            STATUS_REJECTED: 0,
            STATUS_OPEN: 0,
            "other": 0,
        }
        for item in items:
            st = item.get("status")
            if st in counts:
                counts[st] += 1
            else:
                counts["other"] += 1
        return counts

    open_qs = [q for q in project.get("openQuestions") or [] if q.get("status") == STATUS_OPEN]
    return {
        "project": project.get("project"),
        "lifecycle_status": project.get("lifecycle_status"),
        "version": project.get("version"),
        "objectives": project.get("objectives") or [],
        "capabilities": project.get("capabilities") or [],
        "domains": project.get("domains") or [],
        "entities": project.get("entities") or [],
        "relationships": project.get("relationships") or [],
        "lifecycle": project.get("lifecycle") or [],
        "businessRules": project.get("businessRules") or [],
        "openQuestions": open_qs,
        "assumptions": project.get("assumptions") or [],
        "gapAnalysis": project.get("gapAnalysis") or [],
        "status_counts": {
            "domains": tally(project.get("domains") or []),
            "entities": tally(project.get("entities") or []),
            "relationships": tally(project.get("relationships") or []),
        },
        "outstanding": {
            "open_questions": len(open_qs),
            "suggested_entities": tally(project.get("entities") or []).get(STATUS_SUGGESTED, 0),
            "suggested_domains": tally(project.get("domains") or []).get(STATUS_SUGGESTED, 0),
        },
        "disclaimer": AI_DISCLAIMER,
    }
