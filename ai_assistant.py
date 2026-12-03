"""
AI Knowledge Assistant — Milestone 7.

Answers natural-language questions using SPARQL against the Knowledge Graph.
Ollama is optional and may only rephrase facts returned by SPARQL — never invent them.
"""

from __future__ import annotations

import json
import re
from typing import Any

import requests

import graph_builder as gb
from config import OLLAMA_MODEL, OLLAMA_URL, ONTOLOGY_NS, RESOURCE_NS


def check_ollama(timeout: float = 1.5) -> dict[str, Any]:
    """Return Ollama availability and installed model names."""
    info: dict[str, Any] = {
        "available": False,
        "url": OLLAMA_URL,
        "model": OLLAMA_MODEL,
        "models": [],
        "error": "",
    }
    try:
        response = requests.get(f"{OLLAMA_URL.rstrip('/')}/api/tags", timeout=timeout)
        response.raise_for_status()
        models = [m.get("name", "") for m in response.json().get("models", [])]
        info["models"] = models
        info["available"] = True
        # Prefer configured model if present; otherwise first local chat-ish model
        if OLLAMA_MODEL not in models and models:
            info["model"] = models[0]
    except requests.RequestException as err:
        info["error"] = str(err)
    return info


def _local(uri: str) -> str:
    text = str(uri or "")
    if "#" in text:
        return text.rsplit("#", 1)[-1]
    return text.rstrip("/").rsplit("/", 1)[-1] if text else ""


def _extract_case_id(question: str) -> str | None:
    match = re.search(r"\bEOL[-_]?\d{4}[-_]?\d+\b", question, flags=re.I)
    return match.group(0).upper().replace("_", "-") if match else None


def _extract_battery_id(question: str) -> str | None:
    match = re.search(r"\bBAT[-_][A-Z]{0,4}[-_]?\d+\b", question, flags=re.I)
    if match:
        return match.group(0).upper()
    match = re.search(r"\bbattery\s+(?:id|number)?\s*([A-Za-z0-9\-]+)", question, flags=re.I)
    return match.group(1).upper() if match else None


def _extract_vin(question: str) -> str | None:
    match = re.search(r"\b[A-HJ-NPR-Z0-9]{11,17}\b", question)
    return match.group(0) if match else None


