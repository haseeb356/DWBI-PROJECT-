"""Application and database configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class DatabaseConfig:
    """PostgreSQL connection settings without exposing secrets in repr/logs."""

    host: str
    port: int
    database: str
    user: str
    password: str
    sslmode: str = "prefer"

    def sqlalchemy_url(self) -> str:
        from urllib.parse import quote_plus

        encoded_user = quote_plus(self.user)
        encoded_pass = quote_plus(self.password)
        return (
            f"postgresql+psycopg2://{encoded_user}:{encoded_pass}"
            f"@{self.host}:{self.port}/{self.database}?sslmode={self.sslmode}"
        )

    def masked_dsn(self) -> str:
        return (
            f"postgresql://{self.user}:***@{self.host}:{self.port}/{self.database}"
            f"?sslmode={self.sslmode}"
        )

    def __repr__(self) -> str:
        return (
            f"DatabaseConfig(host={self.host!r}, port={self.port!r}, "
            f"database={self.database!r}, user={self.user!r}, password='***')"
        )


@dataclass(frozen=True)
class PathConfig:
    """Workspace directory paths for raw, staging, processed, and report outputs."""

    project_root: Path
    raw_json_path: Path
    historical_pdf_dir: Path
    processed_dir: Path
    staging_dir: Path
    rejected_dir: Path
    reference_dir: Path
    reports_dir: Path


@dataclass(frozen=True)
class Settings:
    """Top-level configuration container."""

    db: DatabaseConfig
    paths: PathConfig
    etl_batch_size: int
    pdf_render_dpi: int
    pdf_batch_pages: int
    log_level: str


def _resolve_path(raw_value: str) -> Path:
    candidate = Path(raw_value)
    return candidate if candidate.is_absolute() else (PROJECT_ROOT / candidate)


def get_settings() -> Settings:
    """Load and return validated runtime settings from environment variables."""
    db_cfg = DatabaseConfig(
        host=os.getenv("PG_HOST", "localhost"),
        port=int(os.getenv("PG_PORT", "5432")),
        database=os.getenv("PG_DATABASE", "marble_factory_dw"),
        user=os.getenv("PG_USER", "postgres"),
        password=os.getenv("PG_PASSWORD", ""),
        sslmode=os.getenv("PG_SSLMODE", "prefer"),
    )

    path_cfg = PathConfig(
        project_root=PROJECT_ROOT,
        raw_json_path=_resolve_path(
            os.getenv(
                "RAW_JSON_PATH",
                "data/raw/application_json/RSMF_Factory_Backup_2026-11-15.json",
            )
        ),
        historical_pdf_dir=_resolve_path(
            os.getenv("HISTORICAL_PDF_DIR", "data/raw/historical_registers")
        ),
        processed_dir=_resolve_path(os.getenv("PROCESSED_DIR", "data/processed")),
        staging_dir=_resolve_path(os.getenv("STAGING_DIR", "data/staging")),
        rejected_dir=_resolve_path(os.getenv("REJECTED_DIR", "data/rejected")),
        reference_dir=_resolve_path(os.getenv("REFERENCE_DIR", "data/reference")),
        reports_dir=PROJECT_ROOT / "reports",
    )

    return Settings(
        db=db_cfg,
        paths=path_cfg,
        etl_batch_size=int(os.getenv("ETL_BATCH_SIZE", "500")),
        pdf_render_dpi=int(os.getenv("PDF_RENDER_DPI", "300")),
        pdf_batch_pages=int(os.getenv("PDF_BATCH_PAGES", "5")),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
    )
