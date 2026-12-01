"""JSON backup inspection, schema inventory, data dictionary, and profiling module."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SENSITIVE_FIELD_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"password", re.IGNORECASE),
    re.compile(r"passwd", re.IGNORECASE),
    re.compile(r"pwd", re.IGNORECASE),
    re.compile(r"secret", re.IGNORECASE),
    re.compile(r"token", re.IGNORECASE),
    re.compile(r"salt", re.IGNORECASE),
    re.compile(r"auth", re.IGNORECASE),
    re.compile(r"credential", re.IGNORECASE),
    re.compile(r"username", re.IGNORECASE),
    re.compile(r"user_name", re.IGNORECASE),
    re.compile(r"api_key", re.IGNORECASE),
    re.compile(r"pin_hash", re.IGNORECASE),
)

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})?)?$")
DMY_DATE_RE = re.compile(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$")


def is_sensitive_field(field_name: str) -> bool:
    """Return True if a field name looks like authentication/credential data."""
    return any(pattern.search(field_name) for pattern in SENSITIVE_FIELD_PATTERNS)


@dataclass
class FieldProfile:
    """Field-level statistics and metadata for a JSON collection."""

    field_name: str
    data_types: list[str]
    total_records: int
    present_count: int
    null_or_empty_count: int
    null_pct: float
    distinct_count: int
    is_sensitive: bool
    detected_format: str
    sample_values: list[str] = field(default_factory=list)


@dataclass
class CollectionProfile:
    """Collection-level profiling summary."""

    collection_name: str
    record_count: int
    candidate_primary_keys: list[str]
    duplicate_id_count: int
    candidate_foreign_keys: list[str]
    fields: list[FieldProfile]


@dataclass
class JsonInventoryReport:
    """Complete structural inventory and quality profile of a JSON backup."""

    source_file: str
    inspected_at_utc: str
    top_level_type: str
    top_level_metadata_keys: list[str]
    total_collections: int
    total_records: int
    collections: list[CollectionProfile]
    relationships: list[dict[str, str]]
    excluded_sensitive_fields: list[str]


def _classify_scalar(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _detect_string_format(samples: list[str]) -> str:
    if not samples:
        return "unknown"
    if all(ISO_DATE_RE.match(s) for s in samples):
        return "iso_datetime_or_date"
    if all(DMY_DATE_RE.match(s) for s in samples):
        return "dmy_or_mdy_date"
    if any(u in " ".join(samples).lower() for u in ("sqft", "sq.ft", "rft", "pcs", "piece", "meter", "mtr", "kg")):
        return "measurement_or_unit_text"
    return "free_text"


def _flatten_sample(value: Any, max_len: int = 60) -> str:
    text = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
    return text if len(text) <= max_len else f"{text[: max_len - 3]}..."


def _extract_collections(raw_data: Any) -> tuple[list[str], dict[str, list[dict[str, Any]]]]:
    """Separate metadata keys from list-of-dict collections in the root JSON object."""
    metadata_keys: list[str] = []
    collections: dict[str, list[dict[str, Any]]] = {}

    if isinstance(raw_data, dict):
        for key, value in raw_data.items():
            if isinstance(value, list):
                dict_rows = [row for row in value if isinstance(row, dict)]
                if dict_rows or len(value) == 0:
                    collections[key] = dict_rows
                else:
                    metadata_keys.append(key)
            elif isinstance(value, dict) and all(isinstance(v, dict) for v in value.values()) and value:
                collections[key] = [
                    {"_map_key": k, **v} for k, v in value.items()
                ]
            else:
                metadata_keys.append(key)
    elif isinstance(raw_data, list):
        collections["root_records"] = [row for row in raw_data if isinstance(row, dict)]

    return metadata_keys, collections


def inspect_json_backup(json_path: Path) -> JsonInventoryReport:
    """Inspect a factory JSON backup file without modifying it."""
    if not json_path.exists():
        raise FileNotFoundError(f"JSON backup not found at: {json_path}")

    with json_path.open("r", encoding="utf-8") as fh:
        raw_data = json.load(fh)

    metadata_keys, collections = _extract_collections(raw_data)
    collection_profiles: list[CollectionProfile] = []
    excluded_sensitive: set[str] = set()

    for col_name, rows in collections.items():
        record_count = len(rows)
        all_fields: list[str] = []
        seen_fields: set[str] = set()
        for row in rows:
            for k in row.keys():
                if k not in seen_fields:
                    seen_fields.add(k)
                    all_fields.append(k)

        field_profiles: list[FieldProfile] = []
        candidate_pks: list[str] = []
        candidate_fks: list[str] = []
        duplicate_id_count = 0

        for fld in all_fields:
            sensitive = is_sensitive_field(fld)
            if sensitive:
                excluded_sensitive.add(f"{col_name}.{fld}")

            types_counter: Counter[str] = Counter()
            present_count = 0
            null_or_empty = 0
            distinct_vals: set[str] = set()
            non_empty_strings: list[str] = []
            samples: list[str] = []
            raw_id_values: list[str] = []

            for row in rows:
                if fld in row:
                    present_count += 1
                val = row.get(fld)
                types_counter[_classify_scalar(val)] += 1
                if val is None or (isinstance(val, str) and val.strip() == ""):
                    null_or_empty += 1
                else:
                    serialized = json.dumps(val, sort_keys=True, ensure_ascii=False) if isinstance(val, (dict, list)) else str(val)
                    distinct_vals.add(serialized)
                    raw_id_values.append(serialized)
                    if isinstance(val, str) and len(non_empty_strings) < 25:
                        non_empty_strings.append(val.strip())
                    if not sensitive and len(samples) < 3 and serialized not in samples:
                        samples.append(_flatten_sample(val))

            if sensitive:
                samples = ["[REDACTED_CREDENTIAL]"]

            lower_fld = fld.lower()
            if record_count > 0 and lower_fld in {"id", "_id", f"{col_name.rstrip('s').lower()}_id"}:
                candidate_pks.append(fld)
                duplicate_id_count = len(raw_id_values) - len(set(raw_id_values))
            elif lower_fld.endswith("_id") or lower_fld.endswith("id") and lower_fld != "paid":
                if lower_fld not in {"id", "_id"}:
                    candidate_fks.append(fld)

            detected_fmt = (
                _detect_string_format(non_empty_strings)
                if "string" in types_counter
                else "/".join(sorted(k for k in types_counter if k != "null")) or "null"
            )
            null_pct = round((null_or_empty / record_count * 100.0), 2) if record_count else 0.0

            field_profiles.append(
                FieldProfile(
                    field_name=fld,
                    data_types=sorted(types_counter.keys()),
                    total_records=record_count,
                    present_count=present_count,
                    null_or_empty_count=null_or_empty,
                    null_pct=null_pct,
                    distinct_count=len(distinct_vals),
                    is_sensitive=sensitive,
                    detected_format=detected_fmt,
                    sample_values=samples,
                )
            )

        if not candidate_pks:
            for fp in field_profiles:
                if (
                    fp.field_name.lower().endswith("id")
                    and fp.null_or_empty_count == 0
                    and fp.distinct_count == record_count
                    and record_count > 0
                ):
                    candidate_pks.append(fp.field_name)

        collection_profiles.append(
            CollectionProfile(
                collection_name=col_name,
                record_count=record_count,
                candidate_primary_keys=candidate_pks,
                duplicate_id_count=duplicate_id_count,
                candidate_foreign_keys=candidate_fks,
                fields=field_profiles,
            )
        )

    relationships = _infer_relationships(collection_profiles)
    total_records = sum(cp.record_count for cp in collection_profiles)

    return JsonInventoryReport(
        source_file=str(json_path),
        inspected_at_utc=datetime.now(timezone.utc).isoformat(),
        top_level_type=type(raw_data).__name__,
        top_level_metadata_keys=metadata_keys,
        total_collections=len(collection_profiles),
        total_records=total_records,
        collections=collection_profiles,
        relationships=relationships,
        excluded_sensitive_fields=sorted(excluded_sensitive),
    )


def _infer_relationships(profiles: list[CollectionProfile]) -> list[dict[str, str]]:
    """Infer candidate foreign-key relationships across collections."""
    col_names = {p.collection_name.lower(): p.collection_name for p in profiles}
    relations: list[dict[str, str]] = []
    for cp in profiles:
        for fk in cp.candidate_foreign_keys:
            stem = re.sub(r"_?id$", "", fk.lower())
            target = None
            for candidate in (stem, f"{stem}s", f"{stem}es", f"{stem[:-1]}ies" if stem.endswith("y") else ""):
                if candidate and candidate in col_names:
                    target = col_names[candidate]
                    break
            relations.append(
                {
                    "from_collection": cp.collection_name,
                    "foreign_key_field": fk,
                    "inferred_target_collection": target or "unresolved_manual_check",
                }
            )
    return relations


def render_inventory_markdown(report: JsonInventoryReport) -> str:
    """Render a Markdown inventory, data dictionary, and profiling report."""
    lines: list[str] = [
        "# Source B: JSON Backup Schema Inventory & Profiling Report",
        "",
        f"- **Source File:** `{report.source_file}`",
        f"- **Inspected At (UTC):** `{report.inspected_at_utc}`",
        f"- **Top-Level Type:** `{report.top_level_type}`",
        f"- **Total Collections:** {report.total_collections}",
        f"- **Total Records:** {report.total_records}",
        "",
        "## 1. Security & Credential Exclusion Audit",
        "",
    ]

    if report.excluded_sensitive_fields:
        lines.append("The following sensitive/credential fields were detected and **excluded** from analytical ingestion:")
        lines.append("")
        for fld in report.excluded_sensitive_fields:
            lines.append(f"- `{fld}`")
    else:
        lines.append("No credential fields matched automated patterns (manual review still recommended before loading).")

    lines.extend([
        "",
        "## 2. Collection-Wise Record Count Summary",
        "",
        "| Collection | Record Count | Candidate Primary Key(s) | Duplicate IDs | Candidate Foreign Key(s) |",
        "|---|---:|---|---:|---|",
    ])

    for cp in report.collections:
        pks = ", ".join(f"`{k}`" for k in cp.candidate_primary_keys) or "—"
        fks = ", ".join(f"`{k}`" for k in cp.candidate_foreign_keys) or "—"
        lines.append(f"| `{cp.collection_name}` | {cp.record_count} | {pks} | {cp.duplicate_id_count} | {fks} |")

    lines.extend([
        "",
        "## 3. Candidate Relationships",
        "",
        "| From Collection | Foreign Key Field | Inferred Target Collection |",
        "|---|---|---|",
    ])
    for rel in report.relationships:
        lines.append(
            f"| `{rel['from_collection']}` | `{rel['foreign_key_field']}` | `{rel['inferred_target_collection']}` |"
        )

    lines.extend(["", "## 4. Field-Level Data Dictionary", ""])
    for cp in report.collections:
        lines.append(f"### `{cp.collection_name}` ({cp.record_count} records)")
        lines.append("")
        lines.append("| Field | Types | Null/Empty | Null % | Distinct | Format | Sensitive | Samples |")
        lines.append("|---|---|---:|---:|---:|---|---|---|")
        for fp in cp.fields:
            types_str = ", ".join(fp.data_types)
            samples_str = "; ".join(fp.sample_values).replace("|", "\\|")
            lines.append(
                f"| `{fp.field_name}` | {types_str} | {fp.null_or_empty_count} | "
                f"{fp.null_pct:.2f}% | {fp.distinct_count} | `{fp.detected_format}` | "
                f"{'YES (Excluded)' if fp.is_sensitive else 'No'} | {samples_str} |"
            )
        lines.append("")

    return "\n".join(lines)


def write_inventory_reports(
    json_path: Path,
    markdown_out: Path,
    json_out: Path,
) -> JsonInventoryReport:
    """Inspect the JSON backup and persist both Markdown and JSON reports."""
    report = inspect_json_backup(json_path)
    markdown_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.parent.mkdir(parents=True, exist_ok=True)

    markdown_out.write_text(render_inventory_markdown(report), encoding="utf-8")
    json_out.write_text(json.dumps(asdict(report), indent=2, ensure_ascii=False), encoding="utf-8")
    return report
