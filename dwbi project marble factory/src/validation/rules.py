"""Business validation rules and missing-value policy for Marble Factory DWBI."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any


@dataclass(frozen=True)
class ImputedValue:
    """Represents a field value alongside explicit imputation lineage."""

    original_value: Any
    final_value: Any
    is_imputed: bool
    imputation_method: str | None


@dataclass(frozen=True)
class ValidationIssue:
    """Structured record of a data quality correction or rejection."""

    source_collection: str
    source_record_reference: str
    field_name: str
    issue_type: str
    severity: str  # INFO | WARNING | REJECTED
    original_value: str | None
    corrected_value: str | None
    notes: str


def validate_non_negative_decimal(
    value: Any,
    field_name: str,
    allow_null: bool = True,
) -> tuple[Decimal | None, str | None]:
    """Validate and coerce a monetary or quantity value to Decimal without fabrication."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        if allow_null:
            return None, None
        return None, f"{field_name} is missing and cannot be null"

    cleaned = str(value).replace(",", "").replace("PKR", "").replace("Rs.", "").replace("Rs", "").strip()
    try:
        dec = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None, f"{field_name} has invalid numeric value: {value!r}"

    if dec < Decimal("0"):
        return dec, f"{field_name} is negative ({dec})"
    return dec, None


def preserve_without_imputation(value: Any) -> ImputedValue:
    """Enforce strict non-fabrication policy for dates, IDs, names, and financial facts."""
    return ImputedValue(
        original_value=value,
        final_value=value,
        is_imputed=False,
        imputation_method=None,
    )
