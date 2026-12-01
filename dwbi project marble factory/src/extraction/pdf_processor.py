"""Batch historical PDF preprocessing and human-verification extraction framework.

Designed for multi-page CamScanner PDFs of handwritten Urdu registers:
- Streams pages in batches (low memory footprint)
- Renders high-resolution images with PyMuPDF
- Inspects optional embedded text/tables with pdfplumber
- Corrects skew/rotation and enhances contrast/brightness with OpenCV + Pillow
- Suppresses heavy crossing marks while preserving genuine handwriting
- Exports structured CSV records with lineage & manual-verification status
- Never fabricates unreadable values
"""

from __future__ import annotations

import csv
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import cv2
import numpy as np
import pdfplumber
import pymupdf
from PIL import Image
from pydantic import BaseModel, Field

CSV_FIELDS: tuple[str, ...] = (
    "source_system",
    "source_file",
    "source_page",
    "source_record_reference",
    "extraction_status",
    "verification_status",
    "original_text",
    "extraction_timestamp",
    "processed_image_path",
    "raw_image_path",
    "skew_angle_deg",
    "record_date",
    "customer_name",
    "description_en",
    "quantity",
    "unit",
    "amount_pkr",
    "balance_pkr",
    "reviewer_notes",
)


class HistoricalRegisterRecord(BaseModel):
    """Schema for an extracted historical register row awaiting or completing verification."""

    source_system: str = Field(default="historical_urdu_register_pdf")
    source_file: str
    source_page: int = Field(ge=1)
    source_record_reference: str
    extraction_status: str
    verification_status: str = Field(default="PENDING_MANUAL_VERIFICATION")
    original_text: str = Field(default="")
    extraction_timestamp: str
    processed_image_path: str
    raw_image_path: str
    skew_angle_deg: float = 0.0
    record_date: str = ""
    customer_name: str = ""
    description_en: str = ""
    quantity: str = ""
    unit: str = ""
    amount_pkr: str = ""
    balance_pkr: str = ""
    reviewer_notes: str = ""


@dataclass
class PageProcessingResult:
    """Processing metadata for a single PDF page."""

    source_file: str
    page_number: int
    raw_image_path: str
    processed_image_path: str
    skew_angle_deg: float
    embedded_text_chars: int
    ocr_engine_used: str
    ocr_preview: str
    extraction_status: str
    verification_status: str


