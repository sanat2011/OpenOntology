"""
Data Sources helpers — Milestone 2.

Load CSV/JSON business files, save uploads, and describe source fields.
No ontology mapping happens here (that is Milestone 3).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from config import SAMPLES_DIR, UPLOADS_DIR

SUPPORTED_SUFFIXES = {".csv", ".json"}


def ensure_data_dirs() -> None:
    """Create sample and upload folders if they are missing."""
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


def _safe_stem(name: str) -> str:
    """Turn an upload filename into a safe disk name."""
    stem = Path(name).stem
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "upload"
    return clean[:80]


def list_source_files() -> list[dict[str, Any]]:
    """
    List available source files from samples/ and uploads/.
    Returns metadata only (does not load full tables).
    """
    ensure_data_dirs()
    rows: list[dict[str, Any]] = []
    for folder, kind in ((SAMPLES_DIR, "sample"), (UPLOADS_DIR, "upload")):
        for path in sorted(folder.iterdir()):
            if not path.is_file():
                continue
            if path.suffix.lower() not in SUPPORTED_SUFFIXES:
                continue
            if path.name.startswith("."):
                continue
            rows.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "kind": kind,
                    "format": path.suffix.lower().lstrip("."),
                    "size_bytes": path.stat().st_size,
                    "modified": datetime.fromtimestamp(
                        path.stat().st_mtime, tz=timezone.utc
                    ).isoformat(),
                }
            )
    return rows


def load_dataframe(path: Path | str) -> pd.DataFrame:
    """Load a CSV or JSON file into a pandas DataFrame."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(path)
    if suffix == ".json":
        with path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
        # Accept a list of objects or {"records": [...]}
        if isinstance(payload, dict) and "records" in payload:
            payload = payload["records"]
        if not isinstance(payload, list):
            raise ValueError("JSON must be a list of objects (or {\"records\": [...]}).")
        return pd.json_normalize(payload)
    raise ValueError(f"Unsupported file type: {suffix}")


def source_field_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Build a field catalogue: name, dtype, non-null count, sample values."""
    rows = []
    for col in df.columns:
        series = df[col]
        non_null = series.dropna()
        samples = [str(v) for v in non_null.head(3).tolist()]
        rows.append(
            {
                "field": col,
                "dtype": str(series.dtype),
                "non_null": int(series.notna().sum()),
                "nulls": int(series.isna().sum()),
                "unique": int(series.nunique(dropna=True)),
                "examples": ", ".join(samples),
            }
        )
    return pd.DataFrame(rows)


def source_metadata(path: Path | str, df: pd.DataFrame | None = None) -> dict[str, Any]:
    """Return basic source metadata for the UI."""
    path = Path(path)
    if df is None:
        df = load_dataframe(path)
    return {
        "name": path.name,
        "path": str(path),
        "format": path.suffix.lower().lstrip("."),
        "size_bytes": path.stat().st_size if path.exists() else 0,
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "fields": list(df.columns.astype(str)),
    }


def save_upload(filename: str, raw_bytes: bytes) -> Path:
    """
    Save an uploaded CSV/JSON into data/uploads/.
    Returns the saved path.
    """
    ensure_data_dirs()
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError("Only .csv and .json uploads are supported.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    target = UPLOADS_DIR / f"{_safe_stem(filename)}_{stamp}{suffix}"
    target.write_bytes(raw_bytes)
    # Quick parse check so we fail early on broken files
    load_dataframe(target)
    return target


def delete_upload(path: Path | str) -> None:
    """Delete a file only if it lives under the uploads folder."""
    path = Path(path).resolve()
    uploads = UPLOADS_DIR.resolve()
    if path.parent != uploads:
        raise ValueError("Only uploaded files can be deleted (not built-in samples).")
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ValueError("Unsupported file type.")
    path.unlink(missing_ok=True)
