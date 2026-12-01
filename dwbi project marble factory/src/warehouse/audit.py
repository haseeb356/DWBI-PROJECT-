"""ETL execution audit, lineage, and reconciliation helpers."""

from __future__ import annotations

from dataclasses import dataclass
from sqlalchemy import text
from sqlalchemy.engine import Engine


@dataclass
class EtlRunStats:
    """Counters tracked during an ETL execution run."""

    records_read: int = 0
    records_inserted: int = 0
    records_updated: int = 0
    records_rejected: int = 0


def start_etl_run(
    engine: Engine,
    pipeline_name: str,
    source_system: str,
    source_file: str,
    triggered_by: str = "cli",
) -> int:
    """Insert a STARTED row into audit.etl_execution_log and return its etl_run_id."""
    sql = text(
        """
        INSERT INTO audit.etl_execution_log (
            pipeline_name, run_status, source_system, source_file, triggered_by
        )
        VALUES (:pipeline_name, 'STARTED', :source_system, :source_file, :triggered_by)
        RETURNING etl_run_id
        """
    )
    with engine.begin() as conn:
        run_id = conn.execute(
            sql,
            {
                "pipeline_name": pipeline_name,
                "source_system": source_system,
                "source_file": source_file,
                "triggered_by": triggered_by,
            },
        ).scalar_one()
    return int(run_id)


def finish_etl_run(
    engine: Engine,
    etl_run_id: int,
    status: str,
    stats: EtlRunStats,
    error_message: str | None = None,
) -> None:
    """Finalize an audit.etl_execution_log row with counts and completion status."""
    sql = text(
        """
        UPDATE audit.etl_execution_log
        SET run_status = :status,
            finished_at_utc = NOW(),
            records_read = :records_read,
            records_inserted = :records_inserted,
            records_updated = :records_updated,
            records_rejected = :records_rejected,
            error_message = :error_message
        WHERE etl_run_id = :etl_run_id
        """
    )
    with engine.begin() as conn:
        conn.execute(
            sql,
            {
                "etl_run_id": etl_run_id,
                "status": status,
                "records_read": stats.records_read,
                "records_inserted": stats.records_inserted,
                "records_updated": stats.records_updated,
                "records_rejected": stats.records_rejected,
                "error_message": error_message,
            },
        )
