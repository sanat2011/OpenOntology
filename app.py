"""
OpenOntology — Streamlit UI for ontology design, mapping, graph build,
exploration, SPARQL, governance and grounded AI Q&A.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st
from pyvis.network import Network

import ai_assistant as ai
import data_sources as ds
import discovery as disc
import discovery_docs as ddocs
import governance as gov
import graph_builder as gb
import graph_engine as ge
import mappings as mp
from config import (
    APP_NAME,
    APP_TAGLINE,
    APP_VERSION,
    GRAPHS_DIR,
    ONTOLOGY_FILE,
    SHACL_FILE,
)

st.set_page_config(
    page_title=APP_NAME,
    page_icon="🕸️",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def get_graph():
    """Load the ontology once per Streamlit rerun and keep it in session state."""
    if "ontology" not in st.session_state:
        if not ONTOLOGY_FILE.exists():
            ge.seed_automotive_eol_ontology()
        st.session_state.ontology = ge.load_ontology()
        if ge.ensure_case_id_property(st.session_state.ontology):
            ge.save_ontology(st.session_state.ontology)
    return st.session_state.ontology


def persist():
    """Save the in-memory ontology graph back to the Turtle file."""
    ge.save_ontology(st.session_state.ontology)


def reload_ontology():
    """Force a fresh load from disk (used after seed / import)."""
    st.session_state.ontology = ge.load_ontology()


def oxigraph_ready() -> bool | None:
    """
    True if Oxigraph has instance data, False if empty.
    Returns None when the store cannot be opened (e.g. locked); error already shown.
    """
    try:
        return bool(gb.ensure_store_has_data())
    except RuntimeError as err:
        st.error(str(err))
        return None


def render_class_graph(graph) -> str | None:
    """
    Build a small interactive network of classes linked by object properties.
    Returns HTML as a string for st.components.v1.html, or None if empty.
    """
    classes = ge.list_classes(graph)
    edges = ge.class_relationship_edges(graph)
    if not classes:
        return None

    net = Network(height="420px", width="100%", bgcolor="#f8fafc", font_color="#0f172a")
    net.barnes_hut(gravity=-4000, spring_length=140)

    for cls in classes:
        title = cls["description"] or cls["name"]
        net.add_node(
            cls["name"],
            label=cls["name"],
            title=title,
            color="#2563eb",
            shape="box",
        )

    for edge in edges:
        net.add_edge(edge["source"], edge["target"], label=edge["label"], color="#64748b")

    # Write to a temp HTML string without opening a browser
    html = net.generate_html(notebook=False)
    return html


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------


def page_dashboard():
    """High-level ontology and knowledge graph metrics."""
    st.title("Dashboard")
    st.caption(f"{APP_NAME} v{APP_VERSION} · {APP_TAGLINE}")

    g = get_graph()
    stats = ge.ontology_stats(g)
    sources = ds.list_source_files()
    mapping_rows = mp.list_mappings()
    last_run = gb.read_run_status()
    last_val = gov.read_last_validation()
    store_triples = 0
    try:
        store_triples = gb.count_store_triples()
    except RuntimeError as err:
        st.warning(str(err))
    except Exception:  # noqa: BLE001
        store_triples = 0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Ontology Classes", stats["classes"])
    c2.metric("Object Properties", stats["object_properties"])
    c3.metric("Datatype Properties", stats["datatype_properties"])
    c4.metric("Data Sources", len(sources))

    discovery_projects = disc.list_projects()
    c5, c6, c7, c8 = st.columns(4)
    c5.metric("Saved Mappings", len(mapping_rows))
    c6.metric(
        "Graph Entities",
        (last_run or {}).get("entities_created", 0),
    )
    c7.metric(
        "SHACL failures",
        (last_val or {}).get("failure_count", (last_run or {}).get("validation_failures", 0)),
    )
    c8.metric("Discovery projects", len(discovery_projects))

    st.metric("Triples in Oxigraph store", store_triples)
    st.metric(
        "Latest graph generation",
        (last_run or {}).get("status", "Not run"),
    )

    st.subheader("Workspace")
    st.write(
        f"Ontology file: `{ONTOLOGY_FILE}`  \n"
        "Ontology namespace: `http://openontology.local/ontology/`  \n"
        "Instance namespace: `http://openontology.local/resource/`  \n"
        f"Sources: **{len(sources)}** · Mappings: **{len(mapping_rows)}**"
    )
    if last_run:
        st.markdown("#### Latest graph generation")
        st.json(
            {
                "status": last_run.get("status"),
                "mapping": last_run.get("mapping_name"),
                "source": last_run.get("source_name"),
                "generated_at": last_run.get("generated_at"),
                "records_processed": last_run.get("records_processed"),
                "triples_generated": last_run.get("triples_generated"),
                "turtle_path": last_run.get("turtle_path"),
            }
        )


def page_ontology_studio():
    """Create, edit, delete and export OWL classes and properties."""
    st.title("Ontology Studio")
    st.caption(
        "Define business concepts (Classes), links (Object Properties) "
        "and attributes (Datatype Properties)."
    )

    g = get_graph()

    # ---- toolbar ----
    t1, t2, t3 = st.columns([1, 1, 2])
    with t1:
        if st.button("Reload seed ontology", help="Reset to Automotive EOL starter model"):
            ge.seed_automotive_eol_ontology()
            reload_ontology()
            st.success("Seeded Automotive EOL ontology.")
            st.rerun()
    with t2:
        ttl = ge.export_ontology_turtle(g)
        st.download_button(
            "Export Turtle (.ttl)",
            data=ttl,
            file_name="openontology.ttl",
            mime="text/turtle",
        )

    tab_classes, tab_object, tab_data, tab_view, tab_visual = st.tabs(
        [
            "Classes",
            "Object Properties",
            "Datatype Properties",
            "All definitions",
            "Visual map",
        ]
    )

    # ---- Classes ----
    with tab_classes:
        st.markdown("#### Create a Class")
        with st.form("add_class_form", clear_on_submit=True):
            name = st.text_input("Class name", placeholder="e.g. Vehicle")
            desc = st.text_area("Description", placeholder="What does this concept mean?")
            if st.form_submit_button("Add Class"):
                try:
                    ge.add_class(g, name, desc)
                    persist()
                    st.success(f"Created class **{name.strip()}**")
                    st.rerun()
                except ValueError as err:
                    st.error(str(err))

        st.markdown("#### Existing Classes")
        classes = ge.list_classes(g)
        if not classes:
            st.warning("No classes yet. Add one above or click **Reload seed ontology**.")
        for cls in classes:
            with st.expander(f"{cls['name']}", expanded=False):
                st.write(f"**URI:** `{cls['uri']}`")
                new_desc = st.text_area(
                    "Description",
                    value=cls["description"],
                    key=f"cls_desc_{cls['name']}",
                )
                b1, b2 = st.columns(2)
                if b1.button("Save", key=f"save_cls_{cls['name']}"):
                    try:
                        ge.update_class(g, cls["name"], new_desc)
                        persist()
                        st.success("Updated.")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))
                if b2.button("Delete", key=f"del_cls_{cls['name']}"):
                    try:
                        ge.delete_class(g, cls["name"])
                        persist()
                        st.success(f"Deleted {cls['name']}")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))

    # ---- Object Properties ----
    with tab_object:
        st.markdown("#### Create an Object Property (relationship)")
        class_names = [c["name"] for c in ge.list_classes(g)]
        if len(class_names) < 1:
            st.warning("Create at least one Class before adding relationships.")
        else:
            with st.form("add_op_form", clear_on_submit=True):
                op_name = st.text_input("Property name", placeholder="e.g. hasBattery")
                domain = st.selectbox("Domain (from class)", class_names, key="op_domain")
                range_ = st.selectbox("Range (to class)", class_names, key="op_range")
                op_desc = st.text_area("Description", key="op_desc")
                if st.form_submit_button("Add Object Property"):
                    try:
                        ge.add_object_property(g, op_name, domain, range_, op_desc)
                        persist()
                        st.success(f"Created object property **{op_name.strip()}**")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))

        st.markdown("#### Existing Object Properties")
        for prop in ge.list_object_properties(g):
            with st.expander(
                f"{prop['name']}  ·  {prop['domain']} → {prop['range']}",
                expanded=False,
            ):
                st.write(f"**URI:** `{prop['uri']}`")
                new_domain = st.selectbox(
                    "Domain",
                    class_names,
                    index=class_names.index(prop["domain"])
                    if prop["domain"] in class_names
                    else 0,
                    key=f"op_d_{prop['name']}",
                )
                new_range = st.selectbox(
                    "Range",
                    class_names,
                    index=class_names.index(prop["range"])
                    if prop["range"] in class_names
                    else 0,
                    key=f"op_r_{prop['name']}",
                )
                new_desc = st.text_area(
                    "Description",
                    value=prop["description"],
                    key=f"op_desc_{prop['name']}",
                )
                b1, b2 = st.columns(2)
                if b1.button("Save", key=f"save_op_{prop['name']}"):
                    try:
                        ge.update_object_property(
                            g, prop["name"], new_domain, new_range, new_desc
                        )
                        persist()
                        st.success("Updated.")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))
                if b2.button("Delete", key=f"del_op_{prop['name']}"):
                    try:
                        ge.delete_object_property(g, prop["name"])
                        persist()
                        st.success(f"Deleted {prop['name']}")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))

    # ---- Datatype Properties ----
    with tab_data:
        st.markdown("#### Create a Datatype Property (attribute)")
        class_names = [c["name"] for c in ge.list_classes(g)]
        xsd_keys = list(ge.XSD_TYPES.keys())
        if not class_names:
            st.warning("Create at least one Class before adding attributes.")
        else:
            with st.form("add_dp_form", clear_on_submit=True):
                dp_name = st.text_input("Property name", placeholder="e.g. vin")
                dp_domain = st.selectbox("Belongs to class", class_names, key="dp_domain")
                dp_type = st.selectbox("Datatype", xsd_keys, index=0)
                dp_mandatory = st.checkbox("Mandatory", value=False)
                dp_desc = st.text_area("Description", key="dp_desc")
                if st.form_submit_button("Add Datatype Property"):
                    try:
                        ge.add_datatype_property(
                            g, dp_name, dp_domain, dp_type, dp_mandatory, dp_desc
                        )
                        persist()
                        st.success(f"Created datatype property **{dp_name.strip()}**")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))

        st.markdown("#### Existing Datatype Properties")
        for prop in ge.list_datatype_properties(g):
            flag = "mandatory" if prop["mandatory"] else "optional"
            with st.expander(
                f"{prop['name']}  ·  {prop['domain']}.{prop['datatype']} ({flag})",
                expanded=False,
            ):
                st.write(f"**URI:** `{prop['uri']}`")
                new_domain = st.selectbox(
                    "Belongs to class",
                    class_names,
                    index=class_names.index(prop["domain"])
                    if prop["domain"] in class_names
                    else 0,
                    key=f"dp_d_{prop['name']}",
                )
                dtype_index = (
                    xsd_keys.index(prop["datatype"])
                    if prop["datatype"] in xsd_keys
                    else 0
                )
                new_type = st.selectbox(
                    "Datatype", xsd_keys, index=dtype_index, key=f"dp_t_{prop['name']}"
                )
                new_mandatory = st.checkbox(
                    "Mandatory",
                    value=prop["mandatory"],
                    key=f"dp_m_{prop['name']}",
                )
                new_desc = st.text_area(
                    "Description",
                    value=prop["description"],
                    key=f"dp_desc_{prop['name']}",
                )
                b1, b2 = st.columns(2)
                if b1.button("Save", key=f"save_dp_{prop['name']}"):
                    try:
                        ge.update_datatype_property(
                            g,
                            prop["name"],
                            new_domain,
                            new_type,
                            new_mandatory,
                            new_desc,
                        )
                        persist()
                        st.success("Updated.")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))
                if b2.button("Delete", key=f"del_dp_{prop['name']}"):
                    try:
                        ge.delete_datatype_property(g, prop["name"])
                        persist()
                        st.success(f"Deleted {prop['name']}")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))

    # ---- All definitions table ----
    with tab_view:
        st.markdown("#### Classes")
        st.dataframe(ge.list_classes(g), use_container_width=True)
        st.markdown("#### Object Properties")
        st.dataframe(ge.list_object_properties(g), use_container_width=True)
        st.markdown("#### Datatype Properties")
        st.dataframe(ge.list_datatype_properties(g), use_container_width=True)

        st.markdown("#### Turtle preview")
        st.code(ge.export_ontology_turtle(g), language="turtle")

    # ---- Visual map ----
    with tab_visual:
        st.markdown("#### Class relationship map")
        st.caption("Boxes are Classes. Arrows are Object Properties (domain → range).")
        html = render_class_graph(g)
        if html:
            st.components.v1.html(html, height=450, scrolling=True)
        else:
            st.info("Add classes and object properties to see a diagram.")


def page_data_sources():
    """Upload and preview CSV/JSON business data."""
    st.title("Data Sources")
    st.caption(
        "Upload CSV or JSON, preview rows, and inspect source fields. "
        "Map them to the ontology on the Semantic Mapping page."
    )

    ds.ensure_data_dirs()

    tab_browse, tab_upload = st.tabs(["Browse sources", "Upload file"])

    with tab_upload:
        st.markdown("#### Upload CSV or JSON")
        uploaded = st.file_uploader(
            "Choose a file",
            type=["csv", "json"],
            help="Files are saved under data/uploads/ and can be reused later.",
        )
        if uploaded is not None:
            try:
                saved = ds.save_upload(uploaded.name, uploaded.getvalue())
                st.success(f"Saved upload as `{saved.name}`")
                st.session_state["selected_source"] = str(saved)
            except Exception as err:  # noqa: BLE001 — show friendly UI errors
                st.error(f"Could not save upload: {err}")

    with tab_browse:
        sources = ds.list_source_files()
        if not sources:
            st.warning("No source files found. Add samples or upload a file.")
            return

        labels = [
            f"{s['name']}  ({s['kind']} · {s['format']} · {s['size_bytes']} bytes)"
            for s in sources
        ]
        default_idx = 0
        selected_path = st.session_state.get("selected_source")
        if selected_path:
            for i, s in enumerate(sources):
                if s["path"] == selected_path:
                    default_idx = i
                    break

        choice = st.selectbox("Select a source file", labels, index=default_idx)
        source = sources[labels.index(choice)]
        st.session_state["selected_source"] = source["path"]

        try:
            df = ds.load_dataframe(source["path"])
            meta = ds.source_metadata(source["path"], df)
            fields = ds.source_field_summary(df)
        except Exception as err:  # noqa: BLE001
            st.error(f"Could not read source: {err}")
            return

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Rows", meta["rows"])
        m2.metric("Columns", meta["columns"])
        m3.metric("Format", meta["format"].upper())
        m4.metric("Kind", source["kind"])

        st.markdown("#### Source metadata")
        st.json(
            {
                "name": meta["name"],
                "path": meta["path"],
                "format": meta["format"],
                "size_bytes": meta["size_bytes"],
                "rows": meta["rows"],
                "columns": meta["columns"],
                "kind": source["kind"],
                "modified": source["modified"],
            }
        )

        st.markdown("#### Available source fields")
        st.dataframe(fields, use_container_width=True)

        st.markdown("#### Record preview")
        preview_rows = st.slider("Preview rows", min_value=5, max_value=50, value=10)
        st.dataframe(df.head(preview_rows), use_container_width=True)

        st.markdown("#### Field names only")
        st.code("\n".join(meta["fields"]))

        if source["kind"] == "upload":
            if st.button("Delete this upload"):
                try:
                    ds.delete_upload(source["path"])
                    st.session_state.pop("selected_source", None)
                    st.success("Upload deleted.")
                    st.rerun()
                except Exception as err:  # noqa: BLE001
                    st.error(str(err))

        st.info(
            "Notice the column names (e.g. `VIN`, `Battery_Number`) are **source-system names**. "
            "Open **Semantic Mapping** to connect them to ontology properties such as `Vehicle.vin`."
        )


def _store_working_mapping(mapping: dict) -> None:
    """Keep the in-progress mapping across Streamlit reruns."""
    st.session_state["working_mapping"] = mapping


def page_semantic_mapping():
    """Map source fields to ontology classes and properties."""
    st.title("Semantic Mapping")
    st.caption(
        "Connect each source field to an Ontology Class and Property. "
        "Mappings are saved as reusable JSON."
    )

    g = get_graph()
    mp.ensure_mappings_dir()
    sources = ds.list_source_files()
    if not sources:
        st.warning("Add a data source first (Data Sources page).")
        return

    class_names = [c["name"] for c in ge.list_classes(g)]
    if not class_names:
        st.warning("Create ontology classes first (Ontology Studio).")
        return

    top1, top2 = st.columns([1, 3])
    with top1:
        if st.button("Load example mappings"):
            paths = mp.seed_example_mappings(force=True)
            st.session_state.pop("working_mapping", None)
            st.session_state.pop("working_mapping_id", None)
            st.success(f"Wrote {len(paths)} example mapping file(s).")
            st.rerun()
    with top2:
        st.caption(
            "Examples map `VIN` / `vin` and `Battery_Number` / `battery_number` "
            "to the same ontology properties."
        )

    saved = mp.list_mappings()
    mode = st.radio(
        "Start from",
        ["Create new mapping", "Edit saved mapping"],
        horizontal=True,
        key="mapping_mode",
    )

    source_labels = [f"{s['name']} ({s['kind']})" for s in sources]
    source_by_label = dict(zip(source_labels, sources))

    if mode == "Edit saved mapping":
        if not saved:
            st.info("No saved mappings yet. Create one or click **Load example mappings**.")
            return
        saved_labels = [
            f"{m['name']} → {m['source_name']} ({m['field_count']} fields)"
            for m in saved
        ]
        pick = st.selectbox("Saved mapping", saved_labels, key="saved_mapping_pick")
        summary = saved[saved_labels.index(pick)]
        if st.session_state.get("working_mapping_id") != summary["id"]:
            st.session_state["working_mapping"] = mp.load_mapping(summary["id"])
            st.session_state["working_mapping_id"] = summary["id"]
        mapping = st.session_state["working_mapping"]
        default_source_idx = 0
        for i, s in enumerate(sources):
            if s["name"] == mapping.get("source_name"):
                default_source_idx = i
                break
        source_choice = st.selectbox(
            "Source file", source_labels, index=default_source_idx, key="map_source_edit"
        )
        mapping["name"] = st.text_input("Mapping name", value=mapping.get("name", ""))
    else:
        st.session_state["working_mapping_id"] = None
        source_choice = st.selectbox("Source file", source_labels, key="map_source_new")
        source = source_by_label[source_choice]
        default_name = f"Map {source['name']}"
        new_name = st.text_input("Mapping name", value=default_name, key="new_map_name")
        if (
            "working_mapping" not in st.session_state
            or st.session_state["working_mapping"].get("source_name") != source["name"]
            or st.session_state.get("mapping_mode_prev") == "Edit saved mapping"
        ):
            st.session_state["working_mapping"] = mp.empty_mapping(
                new_name, source["name"], source["path"]
            )
        mapping = st.session_state["working_mapping"]
        mapping["name"] = new_name

    st.session_state["mapping_mode_prev"] = mode
    source = source_by_label[source_choice]
    mapping["source_name"] = source["name"]
    mapping["source_path"] = source["path"]
    _store_working_mapping(mapping)

    try:
        df = ds.load_dataframe(source["path"])
        source_fields = [str(c) for c in df.columns]
    except Exception as err:  # noqa: BLE001
        st.error(f"Could not read source: {err}")
        return

    for warning in mp.validate_mapping_against_source(mapping, source_fields):
        st.warning(warning)

    already = {row["source_field"]: row for row in mapping.get("field_mappings", [])}

    tab_fields, tab_links, tab_saved = st.tabs(
        ["Field mappings", "Row relationships", "Saved mappings"]
    )

    with tab_fields:
        st.markdown("#### Map a source field")
        unmapped = [f for f in source_fields if f not in already]
        mapped = [f for f in source_fields if f in already]
        field_options = unmapped + mapped
        if not field_options:
            st.warning("This source has no fields.")
        else:
            selected_field = st.selectbox(
                "Source field",
                field_options,
                format_func=lambda f: f"{f} (mapped)" if f in already else f,
            )
            current = already.get(selected_field, {})
            cls_default = (
                class_names.index(current["ontology_class"])
                if current.get("ontology_class") in class_names
                else 0
            )
            ontology_class = st.selectbox(
                "Ontology Class", class_names, index=cls_default, key="map_class"
            )
            prop_options = mp.properties_for_class(g, ontology_class)
            if not prop_options:
                st.warning(
                    f"Class **{ontology_class}** has no properties yet. "
                    "Add them in Ontology Studio."
                )
            else:
                prop_names = [p["name"] for p in prop_options]
                prop_default = (
                    prop_names.index(current["ontology_property"])
                    if current.get("ontology_property") in prop_names
                    else 0
                )
                ontology_property = st.selectbox(
                    "Ontology Property",
                    prop_names,
                    index=prop_default,
                    format_func=lambda n: next(
                        p["label"] for p in prop_options if p["name"] == n
                    ),
                    key="map_prop",
                )
                prop_kind = next(
                    p["kind"] for p in prop_options if p["name"] == ontology_property
                )
                is_identifier = st.checkbox(
                    "Use as entity identifier (for unique resource URIs later)",
                    value=bool(current.get("is_identifier")),
                    help="Example: VIN identifies a Vehicle; Battery_Number identifies a Battery.",
                )
                c_add, c_remove = st.columns(2)
                if c_add.button("Save field mapping", type="primary"):
                    mp.upsert_field_mapping(
                        mapping,
                        selected_field,
                        ontology_class,
                        ontology_property,
                        prop_kind,
                        is_identifier,
                    )
                    _store_working_mapping(mapping)
                    st.success(
                        f"{selected_field} → {ontology_class}.{ontology_property}"
                    )
                    st.rerun()
                if selected_field in already and c_remove.button("Remove field mapping"):
                    mp.remove_field_mapping(mapping, selected_field)
                    _store_working_mapping(mapping)
                    st.rerun()

        st.markdown("#### Current field mappings")
        field_rows = mapping.get("field_mappings") or []
        if field_rows:
            st.dataframe(pd.DataFrame(field_rows), use_container_width=True)
        else:
            st.info("No field mappings yet. Map VIN → Vehicle.vin as a first example.")

    with tab_links:
        st.markdown("#### Relationships inside one source row")
        st.caption(
            "When a row contains identifiers for two classes, Graph Builder "
            "can create the Object Property link between them."
        )
        obj_props = ge.list_object_properties(g)
        if not obj_props:
            st.warning("No object properties in the ontology yet.")
        else:
            op_labels = [
                f"{p['name']} ({p['domain']} → {p['range']})" for p in obj_props
            ]
            op_choice = st.selectbox("Object Property", op_labels)
            op = obj_props[op_labels.index(op_choice)]
            if st.button("Add relationship rule"):
                mp.upsert_relationship_mapping(
                    mapping, op["name"], op["domain"], op["range"]
                )
                _store_working_mapping(mapping)
                st.success(f"Added {op['name']}")
                st.rerun()

        rel_rows = mapping.get("relationship_mappings") or []
        if rel_rows:
            st.dataframe(pd.DataFrame(rel_rows), use_container_width=True)
            for row in rel_rows:
                label = (
                    f"Remove {row['object_property']} "
                    f"({row['subject_class']} → {row['object_class']})"
                )
                btn_key = (
                    f"rm_rel_{row['object_property']}_"
                    f"{row['subject_class']}_{row['object_class']}"
                )
                if st.button(label, key=btn_key):
                    mp.remove_relationship_mapping(
                        mapping,
                        row["object_property"],
                        row["subject_class"],
                        row["object_class"],
                    )
                    _store_working_mapping(mapping)
                    st.rerun()
        else:
            st.info("Optional: add rules such as Vehicle hasBattery Battery.")

    with tab_saved:
        if saved:
            st.dataframe(pd.DataFrame(saved), use_container_width=True)
        else:
            st.info("No mappings saved on disk yet.")

    st.markdown("---")
    s1, s2, s3 = st.columns(3)
    with s1:
        if st.button("Save mapping to disk", type="primary"):
            try:
                path = mp.save_mapping(mapping)
                st.session_state["working_mapping_id"] = mapping["id"]
                _store_working_mapping(mapping)
                st.success(f"Saved `{path.name}`")
            except ValueError as err:
                st.error(str(err))
    with s2:
        st.download_button(
            "Download mapping JSON",
            data=json.dumps(mapping, indent=2),
            file_name=f"{mapping.get('id') or 'mapping'}.json",
            mime="application/json",
        )
    with s3:
        if mode == "Edit saved mapping" and st.button("Delete saved mapping"):
            try:
                mp.delete_mapping(mapping["id"])
                st.session_state.pop("working_mapping", None)
                st.session_state.pop("working_mapping_id", None)
                st.success("Deleted.")
                st.rerun()
            except ValueError as err:
                st.error(str(err))

    st.markdown("#### Mapping JSON preview")
    st.code(json.dumps(mapping, indent=2), language="json")


def page_graph_builder():
    """Generate RDF triples from mapping + source and store in Oxigraph."""
    st.title("Graph Builder")
    st.caption(
        "Read source data + ontology + mapping → mint resource URIs → "
        "create RDF triples with provenance → save Turtle → load Oxigraph."
    )

    g = get_graph()
    gb.ensure_graph_dirs()
    mp.ensure_mappings_dir()

    saved = mp.list_mappings()
    if not saved:
        st.warning("Save a semantic mapping first (or click Load example mappings).")
        if st.button("Load example mappings now"):
            mp.seed_example_mappings(force=True)
            st.rerun()
        return

    labels = [
        f"{m['name']} → {m['source_name']} ({m['field_count']} fields)"
        for m in saved
    ]
    choice = st.selectbox("Mapping to materialise", labels)
    summary = saved[labels.index(choice)]
    mapping = mp.load_mapping(summary["id"])

    st.markdown("#### Pipeline inputs")
    i1, i2, i3 = st.columns(3)
    i1.write(f"**Mapping:** `{mapping.get('name')}`")
    i2.write(f"**Source:** `{mapping.get('source_name')}`")
    i3.write(f"**Field rules:** {len(mapping.get('field_mappings') or [])}")

    clear_store = st.checkbox(
        "Clear Oxigraph store before load",
        value=True,
        help="Recommended while learning so each run is easy to inspect.",
    )

    if st.button("Generate Knowledge Graph", type="primary"):
        with st.spinner("Generating RDF triples and loading Oxigraph..."):
            try:
                result = gb.generate_knowledge_graph(
                    summary["id"],
                    ontology=g,
                    clear_store=clear_store,
                )
                # Refresh SHACL status for the Dashboard / Governance page
                try:
                    st.session_state["last_gov_result"] = gov.validate_data_graph()
                except Exception:  # noqa: BLE001
                    pass
                st.session_state["last_graph_result"] = result
                st.success(
                    f"Generated **{result['triples_generated']}** triples "
                    f"from **{result['records_processed']}** records."
                )
            except Exception as err:  # noqa: BLE001
                st.error(f"Graph generation failed: {err}")
                return

    result = st.session_state.get("last_graph_result") or gb.read_run_status()
    if not result:
        st.info("Choose a mapping and click **Generate Knowledge Graph**.")
        return

    st.markdown("#### Generation results")
    r1, r2, r3, r4, r5 = st.columns(5)
    r1.metric("Records processed", result.get("records_processed", 0))
    r2.metric("Successful records", result.get("successful_records", 0))
    r3.metric("Failed records", result.get("failed_records", 0))
    r4.metric("Triples generated", result.get("triples_generated", 0))
    r5.metric("Validation failures", result.get("validation_failures", 0))

    r6, r7, r8 = st.columns(3)
    r6.metric("Entities created", result.get("entities_created", 0))
    r7.metric("Relationships created", result.get("relationships_created", 0))
    r8.metric("Store triples", result.get("store_triples", 0))

    oxi = result.get("oxigraph") or {}
    st.markdown("#### Storage")
    st.write(
        f"Local Oxigraph store: `{'OK' if oxi.get('local_ok') else 'FAILED'}` "
        f"(`{oxi.get('local_store')}`)  \n"
        f"Docker Oxigraph HTTP: "
        f"{'OK' if oxi.get('remote_ok') else 'unavailable (optional)'}"
        + (f" — {oxi.get('remote_error')}" if oxi.get("remote_error") else "")
    )

    turtle_path = result.get("turtle_path")
    if turtle_path and Path(turtle_path).exists():
        ttl = Path(turtle_path).read_text(encoding="utf-8")
        st.download_button(
            "Download generated RDF Turtle",
            data=ttl,
            file_name=Path(turtle_path).name,
            mime="text/turtle",
        )
        st.markdown("#### Turtle preview")
        st.code("\n".join(ttl.splitlines()[:80]), language="turtle")

    msgs = result.get("validation_messages") or result.get("errors") or []
    if msgs:
        st.markdown("#### Validation / row issues")
        st.dataframe(pd.DataFrame({"message": msgs}), use_container_width=True)

    st.markdown("#### Quick SPARQL check (local store)")
    sample_q = (
        "PREFIX oo: <http://openontology.local/ontology/>\n"
        "PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>\n"
        "SELECT ?vehicle ?battery WHERE {\n"
        "  ?vehicle rdf:type oo:Vehicle .\n"
        "  ?vehicle oo:hasBattery ?battery .\n"
        "} LIMIT 10"
    )
    if st.button("Run sample query: vehicles with batteries"):
        try:
            rows = gb.run_sparql(sample_q)
            st.dataframe(pd.DataFrame(rows), use_container_width=True)
        except Exception as err:  # noqa: BLE001
            st.error(str(err))


def _type_color(entity_type: str) -> str:
    """Stable colours for explorer nodes by class name."""
    palette = {
        "Vehicle": "#2563eb",
        "Battery": "#059669",
        "EOLCase": "#d97706",
        "Recycler": "#7c3aed",
        "Retailer": "#db2777",
        "Certificate": "#0d9488",
        "Collection": "#64748b",
        "TransportProvider": "#ea580c",
    }
    return palette.get(entity_type, "#334155")


def render_instance_graph(edges: list[dict], focus_uri: str | None = None) -> str | None:
    """Build a PyVis HTML network from instance relationship edges."""
    if not edges:
        return None
    net = Network(height="480px", width="100%", bgcolor="#f8fafc", font_color="#0f172a")
    net.barnes_hut(gravity=-5000, spring_length=160)
    seen: set[str] = set()
    for edge in edges:
        for side, label_key, type_key in (
            ("source", "source_label", "source_type"),
            ("target", "target_label", "target_type"),
        ):
            uri = edge[side]
            if not uri or uri in seen:
                continue
            seen.add(uri)
            typ = edge.get(type_key) or ""
            color = "#f59e0b" if focus_uri and uri == focus_uri else _type_color(typ)
            net.add_node(
                uri,
                label=edge.get(label_key) or uri,
                title=f"{typ}: {uri}" if typ else uri,
                color=color,
                shape="dot",
                size=22 if focus_uri and uri == focus_uri else 16,
            )
        if edge.get("source") and edge.get("target"):
            net.add_edge(
                edge["source"],
                edge["target"],
                label=edge.get("property") or "",
                color="#94a3b8",
            )
    return net.generate_html(notebook=False)


def page_graph_explorer():
    """Browse entities, attributes and relationships."""
    st.title("Knowledge Graph Explorer")
    st.caption(
        "Browse instance entities stored in Oxigraph. "
        "Search by VIN, Battery ID or Case ID, then inspect attributes and links."
    )

    ready = oxigraph_ready()
    if ready is None:
        return
    if not ready:
        st.warning(
            "No instance graph found. Open **Graph Builder**, generate a knowledge graph, "
            "then return here."
        )
        return

    types = gb.list_entity_types()
    type_names = ["All types"] + [t["type"] for t in types]

    c1, c2, c3 = st.columns([2, 2, 1])
    with c1:
        type_choice = st.selectbox("Filter by entity type", type_names)
    with c2:
        search = st.text_input(
            "Search VIN / Battery ID / Case ID",
            placeholder="e.g. WBA8E9… or BAT-UK-1001 or EOL-2024-001",
        )
    with c3:
        limit = st.number_input("Limit", min_value=10, max_value=500, value=100, step=10)

    entity_type = None if type_choice == "All types" else type_choice
    entities = gb.list_entities(entity_type=entity_type, search=search, limit=int(limit))

    st.markdown("#### Entities")
    if not entities:
        st.info("No entities match this filter. Try clearing search or regenerating the graph.")
        return

    st.dataframe(pd.DataFrame(entities), use_container_width=True)

    labels = [f"{e['type']}: {e['label']}" for e in entities]
    pick = st.selectbox("Select an entity", labels)
    selected = entities[labels.index(pick)]
    details = gb.get_entity_details(selected["uri"])

    st.markdown(f"#### Entity detail — `{details['label']}`")
    st.write(f"**URI:** `{details['uri']}`")
    st.write(f"**Types:** {', '.join(details['types']) or '—'}")

    d1, d2 = st.columns(2)
    with d1:
        st.markdown("**Attributes**")
        if details["attributes"]:
            st.dataframe(pd.DataFrame(details["attributes"]), use_container_width=True)
        else:
            st.caption("No literal attributes.")
        st.markdown("**Outgoing relationships**")
        if details["outgoing"]:
            st.dataframe(pd.DataFrame(details["outgoing"]), use_container_width=True)
        else:
            st.caption("No outgoing links.")
    with d2:
        st.markdown("**Incoming relationships**")
        if details["incoming"]:
            st.dataframe(pd.DataFrame(details["incoming"]), use_container_width=True)
        else:
            st.caption("No incoming links.")

        connected = details["outgoing"] + details["incoming"]
        st.markdown("**Connected entities**")
        if connected:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "direction": "out" if row in details["outgoing"] else "in",
                            "property": row["property"],
                            "entity": row["label"],
                            "type": row["type"],
                        }
                        for row in connected
                    ]
                ),
                use_container_width=True,
            )

    st.markdown("#### Relationship map")
    view_mode = st.radio(
        "Graph view",
        ["Selected entity neighborhood", "All relationships (sample)"],
        horizontal=True,
    )
    if view_mode.startswith("Selected"):
        edges = gb.neighborhood_edges(selected["uri"])
    else:
        edges = gb.explorer_edges(limit=150)
    html = render_instance_graph(edges, focus_uri=selected["uri"])
    if html:
        st.components.v1.html(html, height=500, scrolling=True)
    else:
        st.info("No relationships to draw for this view.")


def page_sparql_query():
    """SPARQL editor against Oxigraph."""
    st.title("SPARQL Query")
    st.caption(
        "Query the Knowledge Graph with SPARQL. "
        "Start from an example, then edit the query."
    )

    ready = oxigraph_ready()
    if ready is None:
        return
    if not ready:
        st.warning(
            "No instance graph found. Generate one in **Graph Builder** first."
        )
        return

    example_names = list(gb.EXAMPLE_SPARQL_QUERIES.keys())
    example = st.selectbox("Beginner example", example_names)
    if "sparql_text" not in st.session_state:
        st.session_state["sparql_text"] = gb.EXAMPLE_SPARQL_QUERIES[example_names[0]]
    if st.button("Load example into editor"):
        st.session_state["sparql_text"] = gb.EXAMPLE_SPARQL_QUERIES[example]
        st.rerun()

    query = st.text_area("SPARQL editor", height=280, key="sparql_text")

    c1, c2 = st.columns([1, 3])
    with c1:
        run = st.button("Run query", type="primary")
    with c2:
        st.caption(f"Triples in store: **{gb.count_store_triples()}**")

    if run:
        try:
            rows = gb.run_sparql(query)
            st.success(f"{len(rows)} result row(s)")
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True)
            else:
                st.info("Query ran successfully but returned no rows.")
        except Exception as err:  # noqa: BLE001
            st.error(f"SPARQL error: {err}")

def page_data_governance():
    """SHACL validation and provenance."""
    st.title("Data Governance")
    st.caption(
        "Validate instance data with SHACL and review provenance for generated facts. "
        "Errors are shown in plain business language."
    )

    tab_rules, tab_validate, tab_prov = st.tabs(
        ["SHACL rules", "Validate graph", "Provenance"]
    )

    with tab_rules:
        st.markdown("#### Active business rules")
        try:
            st.dataframe(pd.DataFrame(gov.list_shapes_summary()), use_container_width=True)
        except Exception as err:  # noqa: BLE001
            st.error(str(err))
        st.write(f"Shapes file: `{SHACL_FILE}`")
        if SHACL_FILE.exists():
            st.download_button(
                "Download SHACL Turtle",
                data=SHACL_FILE.read_text(encoding="utf-8"),
                file_name=SHACL_FILE.name,
                mime="text/turtle",
            )
        st.markdown("#### Ontology mandatory flags (from Ontology Studio)")
        st.dataframe(
            pd.DataFrame(gov.ontology_mandatory_properties()),
            use_container_width=True,
        )
        st.info(
            "SHACL is the executable quality contract. "
            "`oo:mandatory` on the ontology is a design hint; SHACL enforces it on instances."
        )

    with tab_validate:
        if not (GRAPHS_DIR / "latest_instances.ttl").exists():
            st.warning("Generate a knowledge graph in **Graph Builder** first.")
        else:
            c1, c2 = st.columns(2)
            with c1:
                run_live = st.button("Validate current graph", type="primary")
            with c2:
                run_demo = st.button(
                    "Demo: missing battery ID failure",
                    help="Adds a temporary Battery without batteryId to a copy of the graph.",
                )

            result = None
            if run_live:
                with st.spinner("Running pySHACL..."):
                    result = gov.validate_data_graph()
            elif run_demo:
                with st.spinner("Building demo graph and validating..."):
                    result = gov.run_missing_battery_id_demo()
            else:
                result = st.session_state.get("last_gov_result") or gov.read_last_validation()

            if result:
                st.session_state["last_gov_result"] = result
                if result.get("demo"):
                    st.warning(result.get("demo_note") or "Demo validation")
                    st.write(f"Demo entity: `{result.get('demo_entity')}`")

                if result.get("conforms"):
                    st.success(
                        f"Graph conforms to SHACL "
                        f"({result.get('data_triples', 0)} triples checked)."
                    )
                else:
                    st.error(
                        f"{result.get('failure_count', 0)} validation failure(s) found."
                    )

                failures = result.get("failures") or []
                if failures:
                    st.markdown("#### Failures (business language)")
                    st.dataframe(pd.DataFrame(failures), use_container_width=True)
                    # Highlight missing battery ID if present
                    battery_fails = [
                        f
                        for f in failures
                        if f.get("property") == "batteryId"
                        or "battery ID" in (f.get("message") or "").lower()
                    ]
                    if battery_fails:
                        st.markdown("#### Missing battery ID detail")
                        for fail in battery_fails:
                            st.write(
                                f"- **{fail.get('entity_label')}**: {fail.get('message')} "
                                f"(`{fail.get('entity')}`)"
                            )

                with st.expander("Technical SHACL report"):
                    st.code(result.get("results_text") or "", language="text")

    with tab_prov:
        st.markdown("#### Provenance of generated facts")
        st.caption(
            "Each instance carries `dcterms:source`, `dcterms:created`, "
            "and `prov:wasGeneratedBy` from Graph Builder."
        )
        ready = oxigraph_ready()
        if ready is None:
            pass
        elif not ready:
            st.warning("No instance graph in Oxigraph yet.")
        else:
            prov_rows = gov.list_provenance()
            if prov_rows:
                st.dataframe(pd.DataFrame(prov_rows), use_container_width=True)
            else:
                st.info("No provenance rows found. Regenerate the graph in Graph Builder.")


def page_ai_assistant():
    """Natural language questions grounded in SPARQL / Oxigraph."""
    st.title("AI Knowledge Assistant")
    st.caption(
        "Ask business questions about the Automotive EOL graph. "
        "Answers are built from SPARQL results only — the model cannot invent facts."
    )

    ollama = ai.check_ollama()
    if ollama["available"]:
        st.success(
            f"Ollama available · model `{ollama['model']}` "
            f"({len(ollama.get('models') or [])} local model(s))"
        )
    else:
        st.warning(
            "Ollama is unavailable. The assistant still answers from SPARQL "
            "with deterministic wording."
            + (f" ({ollama.get('error')})" if ollama.get("error") else "")
        )

    ready = oxigraph_ready()
    if ready is None:
        return
    if not ready:
        st.error("No Knowledge Graph loaded. Generate one in **Graph Builder** first.")
        return

    if "ai_question_box" not in st.session_state:
        st.session_state["ai_question_box"] = ai.EXAMPLE_QUESTIONS[0]

    st.markdown("#### Example questions")
    cols = st.columns(2)
    for i, sample in enumerate(ai.EXAMPLE_QUESTIONS):
        if cols[i % 2].button(sample, key=f"ex_q_{i}"):
            st.session_state["ai_question_box"] = sample
            st.rerun()

    question = st.text_area("Your question", height=100, key="ai_question_box")
    use_ollama = st.checkbox(
        "Use Ollama to rephrase the answer (facts still come only from SPARQL)",
        value=ollama["available"],
        disabled=not ollama["available"],
    )

    if st.button("Ask the Knowledge Graph", type="primary"):
        with st.spinner("Running SPARQL" + (" + Ollama" if use_ollama else "") + "..."):
            result = ai.answer_question(question, use_ollama=use_ollama)
        st.session_state["ai_result"] = result

    result = st.session_state.get("ai_result")
    if not result:
        st.info("Choose an example or type a question, then click **Ask the Knowledge Graph**.")
        return

    if result.get("error"):
        st.error(result["error"])

    if result.get("answer"):
        st.markdown("#### Answer")
        st.write(result["answer"])
        st.caption(
            f"Answer source: **{result.get('answer_source')}** · "
            f"Intent: **{result.get('intent_label') or '—'}**"
        )

    st.markdown("#### Underlying graph evidence")
    e1, e2 = st.columns(2)
    with e1:
        st.markdown("**Entities used**")
        if result.get("entities"):
            st.dataframe(pd.DataFrame(result["entities"]), use_container_width=True)
        else:
            st.caption("None")
    with e2:
        st.markdown("**Relationships used**")
        if result.get("relationships"):
            st.dataframe(pd.DataFrame(result["relationships"]), use_container_width=True)
        else:
            st.caption("None")

    st.markdown("#### SPARQL result rows")
    if result.get("rows"):
        st.dataframe(pd.DataFrame(result["rows"]), use_container_width=True)
    else:
        st.caption("No rows returned.")

    with st.expander("SPARQL query executed"):
        st.code(result.get("sparql") or "", language="sparql")


# ---------------------------------------------------------------------------
# AI Business Discovery
# ---------------------------------------------------------------------------


def _discovery_status_badge(status: str) -> str:
    colours = {
        disc.STATUS_SUGGESTED: "🟠 Suggested",
        disc.STATUS_CONFIRMED: "🟢 Confirmed",
        disc.STATUS_REJECTED: "🔴 Rejected",
        disc.STATUS_OPEN: "🔵 Open question",
        "answered": "🟢 Answered",
        "skipped": "⚪ Skipped",
    }
    return colours.get(status or "", status or "—")


def _persist_discovery(project: dict) -> None:
    disc.save_project(project)
    st.session_state.discovery_project = project


def _load_discovery_into_session(project_id: str) -> None:
    st.session_state.discovery_project = disc.load_project(project_id)
    st.session_state.discovery_project_id = project_id


def _render_item_actions(project: dict, kind: str, item: dict, key_prefix: str) -> None:
    """Accept / Edit / Reject controls for one suggested concept."""
    c1, c2, c3 = st.columns(3)
    item_id = item.get("id") or ""
    with c1:
        if st.button("Accept", key=f"{key_prefix}_acc_{item_id}", disabled=not item_id):
            _persist_discovery(disc.set_item_status(project, kind, item_id, disc.STATUS_CONFIRMED))
            st.rerun()
    with c2:
        if st.button("Reject", key=f"{key_prefix}_rej_{item_id}", disabled=not item_id):
            _persist_discovery(disc.set_item_status(project, kind, item_id, disc.STATUS_REJECTED))
            st.rerun()
    with c3:
        with st.popover("Edit"):
            new_name = st.text_input("Name", value=item.get("name") or "", key=f"{key_prefix}_n_{item_id}")
            new_def = st.text_area(
                "Definition",
                value=item.get("definition") or "",
                key=f"{key_prefix}_d_{item_id}",
            )
            updates = {"name": new_name, "definition": new_def}
            if kind == "entity":
                updates["domain"] = st.text_input(
                    "Domain",
                    value=item.get("domain") or "",
                    key=f"{key_prefix}_dom_{item_id}",
                )
            if kind == "relationship":
                updates["cardinality"] = st.text_input(
                    "Cardinality",
                    value=item.get("cardinality") or "",
                    key=f"{key_prefix}_card_{item_id}",
                )
            if st.button("Save edit", key=f"{key_prefix}_save_{item_id}"):
                _persist_discovery(disc.edit_item(project, kind, item_id, updates))
                st.rerun()


def _field_help(key: str, *, widget_key: str | None = None) -> None:
    """Contextual help without nested expanders (checkbox + caption)."""
    help_row = ddocs.FIELD_HELP.get(key) or {}
    label = help_row.get("title") or "What should I enter?"
    show = st.checkbox(
        label,
        value=False,
        key=widget_key or f"help_{key}",
    )
    if show:
        st.caption(help_row.get("body") or "")
        if help_row.get("example"):
            st.caption(f"Example: {help_row['example']}")


def _render_template_downloads(*, key_prefix: str = "tmpl") -> None:
    st.markdown("#### Sample templates")
    st.caption(
        "The template is guidance only — it is **not** a mandatory input format. "
        "You can upload ordinary business documents instead."
    )
    templates = ddocs.list_templates()
    if not templates:
        st.warning("No templates found under data/templates/.")
        return
    for tmpl in templates:
        path = Path(tmpl["path"])
        label = tmpl["label"]
        st.download_button(
            label,
            data=path.read_bytes(),
            file_name=path.name,
            mime=(
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                if path.suffix.lower() == ".docx"
                else "text/markdown"
            ),
            key=f"{key_prefix}_{path.name}",
        )
    example_md = next(
        (t for t in templates if t["name"].endswith(".md") and t["kind"] == "example"),
        None,
    )
    if example_md:
        # Checkbox (not expander) so this works inside outer expanders / tabs safely
        if st.checkbox(
            "Preview completed Automotive Vehicle Inventory example",
            value=False,
            key=f"{key_prefix}_preview_example",
        ):
            st.markdown(Path(example_md["path"]).read_text(encoding="utf-8"))


def _render_upload_guidance() -> None:
    st.markdown("### What documents can I upload?")
    for item in ddocs.UPLOAD_GUIDANCE["what_to_upload"]:
        st.markdown(f"- {item}")
    st.markdown("### What makes a good input?")
    st.write("Useful documents describe:")
    for item in ddocs.UPLOAD_GUIDANCE["what_makes_good_input"]:
        st.markdown(f"- {item}")
    st.info(ddocs.UPLOAD_GUIDANCE["incomplete_ok"])


def _attach_uploaded_files(project: dict, uploads) -> dict:
    for up in uploads or []:
        path = ddocs.save_discovery_upload(up.name, up.getvalue())
        text = ddocs.extract_text(path)
        project = disc.attach_document(
            project, path=path, original_name=up.name, extracted_text=text
        )
    return project


def _render_create_project_wizard() -> None:
    st.markdown("### Create New Project")
    st.write(
        "You do not need ontology terminology. Choose how you want to start — "
        "you can add documents or refine the problem later."
    )
    mode = st.radio(
        "Starting option",
        options=["documents", "problem"],
        format_func=lambda m: (
            "Option A — I have business documents"
            if m == "documents"
            else "Option B — I only have a business problem"
        ),
        horizontal=False,
        key="disc_start_mode",
    )
    if mode == "documents":
        st.write(
            "I already have business requirements, process documents, data dictionaries, "
            "business definitions or other supporting information."
        )
        _render_template_downloads(key_prefix="doc_tmpl")
        _render_upload_guidance()
        st.markdown("#### Upload checklist (does not block you)")
        st.dataframe(
            pd.DataFrame(
                [
                    {"step": "Document uploaded", "status": "Pending"},
                    {"step": "Content extracted", "status": "Pending"},
                    {"step": "Business problem identified", "status": "Pending"},
                    {"step": "Key concepts identified", "status": "After analysis"},
                    {"step": "Missing information identified", "status": "After analysis"},
                    {"step": "User review pending", "status": "Yes"},
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
        name = st.text_input(
            "Project name",
            value="Vehicle Inventory Optimisation",
            key="doc_name",
        )
        _field_help("project_name", widget_key="doc_help_name")
        area = st.selectbox(
            "Business area",
            options=ddocs.BUSINESS_AREA_OPTIONS,
            index=0,
            key="doc_area",
        )
        if area.startswith("Other"):
            area = st.text_input("Business area (custom)", key="doc_area_custom")
        _field_help("business_area", widget_key="doc_help_area")
        problem = st.text_area(
            "Business problem (optional now — can come from documents)",
            height=100,
            key="doc_problem",
            placeholder="If the documents already state the problem, you can leave a short summary here.",
        )
        _field_help("business_problem", widget_key="doc_help_problem")
        outcome = st.text_input("What would you like to achieve? (optional)", key="doc_outcome")
        _field_help("expected_outcome", widget_key="doc_help_outcome")
        context = st.text_area("Additional information (optional)", height=80, key="doc_context")
        _field_help("additional_context", widget_key="doc_help_context")
        uploads = st.file_uploader(
            "Upload business documents (multiple allowed)",
            type=["csv", "json", "xlsx", "xls", "txt", "md", "docx"],
            accept_multiple_files=True,
            key="doc_uploads",
        )
        st.caption("Supported: CSV, JSON, Excel, text, Markdown, Word (.docx). Template not required.")
        if st.button("Create project from documents", type="primary"):
            if not uploads and not problem.strip():
                st.error("Upload at least one document or enter a short business problem.")
            else:
                project = disc.empty_project(
                    name,
                    problem or "Business problem to be refined from uploaded documents.",
                    business_domain=area or "",
                    expected_outcome=outcome or "",
                    additional_context=context or "",
                    start_mode="documents",
                )
                project = _attach_uploaded_files(project, uploads)
                disc.save_project(project)
                st.session_state.discovery_project = project
                st.session_state.discovery_project_id = project["id"]
                st.success(f"Created `{project['id']}`. Next: run AI analysis.")
                st.rerun()
    else:
        st.write(
            "I am starting a new project. I know the business problem, but I have not yet "
            "defined the business processes, entities or relationships."
        )
        _render_template_downloads(key_prefix="prob_tmpl")
        name = st.text_input("Project name", value="Vehicle Inventory Optimisation", key="prob_name")
        _field_help("project_name", widget_key="prob_help_name")
        area_sel = st.selectbox(
            "Business area",
            options=ddocs.BUSINESS_AREA_OPTIONS,
            index=0,
            key="prob_area",
        )
        area = (
            st.text_input("Business area (custom)", key="prob_area_custom")
            if area_sel.startswith("Other")
            else area_sel
        )
        _field_help("business_area", widget_key="prob_help_area")
        problem = st.text_area(
            "Describe the business problem",
            height=140,
            key="prob_problem",
            placeholder=ddocs.FIELD_HELP["business_problem"]["example"],
        )
        _field_help("business_problem", widget_key="prob_help_problem")
        outcome = st.text_input(
            "What would you like to achieve?",
            value="Reduce delivery delays, improve stock allocation and avoid excess inventory.",
            key="prob_outcome",
        )
        _field_help("expected_outcome", widget_key="prob_help_outcome")
        context = st.text_area("Additional information (optional)", height=80, key="prob_context")
        _field_help("additional_context", widget_key="prob_help_context")
        st.markdown("#### Supporting documents (optional)")
        st.caption("You can add these later. You do not need entities, attributes or rules yet.")
        uploads = st.file_uploader(
            "Optional supporting files",
            type=["csv", "json", "xlsx", "xls", "txt", "md", "docx"],
            accept_multiple_files=True,
            key="prob_uploads",
        )
        if st.button(
            "Analyse My Business Problem",
            type="primary",
            disabled=not problem.strip(),
        ):
            project = disc.empty_project(
                name,
                problem,
                business_domain=area or "",
                expected_outcome=outcome or "",
                additional_context=context or "",
                start_mode="problem",
            )
            project = _attach_uploaded_files(project, uploads)
            with st.spinner("Assessing your input and drafting suggestions…"):
                analysis = disc.analyse_project(project, use_ollama=True)
                project = disc.apply_analysis(project, analysis)
            disc.save_project(project)
            st.session_state.discovery_project = project
            st.session_state.discovery_project_id = project["id"]
            st.success("Project created and analysed. Review AI suggestions next.")
            st.rerun()


def page_ai_business_discovery():
    """Guided BA discovery: problem → gaps → conversation → review → OWL."""
    st.title("AI Business Discovery")
    st.caption(
        "Create an ontology-ready business model without RDF/OWL expertise. "
        f"**{disc.AI_DISCLAIMER}**"
    )

    if "discovery_project" not in st.session_state:
        st.session_state.discovery_project = None

    # Resume controls in an expander; create wizard stays outside to avoid nested expanders
    existing = disc.list_projects()
    with st.expander("Resume a saved draft", expanded=False):
        if existing:
            st.dataframe(pd.DataFrame(existing), use_container_width=True, hide_index=True)
            ids = [p["id"] for p in existing]
            pick = st.selectbox("Resume project", options=[""] + ids, format_func=lambda x: x or "—")
            c1, c2 = st.columns(2)
            with c1:
                if pick and st.button("Load selected project"):
                    _load_discovery_into_session(pick)
                    st.rerun()
            with c2:
                if st.session_state.discovery_project and st.button("Close current project"):
                    st.session_state.discovery_project = None
                    st.rerun()
        else:
            st.caption("No saved discovery projects yet.")

    project = st.session_state.discovery_project
    if not project:
        _render_create_project_wizard()
        st.info("Create or resume a project to continue guided discovery.")
        return

    if st.button("Save draft now"):
        disc.save_project(project)
        st.success("Draft saved. You can resume later from the project list.")

    analysed = bool(project.get("analysis_meta", {}).get("analysed_at"))
    stages = [
        "1 Input",
        "2 Analyse",
        "3 Gaps",
        "4 Discover",
        "5 Domains",
        "6 Review",
        "7 JSON",
        "8 Generate",
        "9 Validate",
        "10 Versions",
    ]
    st.markdown(
        " → ".join(
            f"**{s}**" if (i == 0 or (i >= 1 and analysed)) else s for i, s in enumerate(stages)
        )
    )

    meta = project.get("analysis_meta") or {}
    o1, o2, o3, o4 = st.columns(4)
    o1.metric("Lifecycle", project.get("lifecycle_status", disc.LIFE_DRAFT))
    o2.metric("Version", project.get("version", 1))
    outstanding = disc.review_summary(project)["outstanding"]
    o3.metric("Open questions", outstanding["open_questions"])
    o4.metric("Suggested entities", outstanding["suggested_entities"])
    if meta.get("error"):
        st.warning(meta["error"])
    st.caption(
        f"Start mode: `{project.get('start_mode') or 'problem'}` · "
        f"Analysis: `{meta.get('source') or 'not run'}` · "
        f"Model: `{meta.get('model') or '—'}`"
    )

    (
        tab_input,
        tab_assess,
        tab_discover,
        tab_domains,
        tab_review,
        tab_generate,
    ) = st.tabs(
        [
            "Input & documents",
            "AI assessment",
            "Discovery chat",
            "Domains & entities",
            "Business model review",
            "Generate & validate",
        ]
    )

    with tab_input:
        st.subheader("Project input")
        st.caption("Edit anytime. Adding documents does not erase previous answers.")
        name = st.text_input("Project name", value=project["project"].get("name") or "")
        _field_help("project_name", widget_key="live_help_name")
        area = st.text_input(
            "Business area",
            value=project["project"].get("businessDomain") or "",
        )
        _field_help("business_area", widget_key="live_help_area")
        problem = st.text_area(
            "Business problem",
            value=project["project"].get("businessProblem") or "",
            height=140,
        )
        _field_help("business_problem", widget_key="live_help_problem")
        outcome = st.text_input(
            "What would you like to achieve?",
            value=project["project"].get("expectedOutcome") or "",
        )
        _field_help("expected_outcome", widget_key="live_help_outcome")
        context = st.text_area(
            "Additional information",
            value=project["project"].get("additionalContext") or "",
            height=80,
        )
        _field_help("additional_context", widget_key="live_help_context")
        if st.button("Save input changes"):
            _persist_discovery(
                disc.update_project_fields(
                    project,
                    name=name,
                    business_domain=area,
                    business_problem=problem,
                    expected_outcome=outcome,
                    additional_context=context,
                )
            )
            st.rerun()

        st.markdown("#### Supporting documents")
        _render_template_downloads(key_prefix="live_tmpl")
        if st.checkbox("Show upload guidance", value=False, key="live_upload_guide"):
            _render_upload_guidance()
        uploads = st.file_uploader(
            "Add more documents",
            type=["csv", "json", "xlsx", "xls", "txt", "md", "docx"],
            accept_multiple_files=True,
            key="live_doc_uploads",
        )
        if st.button("Attach uploads") and uploads:
            project = _attach_uploaded_files(project, uploads)
            _persist_discovery(project)
            st.rerun()
        docs = project.get("documents") or []
        if docs:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "name": d.get("name"),
                            "chars": d.get("extracted_chars"),
                            "status": d.get("status"),
                            "attached_at": d.get("attached_at"),
                        }
                        for d in docs
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
        st.markdown("#### Upload checklist")
        st.dataframe(
            pd.DataFrame(disc.upload_checklist_view(project)),
            use_container_width=True,
            hide_index=True,
        )
        if st.checkbox("Show business glossary (simple language)", value=False, key="live_glossary"):
            for key in (
                "business_entity",
                "attribute",
                "relationship",
                "business_rule",
                "lifecycle",
                "business_process",
            ):
                help_row = ddocs.FIELD_HELP[key]
                st.markdown(f"**{key.replace('_', ' ').title()}** — {help_row['body']}")
                st.caption(f"Example: {help_row['example']}")

    with tab_assess:
        st.subheader("AI input assessment & completeness")
        use_ollama = st.checkbox("Use Ollama if available", value=True, key="assess_ollama")
        if st.button("Analyse My Business Problem", type="primary", key="assess_run"):
            with st.spinner("Assessing available and missing information…"):
                analysis = disc.analyse_project(project, use_ollama=use_ollama)
                project = disc.apply_analysis(project, analysis)
                _persist_discovery(project)
            st.success("Assessment updated — AI suggestions remain unconfirmed.")
            st.rerun()

        st.markdown("#### Input completeness dashboard")
        dash = disc.completeness_dashboard(project)
        st.dataframe(pd.DataFrame(dash), use_container_width=True, hide_index=True)
        blockers = [r for r in dash if r.get("blocks_reliable_generation")]
        if blockers:
            st.warning(
                "These items should be addressed before reliable ontology generation:\n"
                + "\n".join(f"- {b['area']}: {b['detail']}" for b in blockers)
            )
        else:
            st.caption(
                "Optional gaps (rules, ownership, source systems) can remain open for later review."
            )

        if not analysed:
            st.info("Run analysis to separate explicit facts, AI suggestions and missing information.")
        else:
            assess = project.get("inputAssessment") or disc.build_input_assessment(project)
            st.markdown("#### A. Information explicitly provided")
            for line in assess.get("explicit") or ["(none)"]:
                st.markdown(f"- {line}")
            st.markdown("#### B. AI-generated suggestions")
            st.caption(disc.AI_DISCLAIMER)
            for line in assess.get("suggested") or ["(none yet)"]:
                st.markdown(f"- {line}")
            st.markdown("#### C. Missing information")
            for line in assess.get("missing") or ["(none flagged)"]:
                st.markdown(f"- {line}")
            st.markdown("#### D. Conflicting information")
            for line in assess.get("conflicting") or ["(none detected)"]:
                st.markdown(f"- {line}")
            st.markdown("#### E. Unknown information")
            for line in assess.get("unknown") or ["(none marked unknown)"]:
                st.markdown(f"- {line}")

            st.markdown("#### Dynamic guidance — what AI discovered")
            st.markdown("**Business problem understood**")
            st.write(project["project"].get("businessProblem") or "—")
            st.markdown("**Potential business capabilities**")
            for cap in project.get("capabilities") or []:
                if cap.get("status") != disc.STATUS_REJECTED:
                    st.markdown(f"- {cap.get('name')} — {cap.get('definition') or ''}")
            st.markdown("**Potential business entities**")
            for ent in project.get("entities") or []:
                if ent.get("status") != disc.STATUS_REJECTED:
                    st.markdown(
                        f"- {_discovery_status_badge(ent.get('status'))} **{ent.get('name')}** — "
                        f"{ent.get('definition') or ''}"
                    )
            st.markdown("**Information still required**")
            for q in disc.next_open_questions(project, limit=8):
                st.markdown(f"- {q.get('question')}")
            st.info(
                "These are initial AI suggestions based on your description. Please review them. "
                "You can accept, edit or reject them. The application will use your feedback "
                "to improve the business model."
            )

            st.markdown("#### Smart input suggestions (from your problem text)")
            for block in project.get("collectionSuggestions") or []:
                st.markdown(f"**{block.get('theme')}**")
                for q in block.get("questions") or []:
                    st.markdown(f"- {q}")

            gaps = project.get("gapAnalysis") or []
            if gaps:
                st.markdown("#### Gap analysis table")
                st.dataframe(pd.DataFrame(gaps), use_container_width=True, hide_index=True)

    with tab_discover:
        st.subheader("Guided discovery questions")
        st.caption(
            "A few questions at a time. You can answer, pick a suggestion, say you don't know, "
            "or skip. Unknown answers stay open and do not block progress."
        )

        with st.expander("Conversation", expanded=True):
            for turn in project.get("conversation") or []:
                role = turn.get("role") or "assistant"
                label = "You" if role == "user" else "AI Business Analyst"
                st.markdown(f"**{label}:** {turn.get('text')}")

        questions = disc.next_open_questions(project, limit=3)
        if not questions:
            st.success("No open discovery questions right now. Review domains/entities or add a note.")
        for q in questions:
            st.markdown("---")
            st.markdown(
                f"{_discovery_status_badge(q.get('status'))} **{q.get('priority')}** · "
                f"{'Mandatory' if q.get('mandatory') else 'Optional'} · "
                f"Concept: `{q.get('concept')}`"
            )
            st.write(q.get("question"))
            st.caption(f"Why it matters: {q.get('why')}")
            example = q.get("example") or (
                "Example: Yes — VIN is used as the unique identifier across plants and retailers."
                if "vin" in (q.get("question") or "").lower()
                else "Example: describe the business practice in one or two sentences."
            )
            st.caption(f"Example answer: {example}")
            suggestions = q.get("suggested_answers") or []
            chosen = ""
            if suggestions:
                chosen = st.selectbox(
                    "Or select a suggested answer",
                    options=[""] + suggestions,
                    key=f"sug_{q.get('id')}",
                    format_func=lambda x: x or "— write my own below —",
                )
            ans = st.text_area(
                "Your answer (or different answer)",
                key=f"ans_{q.get('id')}",
                height=80,
            )
            b1, b2, b3 = st.columns(3)
            with b1:
                if st.button("Submit answer", key=f"sub_{q.get('id')}"):
                    project = disc.answer_question(
                        project, q["id"], answer=(ans or "").strip() or chosen
                    )
                    project = disc.refresh_gap_analysis(project)
                    project["inputAssessment"] = disc.build_input_assessment(project)
                    _persist_discovery(project)
                    st.rerun()
            with b2:
                if st.button("I don't know", key=f"unk_{q.get('id')}"):
                    project = disc.answer_question(project, q["id"], mark_unknown=True)
                    project["inputAssessment"] = disc.build_input_assessment(project)
                    _persist_discovery(project)
                    st.rerun()
            with b3:
                if st.button("Skip for now", key=f"skip_{q.get('id')}"):
                    project = disc.answer_question(project, q["id"], skip=True)
                    _persist_discovery(project)
                    st.rerun()

        st.markdown("#### Add information")
        note = st.text_input(
            "Additional note (e.g. “Yes, but we also need Market”)",
            key="disc_user_note",
        )
        if st.button("Add to discovery") and note.strip():
            project = disc.add_user_note(project, note)
            project["inputAssessment"] = disc.build_input_assessment(project)
            _persist_discovery(project)
            st.rerun()

        if st.button("Refresh gap analysis"):
            project = disc.refresh_gap_analysis(project)
            project["inputAssessment"] = disc.build_input_assessment(project)
            _persist_discovery(project)
            st.rerun()

    with tab_domains:
        st.subheader("Stage 5 — Domains & entities")
        st.caption("Domains reflect capabilities and ownership — not applications or databases.")

        left, right = st.columns(2)
        with left:
            st.markdown("### Domains")
            for dom in project.get("domains") or []:
                if dom.get("status") == disc.STATUS_REJECTED:
                    continue
                st.markdown(
                    f"**{dom.get('name')}** · {_discovery_status_badge(dom.get('status'))}"
                )
                st.write(dom.get("definition") or "")
                if dom.get("rationale"):
                    st.caption(f"Why separate: {dom.get('rationale')}")
                if dom.get("ownership"):
                    st.caption(f"Ownership: {dom.get('ownership')}")
                subs = dom.get("subdomains") or []
                if subs:
                    st.write(
                        "Sub-domains: "
                        + ", ".join(
                            f"{s.get('name')} ({s.get('status')})"
                            if isinstance(s, dict)
                            else str(s)
                            for s in subs
                        )
                    )
                _render_item_actions(project, "domain", dom, "dom")
                rename_to = st.text_input(
                    "Rename domain",
                    value="",
                    key=f"rename_{dom.get('id')}",
                    placeholder="New name",
                )
                if rename_to.strip() and st.button("Apply rename", key=f"rn_{dom.get('id')}"):
                    _persist_discovery(disc.rename_domain(project, dom["id"], rename_to.strip()))
                    st.rerun()

            # Merge UI
            active_domains = [
                d for d in project.get("domains") or [] if d.get("status") != disc.STATUS_REJECTED
            ]
            if len(active_domains) >= 2:
                st.markdown("#### Merge domains")
                keep = st.selectbox(
                    "Keep",
                    active_domains,
                    format_func=lambda d: d.get("name"),
                    key="merge_keep",
                )
                drop = st.selectbox(
                    "Merge into keep (reject)",
                    [d for d in active_domains if d.get("id") != keep.get("id")],
                    format_func=lambda d: d.get("name"),
                    key="merge_drop",
                )
                if st.button("Merge"):
                    _persist_discovery(disc.merge_domains(project, keep["id"], drop["id"]))
                    st.rerun()

        with right:
            st.markdown("### Entities")
            for ent in project.get("entities") or []:
                if ent.get("status") == disc.STATUS_REJECTED:
                    continue
                st.markdown(
                    f"**{ent.get('name')}** · {_discovery_status_badge(ent.get('status'))} · "
                    f"Domain: `{ent.get('domain') or '—'}`"
                )
                st.write(ent.get("definition") or "")
                attrs = ent.get("attributes") or []
                if attrs:
                    st.dataframe(pd.DataFrame(attrs), use_container_width=True, hide_index=True)
                _render_item_actions(project, "entity", ent, "ent")
                domain_names = [
                    d.get("name")
                    for d in project.get("domains") or []
                    if d.get("status") != disc.STATUS_REJECTED
                ]
                if domain_names:
                    move_to = st.selectbox(
                        "Move to domain",
                        [""] + domain_names,
                        key=f"move_{ent.get('id')}",
                    )
                    if move_to and st.button("Move", key=f"mvbtn_{ent.get('id')}"):
                        _persist_discovery(disc.move_entity_domain(project, ent["id"], move_to))
                        st.rerun()

            st.markdown("### Relationships")
            for rel in project.get("relationships") or []:
                if rel.get("status") == disc.STATUS_REJECTED:
                    continue
                st.markdown(
                    f"**{rel.get('source')}** —*{rel.get('relationship')}*→ **{rel.get('target')}** · "
                    f"{_discovery_status_badge(rel.get('status'))} · "
                    f"card: `{rel.get('cardinality') or '?'}`"
                )
                st.caption(rel.get("definition") or "")
                _render_item_actions(project, "relationship", rel, "rel")

    with tab_review:
        st.subheader("Stage 6 — Business model review")
        summary = disc.review_summary(project)
        st.markdown("#### A. Business overview")
        st.json(
            {
                "problem": (summary["project"] or {}).get("businessProblem"),
                "objectives": [
                    {"name": o.get("name"), "status": o.get("status")}
                    for o in summary["objectives"]
                ],
                "capabilities": [
                    {"name": c.get("name"), "status": c.get("status")}
                    for c in summary["capabilities"]
                ],
                "expected_outcome": (summary["project"] or {}).get("expectedOutcome"),
            }
        )
        st.markdown("#### B–F. Domains, entities, relationships, lifecycle, rules")
        st.write(
            f"Status counts — domains: {summary['status_counts']['domains']} · "
            f"entities: {summary['status_counts']['entities']} · "
            f"relationships: {summary['status_counts']['relationships']}"
        )
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "entity": e.get("name"),
                        "definition": e.get("definition"),
                        "domain": e.get("domain"),
                        "status": e.get("status"),
                        "attrs": len(e.get("attributes") or []),
                    }
                    for e in summary["entities"]
                    if e.get("status") != disc.STATUS_REJECTED
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
        st.markdown("#### G. Open questions & assumptions")
        for q in summary["openQuestions"]:
            st.markdown(f"- 🔵 {q.get('question')} _(priority {q.get('priority')})_")
        for a in summary["assumptions"]:
            if a.get("status") != disc.STATUS_REJECTED:
                st.markdown(
                    f"- {_discovery_status_badge(a.get('status'))} Assumption: **{a.get('name')}** — "
                    f"{a.get('definition')}"
                )
        st.info(
            f"Outstanding: {summary['outstanding']['open_questions']} open questions, "
            f"{summary['outstanding']['suggested_entities']} suggested entities, "
            f"{summary['outstanding']['suggested_domains']} suggested domains. "
            "No completion percentage — resolve outstanding items explicitly."
        )

        st.markdown("#### Stage 7 — Intermediate JSON")
        model = disc.intermediate_business_model(project)
        schema = disc.validate_draft_schema(project)
        if schema["ok"]:
            st.success("Draft JSON schema OK")
        else:
            st.error("Schema issues: " + "; ".join(schema["errors"]))
        st.json(model)
        st.download_button(
            "Download intermediate business model JSON",
            data=json.dumps(model, indent=2),
            file_name=f"{project['id']}_business_model.json",
            mime="application/json",
        )

    with tab_generate:
        st.subheader("Stages 8–10 — Validate, generate OWL, version")
        if st.button("Run business-model validation"):
            report = disc.validate_business_model(project)
            project = copy_discovery_project(project)
            project["validation_report"] = report
            _persist_discovery(project)
            st.rerun()

        report = project.get("validation_report")
        if report:
            st.markdown("#### Validation report")
            st.write(report.get("note"))
            c1, c2, c3 = st.columns(3)
            c1.metric("Technical errors", len(report.get("technical_errors") or []))
            c2.metric("Business warnings", len(report.get("business_warnings") or []))
            c3.metric("Unresolved questions", len(report.get("unresolved_questions") or []))
            if report.get("technical_errors"):
                st.error("\n".join(f"• {e}" for e in report["technical_errors"]))
            if report.get("business_warnings"):
                st.warning("\n".join(f"• {w}" for w in report["business_warnings"]))
            if report.get("unresolved_questions"):
                st.info("Open questions:\n" + "\n".join(f"• {q}" for q in report["unresolved_questions"]))
            if report.get("ok_technical") and not report.get("ok_for_publish"):
                st.caption(
                    "Technical checks can pass while business review is still incomplete — "
                    "do not treat this as automatic approval."
                )

        only_confirmed = st.checkbox("Commit only confirmed concepts", value=True)
        st.caption(
            "Confirm entities (and attributes you need) in Domains & entities before generating OWL."
        )
        if st.button("Generate ontology (RDF/OWL)", type="primary"):
            try:
                project = disc.commit_to_ontology(project, only_confirmed=only_confirmed)
                _persist_discovery(project)
                st.success(
                    f"Wrote `{project.get('committed_ontology_path')}`. "
                    "Inspect in Ontology Studio (load that Turtle if needed)."
                )
                st.rerun()
            except ValueError as err:
                st.error(str(err))

        if project.get("committed_ontology_path"):
            st.write(f"Committed file: `{project['committed_ontology_path']}`")
            try:
                ttl = Path(project["committed_ontology_path"]).read_text(encoding="utf-8")
                st.download_button(
                    "Download generated Turtle",
                    data=ttl,
                    file_name=Path(project["committed_ontology_path"]).name,
                    mime="text/turtle",
                )
            except OSError:
                pass
            if st.button("Mark published"):
                try:
                    _persist_discovery(disc.publish_project(project))
                    st.rerun()
                except ValueError as err:
                    st.error(str(err))

        st.markdown("#### Version management")
        reason = st.text_input("Reason for new version", value="Business model changed")
        if st.button("Create new draft version"):
            _persist_discovery(disc.bump_version(project, reason))
            st.rerun()
        if project.get("versions"):
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "version": v.get("version"),
                            "at": v.get("at"),
                            "reason": v.get("reason"),
                            "status": v.get("lifecycle_status"),
                        }
                        for v in project["versions"]
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
        if project.get("changeHistory"):
            with st.expander("Change history"):
                st.json(project["changeHistory"][-30:])


def copy_discovery_project(project: dict) -> dict:
    return json.loads(json.dumps(project))


# ---------------------------------------------------------------------------
# Navigation
# ---------------------------------------------------------------------------


def main():
    st.sidebar.title(APP_NAME)
    st.sidebar.caption(APP_TAGLINE)

    page = st.sidebar.radio(
        "Navigate",
        [
            "Dashboard",
            "AI Business Discovery",
            "Ontology Studio",
            "Data Sources",
            "Semantic Mapping",
            "Graph Builder",
            "Knowledge Graph Explorer",
            "SPARQL Query",
            "Data Governance",
            "AI Knowledge Assistant",
        ],
    )

    st.sidebar.markdown("---")
    st.sidebar.caption(f"v{APP_VERSION} · Automotive ontology demo")

    if page == "Dashboard":
        page_dashboard()
    elif page == "AI Business Discovery":
        page_ai_business_discovery()
    elif page == "Ontology Studio":
        page_ontology_studio()
    elif page == "Data Sources":
        page_data_sources()
    elif page == "Semantic Mapping":
        page_semantic_mapping()
    elif page == "Graph Builder":
        page_graph_builder()
    elif page == "Knowledge Graph Explorer":
        page_graph_explorer()
    elif page == "SPARQL Query":
        page_sparql_query()
    elif page == "Data Governance":
        page_data_governance()
    elif page == "AI Knowledge Assistant":
        page_ai_assistant()


if __name__ == "__main__":
    main()