# Intent catalogue: keyword rules → SPARQL. Keep this data-driven and small.
INTENTS: list[dict[str, Any]] = [
    {
        "id": "approaching_eol",
        "label": "Vehicles with batteries approaching end of life",
        "keywords": [
            "approaching end of life",
            "approaching eol",
            "approachingeol",
            "near end of life",
            "batteries approaching",
        ],
        "sparql": gb.SPARQL_PREFIXES
        + """
SELECT ?vehicle ?vin ?model ?battery ?batteryId ?status WHERE {
  ?vehicle rdf:type oo:Vehicle .
  OPTIONAL { ?vehicle oo:vin ?vin . }
  OPTIONAL { ?vehicle oo:vehicleModel ?model . }
  ?vehicle oo:hasBattery ?battery .
  ?battery oo:batteryStatus ?status .
  OPTIONAL { ?battery oo:batteryId ?batteryId . }
  FILTER(REGEX(STR(?status), "approaching", "i"))
}
ORDER BY ?vin
""",
    },
    {
        "id": "cases_without_certificates",
        "label": "EOL cases without certificates",
        "keywords": [
            "not received certificate",
            "without certificate",
            "no certificate",
            "missing certificate",
            "have not received certificates",
            "cases have not",
        ],
        "sparql": gb.SPARQL_PREFIXES
        + """
SELECT ?case ?caseId ?status ?recyclerName WHERE {
  ?case rdf:type oo:EOLCase .
  OPTIONAL { ?case oo:caseId ?caseId . }
  OPTIONAL { ?case oo:caseStatus ?status . }
  OPTIONAL { ?case oo:assignedTo ?recycler .
             ?recycler oo:recyclerName ?recyclerName . }
  FILTER NOT EXISTS { ?case oo:generatesCertificate ?cert . }
}
ORDER BY ?caseId
""",
    },
    {
        "id": "recycler_for_case",
        "label": "Recycler assigned to an EOL case",
        "keywords": [
            "recycler is assigned",
            "recycler assigned",
            "assigned to a particular case",
            "assigned recycler",
            "which recycler",
        ],
        "needs": ["case_id"],
        "sparql_template": gb.SPARQL_PREFIXES
        + """
SELECT ?case ?caseId ?recycler ?recyclerName ?status WHERE {{
  ?case rdf:type oo:EOLCase .
  ?case oo:caseId ?caseId .
  FILTER(REGEX(STR(?caseId), "{case_id}", "i"))
  OPTIONAL {{ ?case oo:caseStatus ?status . }}
  OPTIONAL {{
    ?case oo:assignedTo ?recycler .
    OPTIONAL {{ ?recycler oo:recyclerName ?recyclerName . }}
  }}
}}
""",
    },
    {
        "id": "battery_journey",
        "label": "Battery journey from vehicle to recycler",
        "keywords": [
            "journey of a battery",
            "battery journey",
            "from vehicle to recycler",
            "journey from vehicle",
            "show the journey",
        ],
        "needs": ["battery_id"],
        "sparql_template": gb.SPARQL_PREFIXES
        + """
SELECT ?battery ?batteryId ?status ?vehicle ?vin ?case ?caseId
       ?recycler ?recyclerName ?certificate ?certNo WHERE {{
  ?battery rdf:type oo:Battery .
  ?battery oo:batteryId ?batteryId .
  FILTER(REGEX(STR(?batteryId), "{battery_id}", "i"))
  OPTIONAL {{ ?battery oo:batteryStatus ?status . }}
  OPTIONAL {{
    ?vehicle oo:hasBattery ?battery .
    OPTIONAL {{ ?vehicle oo:vin ?vin . }}
  }}
  OPTIONAL {{
    ?battery oo:hasEOLCase ?case .
    OPTIONAL {{ ?case oo:caseId ?caseId . }}
    OPTIONAL {{
      ?case oo:assignedTo ?recycler .
      OPTIONAL {{ ?recycler oo:recyclerName ?recyclerName . }}
    }}
    OPTIONAL {{
      ?case oo:generatesCertificate ?certificate .
      OPTIONAL {{ ?certificate oo:certificateNumber ?certNo . }}
    }}
  }}
}}
""",
    },
    {
        "id": "all_eol_cases",
        "label": "List EOL cases",
        "keywords": ["all eol cases", "list eol", "show eol cases", "find all eol"],
        "sparql": gb.EXAMPLE_SPARQL_QUERIES["Find all EOL cases"],
    },
    {
        "id": "vehicles_with_batteries",
        "label": "Vehicles and their batteries",
        "keywords": ["batteries associated", "vehicle battery", "vehicles with batteries", "has battery"],
        "sparql": gb.EXAMPLE_SPARQL_QUERIES[
            "Find batteries associated with a vehicle"
        ],
    },
]


EXAMPLE_QUESTIONS = [
    "Which vehicles have batteries approaching end of life?",
    "Which recycler is assigned to case EOL-2024-001?",
    "Which cases have not received certificates?",
    "Show the journey of battery BAT-UK-1001 from vehicle to recycler",
]


def detect_intent(question: str) -> dict[str, Any] | None:
    """Match a user question to a known intent using simple keyword rules."""
    q = question.lower().strip()
    for intent in INTENTS:
        if any(k in q for k in intent["keywords"]):
            return intent
    # Soft fallbacks
    if "approaching" in q and "battery" in q:
        return next(i for i in INTENTS if i["id"] == "approaching_eol")
    if "certificate" in q and ("without" in q or "not" in q or "missing" in q):
        return next(i for i in INTENTS if i["id"] == "cases_without_certificates")
    if "journey" in q and "battery" in q:
        return next(i for i in INTENTS if i["id"] == "battery_journey")
    if "recycler" in q and ("case" in q or "assigned" in q):
        return next(i for i in INTENTS if i["id"] == "recycler_for_case")
    return None


def build_sparql(intent: dict[str, Any], question: str) -> tuple[str | None, str | None]:
    """
    Build the SPARQL query for an intent.
    Returns (sparql, error_message).
    """
    if "sparql" in intent:
        return intent["sparql"], None

    template = intent.get("sparql_template")
    if not template:
        return None, "Intent has no SPARQL template."

    needs = intent.get("needs") or []
    values: dict[str, str] = {}
    if "case_id" in needs:
        case_id = _extract_case_id(question)
        if not case_id:
            return None, "Please include a case id such as EOL-2024-001."
        values["case_id"] = case_id
    if "battery_id" in needs:
        battery_id = _extract_battery_id(question)
        if not battery_id:
            return None, "Please include a battery id such as BAT-UK-1001."
        values["battery_id"] = battery_id
    if "vin" in needs:
        vin = _extract_vin(question)
        if not vin:
            return None, "Please include a VIN in the question."
        values["vin"] = vin
    return template.format(**values), None


