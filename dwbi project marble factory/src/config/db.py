"""PostgreSQL database engine, schema initialization, and health checks."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from src.config.settings import DatabaseConfig, get_settings

WAREHOUSE_SCHEMAS: tuple[str, ...] = (
    "raw",
    "staging",
    "dw",
    "mart_sales",
    "mart_customer",
    "mart_inventory",
    "mart_purchase",
    "mart_finance",
    "audit",
)


def build_engine(db_config: DatabaseConfig | None = None) -> Engine:
    """Create a SQLAlchemy engine configured for PostgreSQL."""
    cfg = db_config or get_settings().db
    return create_engine(
        cfg.sqlalchemy_url(),
        pool_pre_ping=True,
        future=True,
    )


def check_connection(db_config: DatabaseConfig | None = None) -> tuple[bool, str]:
    """Verify PostgreSQL connectivity and return (ok, message) without exposing credentials."""
    cfg = db_config or get_settings().db
    if not cfg.password:
        return (
            False,
            f"PG_PASSWORD is empty for {cfg.masked_dsn()}. Configure .env before connecting.",
        )
    try:
        engine = build_engine(cfg)
        with engine.connect() as conn:
            version = conn.execute(text("SELECT version()")).scalar_one()
        return True, f"Connected to {cfg.masked_dsn()} ({version})"
    except SQLAlchemyError as exc:
        return False, f"Connection failed for {cfg.masked_dsn()}: {exc.__class__.__name__}"


@contextmanager
def transaction_scope(engine: Engine) -> Iterator:
    """Provide a transactional connection scope with automatic rollback on error."""
    with engine.begin() as conn:
        yield conn


def ensure_schemas(engine: Engine) -> list[str]:
    """Create required Data Warehouse schemas if they do not exist."""
    created: list[str] = []
    with transaction_scope(engine) as conn:
        for schema in WAREHOUSE_SCHEMAS:
            conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
            created.append(schema)
    return created
