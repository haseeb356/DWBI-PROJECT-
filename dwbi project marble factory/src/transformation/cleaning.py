"""Data cleaning, date/currency/unit standardization, and deduplication helpers."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

# Canonical unit mapping: preserves physical dimension differences!
# Never converts sqft <-> rft <-> meters <-> pieces automatically.
UNIT_CANONICAL_MAP: dict[str, tuple[str, str]] = {
    "sqft": ("SQFT", "area"),
    "sq.ft": ("SQFT", "area"),
    "sq ft": ("SQFT", "area"),
    "sft": ("SQFT", "area"),
    "square feet": ("SQFT", "area"),
    "square foot": ("SQFT", "area"),
    "rft": ("RFT", "linear"),
    "r.ft": ("RFT", "linear"),
    "running feet": ("RFT", "linear"),
    "running foot": ("RFT", "linear"),
    "ft": ("FT", "linear"),
    "feet": ("FT", "linear"),
    "m": ("MTR", "linear"),
    "mtr": ("MTR", "linear"),
    "meter": ("MTR", "linear"),
    "meters": ("MTR", "linear"),
    "sqm": ("SQM", "area"),
    "sq.m": ("SQM", "area"),
    "pcs": ("PCS", "count"),
    "pc": ("PCS", "count"),
    "piece": ("PCS", "count"),
    "pieces": ("PCS", "count"),
    "nos": ("PCS", "count"),
    "slab": ("SLAB", "count"),
    "slabs": ("SLAB", "count"),
    "box": ("BOX", "package"),
    "boxes": ("BOX", "package"),
    "ton": ("TON", "weight"),
    "tons": ("TON", "weight"),
    "kg": ("KG", "weight"),
}

DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d-%m-%y",
    "%d/%m/%y",
    "%m/%d/%Y",
)

WHITESPACE_RE = re.compile(r"\s+")


def normalize_text_name(raw_name: Any) -> str:
    """Clean whitespace and normalize casing for matching without losing readability."""
    if raw_name is None:
        return ""
    collapsed = WHITESPACE_RE.sub(" ", str(raw_name)).strip()
    return collapsed


def canonical_match_key(raw_name: Any) -> str:
    """Generate a lowercase alphanumeric key for entity deduplication/matching."""
    cleaned = normalize_text_name(raw_name).lower()
    return re.sub(r"[^a-z0-9]+", "", cleaned)


def standardize_unit(raw_unit: Any) -> tuple[str | None, str | None]:
    """Return (standardized_unit_code, unit_dimension) while preserving incompatible units."""
    if raw_unit is None:
        return None, None
    key = normalize_text_name(raw_unit).lower()
    if not key:
        return None, None
    if key in UNIT_CANONICAL_MAP:
        return UNIT_CANONICAL_MAP[key]
    return key.upper(), "other"


def parse_normalized_date(raw_value: Any) -> date | None:
    """Parse common ISO and Pakistani DD/MM/YYYY date formats into a Python date."""
    if raw_value is None:
        return None
    if isinstance(raw_value, datetime):
        return raw_value.date()
    if isinstance(raw_value, date):
        return raw_value

    text = str(raw_value).strip()
    if not text:
        return None

    # Handle ISO strings with timezone suffix
    iso_candidate = text.rstrip("Z")
    if "+" in iso_candidate and "T" in iso_candidate:
        iso_candidate = iso_candidate.split("+", 1)[0]
    try:
        return datetime.fromisoformat(iso_candidate).date()
    except ValueError:
        pass

    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_pkr_amount(raw_value: Any) -> Decimal | None:
    """Normalize PKR currency strings or numbers into Decimal(18, 2) compatible values."""
    if raw_value is None:
        return None
    if isinstance(raw_value, Decimal):
        return raw_value
    if isinstance(raw_value, (int, float)):
        return Decimal(str(raw_value))

    cleaned = (
        str(raw_value)
        .replace(",", "")
        .replace("PKR", "")
        .replace("pkr", "")
        .replace("Rs.", "")
        .replace("Rs", "")
        .strip()
    )
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None
