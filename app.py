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
    except Exception:  # noqa: BLE001
        store_triples = 0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Ontology Classes", stats["classes"])
    c2.metric("Object Properties", stats["object_properties"])
    c3.metric("Datatype Properties", stats["datatype_properties"])
    c4.metric("Data Sources", len(sources))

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
    c8.metric(
        "Latest generation",
        (last_run or {}).get("status", "Not run"),
    )

    st.metric("Triples in Oxigraph store", store_triples)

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

    if not gb.ensure_store_has_data():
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

    if not gb.ensure_store_has_data():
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
        if not gb.ensure_store_has_data():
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

    if not gb.ensure_store_has_data():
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
# Navigation
# ---------------------------------------------------------------------------


def main():
    st.sidebar.title(APP_NAME)
    st.sidebar.caption(APP_TAGLINE)

    page = st.sidebar.radio(
        "Navigate",
        [
            "Dashboard",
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
    st.sidebar.caption(f"v{APP_VERSION} · Automotive Battery EOL demo")

    if page == "Dashboard":
        page_dashboard()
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