def rows_to_entities_and_links(
    rows: list[dict[str, str]],
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Collect entity URIs and simple relationship hints from SPARQL rows."""
    entities: dict[str, dict[str, str]] = {}
    links: list[dict[str, str]] = []

    def add_entity(uri: str, typ: str = "") -> None:
        if not uri or not str(uri).startswith(("http://", "https://")):
            return
        if RESOURCE_NS not in uri and ONTOLOGY_NS not in uri:
            # still allow resource URIs only for graph evidence
            if "openontology.local/resource/" not in uri:
                return
        key = uri
        if key not in entities:
            entities[key] = {"uri": uri, "label": _local(uri), "type": typ}

    for row in rows:
        vehicle = row.get("vehicle") or ""
        battery = row.get("battery") or ""
        case = row.get("case") or ""
        recycler = row.get("recycler") or ""
        certificate = row.get("certificate") or ""
        add_entity(vehicle, "Vehicle")
        add_entity(battery, "Battery")
        add_entity(case, "EOLCase")
        add_entity(recycler, "Recycler")
        add_entity(certificate, "Certificate")
        if vehicle and battery:
            links.append(
                {
                    "from": _local(vehicle),
                    "property": "hasBattery",
                    "to": _local(battery),
                }
            )
        if battery and case:
            links.append(
                {
                    "from": _local(battery),
                    "property": "hasEOLCase",
                    "to": _local(case),
                }
            )
        if case and recycler:
            links.append(
                {
                    "from": _local(case),
                    "property": "assignedTo",
                    "to": _local(recycler),
                }
            )
        if case and certificate:
            links.append(
                {
                    "from": _local(case),
                    "property": "generatesCertificate",
                    "to": _local(certificate),
                }
            )
    # unique links
    uniq = []
    seen = set()
    for link in links:
        key = (link["from"], link["property"], link["to"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(link)
    return list(entities.values()), uniq


def format_answer_from_rows(intent_id: str, rows: list[dict[str, str]]) -> str:
    """Deterministic answer text built only from SPARQL rows (no LLM)."""
    if not rows:
        return "No matching facts were found in the Knowledge Graph."

    if intent_id == "approaching_eol":
        lines = []
        for row in rows:
            lines.append(
                f"- Vehicle {row.get('vin') or _local(row.get('vehicle',''))} "
                f"({row.get('model') or 'model unknown'}) has battery "
                f"{row.get('batteryId') or _local(row.get('battery',''))} "
                f"with status {row.get('status')}."
            )
        return "Vehicles with batteries approaching end of life:\n" + "\n".join(lines)

    if intent_id == "cases_without_certificates":
        lines = []
        for row in rows:
            lines.append(
                f"- Case {row.get('caseId') or _local(row.get('case',''))} "
                f"(status {row.get('status') or 'unknown'}) "
                f"has no certificate"
                + (
                    f"; assigned recycler: {row.get('recyclerName')}."
                    if row.get("recyclerName")
                    else "."
                )
            )
        return "EOL cases without certificates:\n" + "\n".join(lines)

    if intent_id == "recycler_for_case":
        row = rows[0]
        if not row.get("recycler") and not row.get("recyclerName"):
            return (
                f"Case {row.get('caseId')} was found, but no recycler is assigned "
                "in the Knowledge Graph."
            )
        return (
            f"Case {row.get('caseId')} is assigned to recycler "
            f"{row.get('recyclerName') or _local(row.get('recycler',''))} "
            f"(case status: {row.get('status') or 'unknown'})."
        )

    if intent_id == "battery_journey":
        row = rows[0]
        parts = [
            f"Battery {row.get('batteryId') or _local(row.get('battery',''))} "
            f"(status {row.get('status') or 'unknown'})"
        ]
        if row.get("vehicle") or row.get("vin"):
            parts.append(
                f"is fitted to vehicle {row.get('vin') or _local(row.get('vehicle',''))}"
            )
        if row.get("case") or row.get("caseId"):
            parts.append(
                f"has EOL case {row.get('caseId') or _local(row.get('case',''))}"
            )
        if row.get("recycler") or row.get("recyclerName"):
            parts.append(
                f"assigned to recycler {row.get('recyclerName') or _local(row.get('recycler',''))}"
            )
        if row.get("certificate") or row.get("certNo"):
            parts.append(
                f"with certificate {row.get('certNo') or _local(row.get('certificate',''))}"
            )
        else:
            parts.append("and no certificate is recorded yet")
        return " → ".join(parts) + "."

    # Generic fallback: compact JSON-like summary
    preview = json.dumps(rows[:8], indent=2)
    return f"Found {len(rows)} matching fact row(s) in the graph:\n{preview}"


def ollama_rephrase(
    question: str,
    facts: list[dict[str, str]],
    model: str,
    timeout: float = 60.0,
) -> str:
    """
    Ask Ollama to write a short answer using ONLY the provided facts.
    Raises on transport / API errors.
    """
    system = (
        "You are a Knowledge Graph assistant for OpenOntology. "
        "Answer the user using ONLY the JSON facts provided. "
        "If fact_count is 0 or the facts array is empty, say no matching graph facts were found. "
        "If fact_count is greater than 0, you MUST summarise those facts and must NOT say that no facts were found. "
        "Do not invent VINs, battery IDs, recyclers, certificates, or relationships. "
        "Keep the answer concise and factual."
    )
    user = (
        f"Question: {question}\n\n"
        f"fact_count: {len(facts)}\n"
        f"Graph facts (JSON):\n{json.dumps(facts[:30], indent=2)}\n\n"
        "Write the answer now using only these facts."
    )
    response = requests.post(
        f"{OLLAMA_URL.rstrip('/')}/api/chat",
        json={
            "model": model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "options": {"temperature": 0},
        },
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    return (payload.get("message") or {}).get("content") or ""


def answer_question(
    question: str,
    use_ollama: bool = True,
) -> dict[str, Any]:
    """
    Full assistant pipeline:
    detect intent → SPARQL → deterministic answer → optional Ollama rephrase.
    """
    result: dict[str, Any] = {
        "question": question,
        "intent_id": "",
        "intent_label": "",
        "sparql": "",
        "rows": [],
        "entities": [],
        "relationships": [],
        "answer": "",
        "answer_source": "none",
        "ollama": check_ollama(),
        "error": "",
    }

    if not question.strip():
        result["error"] = "Please enter a question."
        return result

    if not gb.ensure_store_has_data():
        result["error"] = (
            "No Knowledge Graph data found. Generate a graph in Graph Builder first."
        )
        return result

    intent = detect_intent(question)
    if not intent:
        result["error"] = (
            "I could not map that question to a known graph pattern. "
            "Try one of the example questions."
        )
        result["answer_source"] = "unsupported"
        return result

    result["intent_id"] = intent["id"]
    result["intent_label"] = intent["label"]
    sparql, err = build_sparql(intent, question)
    if err or not sparql:
        result["error"] = err or "Could not build SPARQL."
        return result
    result["sparql"] = sparql

    try:
        rows = gb.run_sparql(sparql)
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"SPARQL failed: {exc}"
        return result

    result["rows"] = rows
    entities, links = rows_to_entities_and_links(rows)
    result["entities"] = entities
    result["relationships"] = links

    deterministic = format_answer_from_rows(intent["id"], rows)
    result["answer"] = deterministic
    result["answer_source"] = "sparql"

    if use_ollama and result["ollama"].get("available"):
        try:
            phrased = ollama_rephrase(
                question, rows, model=result["ollama"]["model"]
            ).strip()
            # Guardrail: if the model falsely claims no facts while rows exist, keep SPARQL answer
            bad_empty = (
                rows
                and phrased
                and re.search(r"no matching graph facts|no facts were found", phrased, re.I)
            )
            if phrased and not bad_empty:
                result["answer"] = phrased
                result["answer_source"] = "ollama_rephrase"
            elif bad_empty:
                result["ollama"]["error"] = (
                    "Ollama rephrase ignored non-empty SPARQL facts; kept deterministic answer."
                )
        except requests.RequestException as exc:
            # Keep deterministic answer; surface Ollama issue softly
            result["ollama"]["error"] = str(exc)

    return result