def enhance_register_image(
    bgr_image: np.ndarray,
    suppress_crossing_marks: bool = True,
) -> tuple[np.ndarray, float]:
    """Deskew, enhance contrast/brightness, and lightly suppress heavy crossing marks.

    Returns (processed_bgr_image, estimated_skew_angle_deg).
    """
    gray = cv2.cvtColor(bgr_image, cv2.COLOR_BGR2GRAY)

    # 1. Estimate skew angle using foreground text pixels within reasonable angle bounds
    inverted = cv2.bitwise_not(gray)
    _, thresh = cv2.threshold(inverted, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(thresh > 0))
    skew_angle = 0.0
    if len(coords) > 200:
        rect = cv2.minAreaRect(coords)
        raw_angle = rect[-1]
        if raw_angle < -45:
            skew_angle = -(90 + raw_angle)
        else:
            skew_angle = -raw_angle
        # Ignore extreme false-positive rotation estimates (> 15 deg) for register scans
        if abs(skew_angle) > 15.0 or abs(skew_angle) < 0.25:
            skew_angle = 0.0

    working = bgr_image
    if skew_angle != 0.0:
        h, w = working.shape[:2]
        matrix = cv2.getRotationMatrix2D((w // 2, h // 2), skew_angle, 1.0)
        working = cv2.warpAffine(
            working,
            matrix,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )

    # 2. Improve contrast and brightness via CLAHE on lightness channel
    lab = cv2.cvtColor(working, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_chan)
    enhanced_bgr = cv2.cvtColor(cv2.merge((l_enhanced, a_chan, b_chan)), cv2.COLOR_LAB2BGR)

    if not suppress_crossing_marks:
        return enhanced_bgr, round(skew_angle, 2)

    # 3. Suppress thick dark crossing marks / long continuous strike-throughs gently
    # Only target long continuous dark strokes (> 220px) so short Urdu ligatures stay intact
    gray_enh = cv2.cvtColor(enhanced_bgr, cv2.COLOR_BGR2GRAY)
    dark_mask = cv2.adaptiveThreshold(
        gray_enh,
        255,
        cv2.ADAPTIVE_THRESH_MEAN_C,
        cv2.THRESH_BINARY_INV,
        25,
        15,
    )
    horiz_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (140, 1))
    long_horiz = cv2.morphologyEx(dark_mask, cv2.MORPH_OPEN, horiz_kernel)

    # Inpaint only very long thick crossing lines; keep register text untouched
    if np.count_nonzero(long_horiz) > 0:
        dilated = cv2.dilate(long_horiz, np.ones((3, 3), np.uint8), iterations=1)
        enhanced_bgr = cv2.inpaint(enhanced_bgr, dilated, 2, cv2.INPAINT_TELEA)

    return enhanced_bgr, round(skew_angle, 2)


def _try_optional_ocr(image_path: Path) -> tuple[str, str]:
    """Run OCR only as an aid if Tesseract is installed; otherwise report unavailable."""
    tesseract_exe = shutil.which("tesseract")
    if not tesseract_exe:
        return "none_installed", ""
    try:
        import pytesseract  # type: ignore

        with Image.open(image_path) as img:
            text = pytesseract.image_to_string(img, lang="urd+eng")
        return "tesseract_urd_eng", text.strip()
    except Exception:
        return "tesseract_error", ""


def iter_pdf_batches(
    pdf_path: Path,
    batch_pages: int = 5,
    dpi: int = 300,
    output_image_dir: Path | None = None,
) -> Iterator[list[PageProcessingResult]]:
    """Yield processed page batches from a PDF without loading the full file into memory."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    out_dir = output_image_dir or (pdf_path.parent / "rendered_pages" / pdf_path.stem)
    raw_dir = out_dir / "raw"
    proc_dir = out_dir / "processed"
    raw_dir.mkdir(parents=True, exist_ok=True)
    proc_dir.mkdir(parents=True, exist_ok=True)

    zoom = dpi / 72.0
    matrix = pymupdf.Matrix(zoom, zoom)

    with pymupdf.open(pdf_path) as doc, pdfplumber.open(pdf_path) as plumber_doc:
        total_pages = len(doc)
        for start_idx in range(0, total_pages, batch_pages):
            end_idx = min(start_idx + batch_pages, total_pages)
            batch_results: list[PageProcessingResult] = []

            for page_idx in range(start_idx, end_idx):
                page_num = page_idx + 1
                fitz_page = doc.load_page(page_idx)
                pix = fitz_page.get_pixmap(matrix=matrix, alpha=False)

                raw_img_path = raw_dir / f"page_{page_num:04d}_raw.png"
                proc_img_path = proc_dir / f"page_{page_num:04d}_processed.png"
                pix.save(str(raw_img_path))

                # Convert Pixmap bytes directly to OpenCV BGR array
                img_array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                bgr_image = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
                processed_bgr, skew_deg = enhance_register_image(bgr_image)
                cv2.imwrite(str(proc_img_path), processed_bgr)

                embedded_text = (plumber_doc.pages[page_idx].extract_text() or "").strip()
                ocr_engine, ocr_text = _try_optional_ocr(proc_img_path)

                combined_original = embedded_text or ocr_text
                extraction_status = (
                    "PREPROCESSED_WITH_TEXT_AID"
                    if combined_original
                    else "PREPROCESSED_AWAITING_MANUAL_TRANSCRIPTION"
                )

                batch_results.append(
                    PageProcessingResult(
                        source_file=pdf_path.name,
                        page_number=page_num,
                        raw_image_path=str(raw_img_path),
                        processed_image_path=str(proc_img_path),
                        skew_angle_deg=skew_deg,
                        embedded_text_chars=len(embedded_text),
                        ocr_engine_used=ocr_engine,
                        ocr_preview=combined_original[:500],
                        extraction_status=extraction_status,
                        verification_status="PENDING_MANUAL_VERIFICATION",
                    )
                )
            yield batch_results


def process_historical_pdf(
    pdf_path: Path,
    output_csv: Path,
    review_report_md: Path,
    image_dir: Path,
    batch_pages: int = 5,
    dpi: int = 300,
) -> list[PageProcessingResult]:
    """Run batch preprocessing on a historical PDF and write CSV + review report."""
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    review_report_md.parent.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).isoformat()
    all_pages: list[PageProcessingResult] = []
    records_to_write: list[dict[str, object]] = []

    for batch in iter_pdf_batches(pdf_path, batch_pages=batch_pages, dpi=dpi, output_image_dir=image_dir):
        for page_res in batch:
            all_pages.append(page_res)
            record = HistoricalRegisterRecord(
                source_file=page_res.source_file,
                source_page=page_res.page_number,
                source_record_reference=f"{page_res.source_file}#page={page_res.page_number}",
                extraction_status=page_res.extraction_status,
                verification_status=page_res.verification_status,
                original_text=page_res.ocr_preview,
                extraction_timestamp=timestamp,
                processed_image_path=page_res.processed_image_path,
                raw_image_path=page_res.raw_image_path,
                skew_angle_deg=page_res.skew_angle_deg,
            )
            records_to_write.append(record.model_dump())

    with output_csv.open("w", newline="", encoding="utf-8-sig") as csv_fh:
        writer = csv.DictWriter(csv_fh, fieldnames=list(CSV_FIELDS))
        writer.writeheader()
        for row in records_to_write:
            writer.writerow(row)

    report_lines = [
        "# Historical Register PDF Extraction Review Report",
        "",
        f"- **Source PDF:** `{pdf_path.name}`",
        f"- **Processed At (UTC):** `{timestamp}`",
        f"- **Total Pages Processed:** {len(all_pages)}",
        f"- **Render DPI:** {dpi}",
        f"- **Batch Size:** {batch_pages} pages",
        f"- **Candidate CSV Output:** `{output_csv}`",
        "",
        "## Manual Verification Policy",
        "",
        "All handwritten Urdu register pages are flagged `PENDING_MANUAL_VERIFICATION` until a reviewer confirms "
        "or transcribes `record_date`, `customer_name`, `description_en`, `quantity`, `unit`, `amount_pkr`, and `balance_pkr`. "
        "Unreadable handwriting must never be guessed or fabricated.",
        "",
        "## Page Processing Summary",
        "",
        "| Page | Skew (deg) | Embedded Chars | OCR Engine | Extraction Status | Verification Status |",
        "|---:|---:|---:|---|---|---|",
    ]
    for p in all_pages:
        report_lines.append(
            f"| {p.page_number} | {p.skew_angle_deg:.2f} | {p.embedded_text_chars} | "
            f"`{p.ocr_engine_used}` | `{p.extraction_status}` | `{p.verification_status}` |"
        )

    review_report_md.write_text("\n".join(report_lines), encoding="utf-8")
    return all_pages


def summarize_verification_csv(csv_path: Path) -> dict[str, int]:
    """Summarize verification status counts in a historical transcription CSV."""
    counts: dict[str, int] = {}
    if not csv_path.exists():
        return counts
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            status = (row.get("verification_status") or "UNKNOWN").strip()
            counts[status] = counts.get(status, 0) + 1
    return counts
