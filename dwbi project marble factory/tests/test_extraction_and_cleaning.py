"""Unit and integration tests for JSON extraction, credential filtering, cleaning, and PDF processing."""

from __future__ import annotations

import csv
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pymupdf

from src.extraction.json_extractor import extract_json_backup, strip_sensitive_fields
from src.extraction.json_inspector import inspect_json_backup, write_inventory_reports
from src.extraction.pdf_processor import process_historical_pdf, summarize_verification_csv
from src.transformation.cleaning import (
    canonical_match_key,
    parse_normalized_date,
    parse_pkr_amount,
    standardize_unit,
)
from src.validation.rules import preserve_without_imputation, validate_non_negative_decimal


def test_strip_sensitive_fields_and_security_collection(tmp_path: Path) -> None:
    sample_backup = {
        "users": [{"id": 1, "username": "admin", "password_hash": "hash123"}],
        "customers": [
            {
                "id": "C-1",
                "name": "Ali Marble Traders",
                "auth_token": "secret-token",
                "city": "Lahore",
            }
        ],
    }
    json_file = tmp_path / "sample_backup.json"
    json_file.write_text(json.dumps(sample_backup), encoding="utf-8")

    # Inspector must flag sensitive fields without exposing values
    report = inspect_json_backup(json_file)
    assert report.total_collections == 2
    assert "customers.auth_token" in report.excluded_sensitive_fields
    assert "users.password_hash" in report.excluded_sensitive_fields

    # Extractor must skip security collection entirely and strip auth_token from customers
    staging_dir = tmp_path / "staging"
    rejected_dir = tmp_path / "rejected"
    results = extract_json_backup(json_file, staging_dir, rejected_dir)

    by_col = {r.collection_name: r for r in results}
    assert by_col["users"].skipped_security_collection is True
    assert by_col["users"].extracted_count == 0
    assert by_col["customers"].extracted_count == 1
    assert "auth_token" in by_col["customers"].stripped_fields

    staged_lines = (staging_dir / "raw_json_customers.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(staged_lines) == 1
    parsed = json.loads(staged_lines[0])
    assert "auth_token" not in parsed["payload"]
    assert parsed["payload"]["name"] == "Ali Marble Traders"
    assert parsed["is_synthetic"] is False


def test_write_inventory_reports(tmp_path: Path) -> None:
    sample_backup = {
        "products": [
            {"id": "P1", "name": "Ziarat White", "unit": "sqft", "price": 450},
            {"id": "P2", "name": "Black Gold", "unit": "rft", "price": 220},
        ],
        "sales_invoices": [
            {"id": "INV1", "customer_id": "C1", "date": "2026-10-01", "total": 9000}
        ],
    }
    json_file = tmp_path / "backup.json"
    json_file.write_text(json.dumps(sample_backup), encoding="utf-8")

    md_out = tmp_path / "reports" / "inventory.md"
    json_out = tmp_path / "reports" / "inventory.json"
    report = write_inventory_reports(json_file, md_out, json_out)

    assert report.total_records == 3
    assert md_out.exists()
    assert json_out.exists()
    md_text = md_out.read_text(encoding="utf-8")
    assert "Ziarat White" in md_text
    assert "`products`" in md_text


def test_strip_sensitive_fields_nested() -> None:
    cleaned, stripped = strip_sensitive_fields(
        {
            "id": 10,
            "nested": {"api_key": "123", "phone": "0300-0000000"},
            "items": [{"password": "abc", "qty": 5}],
        }
    )
    assert cleaned == {"id": 10, "nested": {"phone": "0300-0000000"}, "items": [{"qty": 5}]}
    assert stripped == ["items[].password", "nested.api_key"]


def test_unit_preservation_and_cleaning_helpers() -> None:
    assert standardize_unit("Sq.Ft") == ("SQFT", "area")
    assert standardize_unit("Running Feet") == ("RFT", "linear")
    assert standardize_unit("meters") == ("MTR", "linear")
    assert standardize_unit("pieces") == ("PCS", "count")

    assert parse_normalized_date("2026-11-15T10:30:00Z") == date(2026, 11, 15)
    assert parse_normalized_date("15/11/2026") == date(2026, 11, 15)
    assert parse_pkr_amount("PKR 12,500.50") == Decimal("12500.50")
    assert canonical_match_key("  Ali   Marble & Tiles ") == "alimarbletiles"

    dec, err = validate_non_negative_decimal("-100", "amount_pkr")
    assert dec == Decimal("-100")
    assert err is not None and "negative" in err

    imp = preserve_without_imputation(None)
    assert imp.is_imputed is False
    assert imp.imputation_method is None


def test_pdf_batch_processor_generates_images_csv_and_review(tmp_path: Path) -> None:
    pdf_path = tmp_path / "register_sample.pdf"
    doc = pymupdf.open()
    for i in range(1, 4):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 100), f"Register Page {i} - Sample Header", fontsize=14)
        # Draw a long horizontal line to exercise crossing-mark filter
        page.draw_line((50, 200), (500, 200), color=(0, 0, 0), width=2)
    doc.save(str(pdf_path))
    doc.close()

    out_csv = tmp_path / "processed" / "candidates.csv"
    review_md = tmp_path / "reports" / "review.md"
    img_dir = tmp_path / "images"

    pages = process_historical_pdf(
        pdf_path=pdf_path,
        output_csv=out_csv,
        review_report_md=review_md,
        image_dir=img_dir,
        batch_pages=2,
        dpi=100,
    )

    assert len(pages) == 3
    assert out_csv.exists()
    assert review_md.exists()
    for p in pages:
        assert Path(p.raw_image_path).exists()
        assert Path(p.processed_image_path).exists()
        assert p.verification_status == "PENDING_MANUAL_VERIFICATION"

    counts = summarize_verification_csv(out_csv)
    assert counts == {"PENDING_MANUAL_VERIFICATION": 3}

    with out_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 3
    assert rows[0]["source_system"] == "historical_urdu_register_pdf"
    assert rows[0]["source_page"] == "1"
