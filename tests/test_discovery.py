"""Discovery agent tests — heuristic path (no Ollama required)."""

from __future__ import annotations

import json
from pathlib import Path

import discovery as disc
import graph_engine as ge

VEHICLE_PROBLEM = (
    "We want to improve visibility of vehicle inventory across plants, compounds, "
    "ports, markets and retailers. We want to predict delivery delays, optimise stock "
    "levels and improve inventory decisions."
)


def _tmp_dirs(monkeypatch, tmp_path: Path):
    ddir = tmp_path / "discovery"
    odir = tmp_path / "ontology"
    ddir.mkdir()
    odir.mkdir()
    monkeypatch.setattr(disc, "DISCOVERY_DIR", ddir)
    monkeypatch.setattr(disc, "ONTOLOGY_DIR", odir)
    return ddir, odir


def test_heuristic_identifies_core_concepts(monkeypatch, tmp_path):
    _tmp_dirs(monkeypatch, tmp_path)
    analysis = disc.analyse_business_problem(VEHICLE_PROBLEM, use_ollama=False)
    assert analysis["meta"]["source"] == "heuristic"
    entity_names = {e["name"] for e in analysis["entities"]}
    for name in ("Vehicle", "Plant", "Compound", "Port", "Market", "Retailer"):
        assert name in entity_names
    domain_names = {d["name"] for d in analysis["domains"]}
    assert "Vehicle" in domain_names or "Inventory" in domain_names or "Logistics" in domain_names
    assert analysis["objectives"]
    assert all(e.get("ai_generated") for e in analysis["entities"])
    assert all(e.get("status") == disc.STATUS_SUGGESTED for e in analysis["entities"])


def test_thin_problem_still_runs(monkeypatch, tmp_path):
    _tmp_dirs(monkeypatch, tmp_path)
    analysis = disc.analyse_business_problem("Improve things.", use_ollama=False)
    assert analysis["objectives"]
    project = disc.empty_project("Thin", "Improve things.")
    project = disc.apply_analysis(project, analysis)
    project = disc.refresh_gap_analysis(project)
    assert project["openQuestions"]
    schema = disc.validate_draft_schema(project)
    assert schema["ok"]


def test_accept_reject_edit_and_skip(monkeypatch, tmp_path):
    _tmp_dirs(monkeypatch, tmp_path)
    project = disc.empty_project("Inv", VEHICLE_PROBLEM)
    project = disc.apply_analysis(
        project, disc.analyse_business_problem(VEHICLE_PROBLEM, use_ollama=False)
    )
    ent = project["entities"][0]
    project = disc.set_item_status(project, "entity", ent["id"], disc.STATUS_CONFIRMED)
    assert next(e for e in project["entities"] if e["id"] == ent["id"])["status"] == disc.STATUS_CONFIRMED

    if len(project["entities"]) > 1:
        other = project["entities"][1]
        project = disc.set_item_status(project, "entity", other["id"], disc.STATUS_REJECTED)
        assert next(e for e in project["entities"] if e["id"] == other["id"])["status"] == disc.STATUS_REJECTED

    project = disc.edit_item(
        project,
        "entity",
        ent["id"],
        {"definition": "User-edited vehicle definition"},
    )
    assert next(e for e in project["entities"] if e["id"] == ent["id"])["definition"].startswith(
        "User-edited"
    )

    qs = disc.next_open_questions(project, limit=1)
    assert qs
    project = disc.answer_question(project, qs[0]["id"], skip=True)
    assert next(q for q in project["openQuestions"] if q["id"] == qs[0]["id"])["status"] == "skipped"

    qs2 = [q for q in project["openQuestions"] if q.get("status") == disc.STATUS_OPEN]
    if qs2:
        project = disc.answer_question(project, qs2[0]["id"], mark_unknown=True)
        assert next(q for q in project["openQuestions"] if q["id"] == qs2[0]["id"])["status"] == disc.STATUS_OPEN
        assert next(q for q in project["openQuestions"] if q["id"] == qs2[0]["id"]).get("unknown") is True


def test_multi_market_answer_suggests_allocation(monkeypatch, tmp_path):
    _tmp_dirs(monkeypatch, tmp_path)
    project = disc.empty_project("Inv", VEHICLE_PROBLEM)
    project = disc.apply_analysis(
        project, disc.analyse_business_problem(VEHICLE_PROBLEM, use_ollama=False)
    )
    multi = next(
        (
            q
            for q in project["openQuestions"]
            if "multiple markets" in (q.get("question") or "").lower()
        ),
        None,
    )
    assert multi
    project = disc.answer_question(
        project, multi["id"], answer="Yes, it can be redirected to another market."
    )
    names = {e["name"] for e in project["entities"]}
    assert "VehicleAllocation" in names


def test_add_market_via_note(monkeypatch, tmp_path):
    _tmp_dirs(monkeypatch, tmp_path)
    project = disc.empty_project("Inv", "Improve vehicle visibility at plants.")
    project = disc.apply_analysis(
        project,
        disc.analyse_business_problem("Improve vehicle visibility at plants.", use_ollama=False),
    )
    # Ensure Market not present then add
    project["entities"] = [e for e in project["entities"] if e.get("name") != "Market"]
    project = disc.add_user_note(project, "Yes, but we also need Market.")
    assert any(e.get("name") == "Market" for e in project["entities"])


