"""Safe, immutable JSON backup extractor with credential filtering and lineage tracking."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from src.extraction.json_inspector import _extract_collections, is_sensitive_field

EXCLUDED_SECURITY_COLLECTIONS: frozenset[str] = frozenset(
    {
        "users",
        "user_accounts",
        "auth",
        "authentication",
        "sessions",
        "roles",
        "permissions",
        "credentials",
        "login_history",
        "tokens",
    }
)


class ExtractedJsonRecord(BaseModel):
    """Validated envelope preserving raw lineage for every extracted JSON record."""

    source_system: str = Field(default="desktop_app_json")
    source_file: str
    source_collection: str
    source_record_reference: str
    extraction_timestamp: str
    record_hash: str
    is_synthetic: bool = Field(default=False)
    data_type: str = Field(default="actual")
    payload: dict[str, Any]


@dataclass
class ExtractionCollectionResult:
    """Extraction summary for a single JSON collection."""

    collection_name: str
    total_source_records: int
    extracted_count: int
    rejected_count: int
    skipped_security_collection: bool
    stripped_fields: list[str]
    staging_file: str | None
    rejected_file: str | None


def strip_sensitive_fields(record: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Remove credential and authentication fields recursively from a record."""
    cleaned: dict[str, Any] = {}
    stripped: list[str] = []

    for key, value in record.items():
        if is_sensitive_field(key):
            stripped.append(key)
            continue
        if isinstance(value, dict):
            nested_clean, nested_stripped = strip_sensitive_fields(value)
            cleaned[key] = nested_clean
            stripped.extend(f"{key}.{nf}" for nf in nested_stripped)
        elif isinstance(value, list):
            new_list: list[Any] = []
            for item in value:
                if isinstance(item, dict):
                    item_clean, item_stripped = strip_sensitive_fields(item)
                    new_list.append(item_clean)
                    stripped.extend(f"{key}[].{nf}" for nf in item_stripped)
                else:
                    new_list.append(item)
            cleaned[key] = new_list
        else:
            cleaned[key] = value

    return cleaned, sorted(set(stripped))


def _resolve_record_ref(record: dict[str, Any], idx: int) -> str:
    for key in ("id", "_id", "invoice_no", "invoice_number", "code", "reference", "_map_key"):
        if key in record and record[key] not in (None, ""):
            return f"{key}:{record[key]}"
    return f"index:{idx}"


def _compute_record_hash(collection_name: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        {"collection": collection_name, "payload": payload},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def extract_json_backup(
    json_path: Path,
    staging_dir: Path,
    rejected_dir: Path,
) -> list[ExtractionCollectionResult]:
    """Extract all non-security collections from the immutable JSON backup."""
    if not json_path.exists():
        raise FileNotFoundError(f"JSON backup not found at: {json_path}")

    with json_path.open("r", encoding="utf-8") as fh:
        raw_data = json.load(fh)

    _, collections = _extract_collections(raw_data)
    staging_dir.mkdir(parents=True, exist_ok=True)
    rejected_dir.mkdir(parents=True, exist_ok=True)

    extracted_at = datetime.now(timezone.utc).isoformat()
    results: list[ExtractionCollectionResult] = []

    for col_name, rows in collections.items():
        if col_name.lower() in EXCLUDED_SECURITY_COLLECTIONS:
            results.append(
                ExtractionCollectionResult(
                    collection_name=col_name,
                    total_source_records=len(rows),
                    extracted_count=0,
                    rejected_count=0,
                    skipped_security_collection=True,
                    stripped_fields=["*"],
                    staging_file=None,
                    rejected_file=None,
                )
            )
            continue

        valid_envelopes: list[dict[str, Any]] = []
        rejected_rows: list[dict[str, Any]] = []
        stripped_all: set[str] = set()

        for idx, row in enumerate(rows):
            if not isinstance(row, dict):
                rejected_rows.append(
                    {
                        "source_collection": col_name,
                        "source_index": idx,
                        "error": f"Expected JSON object, got {type(row).__name__}",
                        "raw_preview": str(row)[:200],
                    }
                )
                continue

            sanitized, stripped = strip_sensitive_fields(row)
            stripped_all.update(stripped)
            ref = _resolve_record_ref(sanitized, idx)
            rec_hash = _compute_record_hash(col_name, sanitized)

            try:
                envelope = ExtractedJsonRecord(
                    source_file=json_path.name,
                    source_collection=col_name,
                    source_record_reference=ref,
                    extraction_timestamp=extracted_at,
                    record_hash=rec_hash,
                    payload=sanitized,
                )
                valid_envelopes.append(envelope.model_dump())
            except ValidationError as exc:
                rejected_rows.append(
                    {
                        "source_collection": col_name,
                        "source_index": idx,
                        "source_record_reference": ref,
                        "error": str(exc),
                    }
                )

        safe_name = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in col_name.lower())
        staging_file = staging_dir / f"raw_json_{safe_name}.jsonl"
        with staging_file.open("w", encoding="utf-8") as out_fh:
            for item in valid_envelopes:
                out_fh.write(json.dumps(item, ensure_ascii=False) + "\n")

        rejected_file_str: str | None = None
        if rejected_rows:
            rejected_file = rejected_dir / f"rejected_json_{safe_name}.jsonl"
            with rejected_file.open("w", encoding="utf-8") as rej_fh:
                for rej in rejected_rows:
                    rej_fh.write(json.dumps(rej, ensure_ascii=False) + "\n")
            rejected_file_str = str(rejected_file)

        results.append(
            ExtractionCollectionResult(
                collection_name=col_name,
                total_source_records=len(rows),
                extracted_count=len(valid_envelopes),
                rejected_count=len(rejected_rows),
                skipped_security_collection=False,
                stripped_fields=sorted(stripped_all),
                staging_file=str(staging_file),
                rejected_file=rejected_file_str,
            )
        )

    return results
