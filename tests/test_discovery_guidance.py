"""Guided input, templates and assessment tests."""

from __future__ import annotations

from pathlib import Path

import discovery as disc
import discovery_docs as ddocs


def test_templates_exist():
    rows = ddocs.list_templates()
    names = {r["name"] for r in rows}
    assert "Automotive_Vehicle_Inventory_Sample_Input.docx" in names
    assert "Ontology_Business_Input_Template.docx" in names
    path = ddocs.template_path("Automotive_Vehicle_Inventory_Sample_Input.docx")
    text = ddocs.extract_text(path)
    assert "Vehicle" in text
    assert "inventory" in text.lower() or "Inventory" in text
    assert "Battery EOL" not in text
    assert "EOLCase" not in text


def test_extract_markdown_and_csv(tmp_path: Path):
    md = tmp_path / "note.md"
    md.write_text("# Problem\nImprove inventory visibility across plants.\n", encoding="utf-8")
    assert "inventory" in ddocs.extract_text(md).lower()
    csv = tmp_path / "ents.csv"
    csv.write_text("entity,definition\nVehicle,A finished vehicle\n", encoding="utf-8")
    assert "Vehicle" in ddocs.extract_text(csv)


def test_document_attach_preserves_answers(monkeypatch, tmp_path: Path):
    ddir = tmp_path / "discovery"
    udir = tmp_path / "uploads"
    ddir.mkdir()
    udir.mkdir()
    monkeypatch.setattr(disc, "DISCOVERY_DIR", ddir)
    monkeypatch.setattr(ddocs, "DISCOVERY_UPLOAD_DIR", udir)

    project = disc.empty_project(
        "Guided",
        "We want inventory visibility across plants and retailers.",
        start_mode="problem",
    )
    project = disc.apply_analysis(
        project,
        disc.analyse_business_problem(project["project"]["businessProblem"], use_ollama=False),
    )
    q = disc.next_open_questions(project, limit=1)[0]
    project = disc.answer_question(project, q["id"], answer="KPI: daily VIN location coverage.")
    before = {x["id"]: x.get("status") for x in project["openQuestions"]}

    md = udir / "extra.md"
    md.write_text("Also track ports and compounds.", encoding="utf-8")
    project = disc.attach_document(
        project, path=md, original_name="extra.md", extracted_text=ddocs.extract_text(md)
    )
    assert project["documents"]
    assert project["upload_checklist"]["document_uploaded"]
    # prior answer retained
    answered = next(x for x in project["openQuestions"] if x["id"] == q["id"])
    assert answered.get("status") == "answered"
    assert before[q["id"]] == "answered"

    # reanalyse keeps answered questions
    project = disc.apply_analysis(project, disc.analyse_project(project, use_ollama=False))
    still = next(
        (
            x
            for x in project["openQuestions"]
            if (x.get("question") or "").strip().lower() == (q.get("question") or "").strip().lower()
        ),
        None,
    )
    assert still is not None
    assert still.get("status") == "answered"


def test_input_assessment_categories(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(disc, "DISCOVERY_DIR", tmp_path / "d")
    (tmp_path / "d").mkdir()
    project = disc.empty_project(
        "Assess",
        "Improve vehicle inventory across plants, ports and retailers.",
        expected_outcome="Better visibility",
        additional_context="Planners allocate weekly.",
        start_mode="problem",
    )
    project = disc.apply_analysis(project, disc.analyse_project(project, use_ollama=False))
    assess = project["inputAssessment"]
    assert any("Business problem" in x for x in assess["explicit"])
    assert assess["suggested"]
    assert assess["missing"]
    assert "disclaimer" in assess


def test_completeness_dashboard(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(disc, "DISCOVERY_DIR", tmp_path / "d")
    (tmp_path / "d").mkdir()
    project = disc.empty_project("Dash", "Thin problem only.", start_mode="problem")
    rows = {r["area"]: r for r in disc.completeness_dashboard(project)}
    assert rows["Business problem"]["status"] == "Provided"
    assert rows["Business entities"]["blocks_reliable_generation"] is True
    project = disc.empty_project(
        "Dash2",
        "Improve vehicle inventory across plants and retailers.",
        start_mode="problem",
    )
    project = disc.apply_analysis(project, disc.analyse_project(project, use_ollama=False))
    assert project["entities"]
    for ent in list(project["entities"]):
        project = disc.set_item_status(project, "entity", ent["id"], disc.STATUS_CONFIRMED)
    rows2 = {r["area"]: r for r in disc.completeness_dashboard(project)}
    assert rows2["Business entities"]["blocks_reliable_generation"] is False


def test_dynamic_suggestions_from_problem_text():
    inv = disc.dynamic_collection_suggestions(
        "We need better inventory visibility and stock allocation."
    )
    assert any("Inventory" in b["theme"] for b in inv)
    batt = disc.dynamic_collection_suggestions(
        "Track battery recycling certificates for EOL cases."
    )
    assert any("Battery" in b["theme"] or "recycling" in b["theme"].lower() for b in batt)