def test_duplicate_entity_validation(monkeypatch, tmp_path):
    _tmp_dirs(monkeypatch, tmp_path)
    project = disc.empty_project("Dup", VEHICLE_PROBLEM)
    project = disc.apply_analysis(
        project, disc.analyse_business_problem(VEHICLE_PROBLEM, use_ollama=False)
    )
    project["entities"].append(disc._item("Vehicle", definition="Duplicate copy"))
    report = disc.validate_business_model(project)
    assert any("Duplicate entity" in e for e in report["technical_errors"])


def test_invalid_relationship_endpoint(monkeypatch, tmp_path):
    _tmp_dirs(monkeypatch, tmp_path)
    project = disc.empty_project("Rel", VEHICLE_PROBLEM)
    project = disc.apply_analysis(
        project, disc.analyse_business_problem(VEHICLE_PROBLEM, use_ollama=False)
    )
    project["relationships"].append(
        disc._item(
            "broken",
            source="Vehicle",
            relationship="linksTo",
            target="DoesNotExist",
            definition="bad",
        )
    )
    report = disc.validate_business_model(project)
    assert any("undefined target" in e for e in report["technical_errors"])


def test_resume_saved_session(monkeypatch, tmp_path):
    _tmp_dirs(monkeypatch, tmp_path)
    project = disc.empty_project("Resume", VEHICLE_PROBLEM)
    project = disc.apply_analysis(
        project, disc.analyse_business_problem(VEHICLE_PROBLEM, use_ollama=False)
    )
    disc.save_project(project)
    loaded = disc.load_project(project["id"])
    assert loaded["id"] == project["id"]
    assert loaded["entities"]
    assert any(p["id"] == project["id"] for p in disc.list_projects())


def test_e2e_vehicle_inventory_to_owl(monkeypatch, tmp_path):
    ddir, odir = _tmp_dirs(monkeypatch, tmp_path)
    project = disc.empty_project(
        "Vehicle Inventory Optimisation",
        VEHICLE_PROBLEM,
        business_domain="Automotive",
        expected_outcome="Visibility and better allocation",
    )
    analysis = disc.analyse_business_problem(VEHICLE_PROBLEM, use_ollama=False)
    project = disc.apply_analysis(project, analysis)
    assert project["gapAnalysis"]

    # Confirm all non-rejected entities + VIN attrs + domains + relationships
    for kind, key in (
        ("domain", "domains"),
        ("entity", "entities"),
        ("relationship", "relationships"),
    ):
        for item in list(project.get(key) or []):
            if item.get("status") == disc.STATUS_REJECTED:
                continue
            project = disc.set_item_status(project, kind, item["id"], disc.STATUS_CONFIRMED)

    for ent in project["entities"]:
        for attr in ent.get("attributes") or []:
            if attr.get("status") != disc.STATUS_REJECTED:
                attr["status"] = disc.STATUS_CONFIRMED
                attr["ai_generated"] = False

    # Answer one question, skip one, unknown one
    open_qs = disc.next_open_questions(project, limit=5)
    if open_qs:
        project = disc.answer_question(
            project, open_qs[0]["id"], answer="KPI: % of VINs with known location daily."
        )
    if len(open_qs) > 1:
        project = disc.answer_question(project, open_qs[1]["id"], skip=True)
    if len(open_qs) > 2:
        project = disc.answer_question(project, open_qs[2]["id"], mark_unknown=True)

    model = disc.intermediate_business_model(project)
    assert model["entities"]
    assert disc.validate_draft_schema(project)["ok"]

    report = disc.validate_business_model(project)
    project["validation_report"] = report
    assert report["ok_technical"]

    project = disc.commit_to_ontology(project, only_confirmed=True)
    path = Path(project["committed_ontology_path"])
    assert path.exists()
    assert path.parent == odir
    g = ge.load_ontology(path)
    classes = {c["name"] for c in ge.list_classes(g)}
    assert "Vehicle" in classes
    assert "Plant" in classes

    project = disc.publish_project(project)
    assert project["lifecycle_status"] == disc.LIFE_PUBLISHED

    project = disc.bump_version(project, "Allocation rules changed")
    assert project["version"] == 2
    assert project["lifecycle_status"] == disc.LIFE_DRAFT
    assert project["versions"]

    disc.save_project(project)
    assert (ddir / f"{project['id']}.json").exists()
    raw = json.loads((ddir / f"{project['id']}.json").read_text())
    assert raw["project"]["businessProblem"].startswith("We want to improve")


def test_llm_unavailable_fallback(monkeypatch, tmp_path):
    _tmp_dirs(monkeypatch, tmp_path)

    def boom(*_a, **_k):
        raise disc.requests.ConnectionError("down")

    monkeypatch.setattr(disc, "check_ollama", lambda: {"available": True, "model": "x", "models": ["x"]})
    monkeypatch.setattr(disc, "_ollama_json", boom)
    analysis = disc.analyse_business_problem(VEHICLE_PROBLEM, use_ollama=True)
    assert analysis["meta"]["source"] == "heuristic"
    assert analysis["entities"]
