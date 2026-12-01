"""Main CLI entrypoint for the Marble Factory DWBI platform."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.config.db import build_engine, check_connection, ensure_schemas
from src.config.settings import get_settings
from src.extraction.json_extractor import extract_json_backup
from src.extraction.json_inspector import write_inventory_reports
from src.extraction.pdf_processor import process_historical_pdf


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="marble-factory-dwbi",
        description="Rana Abdullah Siddique Marble Factory - DWBI & ETL CLI",
    )
    parser.add_argument(
        "command",
        choices=["check-env", "init-db", "inspect-json", "extract-json", "process-pdf"],
        help="Pipeline action to execute.",
    )
    parser.add_argument(
        "--json-path",
        type=Path,
        default=None,
        help="Override path to the desktop application JSON backup.",
    )
    parser.add_argument(
        "--pdf-path",
        type=Path,
        default=None,
        help="Path to a historical CamScanner PDF inside data/raw/historical_registers/.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = get_settings()

    if args.command == "check-env":
        print(f"Project Root : {settings.paths.project_root}")
        print(f"JSON Backup  : {settings.paths.raw_json_path} (exists={settings.paths.raw_json_path.exists()})")
        print(f"PDF Dir      : {settings.paths.historical_pdf_dir} (exists={settings.paths.historical_pdf_dir.exists()})")
        ok, msg = check_connection(settings.db)
        print(f"PostgreSQL   : {msg}")
        return 0 if ok else 1

    if args.command == "init-db":
        ok, msg = check_connection(settings.db)
        if not ok:
            print(f"[ERROR] {msg}", file=sys.stderr)
            return 1
        engine = build_engine(settings.db)
        schemas = ensure_schemas(engine)
        print(f"Initialized schemas: {', '.join(schemas)}")
        return 0

    if args.command == "inspect-json":
        json_path = args.json_path or settings.paths.raw_json_path
        if not json_path.exists():
            print(
                f"[BLOCKED] JSON backup not found at {json_path}. "
                "Place RSMF_Factory_Backup_2026-11-15.json there and re-run.",
                file=sys.stderr,
            )
            return 2
        md_out = settings.paths.reports_dir / "data_quality" / "json_inventory_and_profiling.md"
        json_out = settings.paths.reports_dir / "data_quality" / "json_inventory.json"
        report = write_inventory_reports(json_path, md_out, json_out)
        print(
            f"Inspected {report.total_collections} collections ({report.total_records} records). "
            f"Reports written to {md_out} and {json_out}."
        )
        return 0

    if args.command == "extract-json":
        json_path = args.json_path or settings.paths.raw_json_path
        if not json_path.exists():
            print(
                f"[BLOCKED] JSON backup not found at {json_path}. "
                "Place RSMF_Factory_Backup_2026-11-15.json there and re-run.",
                file=sys.stderr,
            )
            return 2
        results = extract_json_backup(
            json_path=json_path,
            staging_dir=settings.paths.staging_dir,
            rejected_dir=settings.paths.rejected_dir,
        )
        for res in results:
            status = "SKIPPED_SECURITY" if res.skipped_security_collection else f"extracted={res.extracted_count}, rejected={res.rejected_count}"
            print(f"- {res.collection_name}: total={res.total_source_records} ({status})")
        return 0

    if args.command == "process-pdf":
        if args.pdf_path is None:
            pdfs = sorted(settings.paths.historical_pdf_dir.glob("*.pdf"))
            if not pdfs:
                print(
                    f"[BLOCKED] No PDF found in {settings.paths.historical_pdf_dir}. "
                    "Pass --pdf-path or place the historical register PDF in that folder.",
                    file=sys.stderr,
                )
                return 2
            pdf_path = pdfs[0]
        else:
            pdf_path = args.pdf_path

        pages = process_historical_pdf(
            pdf_path=pdf_path,
            output_csv=settings.paths.processed_dir / f"{pdf_path.stem}_candidates.csv",
            review_report_md=settings.paths.reports_dir / "data_quality" / f"{pdf_path.stem}_review.md",
            image_dir=settings.paths.processed_dir / "pdf_pages" / pdf_path.stem,
            batch_pages=settings.pdf_batch_pages,
            dpi=settings.pdf_render_dpi,
        )
        print(f"Processed {len(pages)} pages from {pdf_path.name} into structured verification CSV.")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
