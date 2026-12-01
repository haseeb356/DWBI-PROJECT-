-- ============================================================================
-- Marble Factory Data Warehouse - PostgreSQL Schema & Audit Foundation
-- Business: Rana Abdullah Siddique Marble Factory
-- Architecture: Kimball Dimensional Modeling across Layered Schemas
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS dw;
CREATE SCHEMA IF NOT EXISTS mart_sales;
CREATE SCHEMA IF NOT EXISTS mart_customer;
CREATE SCHEMA IF NOT EXISTS mart_inventory;
CREATE SCHEMA IF NOT EXISTS mart_purchase;
CREATE SCHEMA IF NOT EXISTS mart_finance;
CREATE SCHEMA IF NOT EXISTS audit;

-- ============================================================================
-- Audit & Lineage Tables
-- ============================================================================

CREATE TABLE IF NOT EXISTS audit.etl_execution_log (
    etl_run_id          BIGSERIAL PRIMARY KEY,
    pipeline_name       VARCHAR(120) NOT NULL,
    run_status          VARCHAR(30)  NOT NULL CHECK (run_status IN ('STARTED', 'SUCCEEDED', 'FAILED', 'PARTIAL')),
    started_at_utc      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    finished_at_utc     TIMESTAMPTZ,
    source_system       VARCHAR(80),
    source_file         VARCHAR(255),
    records_read        INTEGER      NOT NULL DEFAULT 0,
    records_inserted    INTEGER      NOT NULL DEFAULT 0,
    records_updated     INTEGER      NOT NULL DEFAULT 0,
    records_rejected    INTEGER      NOT NULL DEFAULT 0,
    error_message       TEXT,
    triggered_by        VARCHAR(80)  DEFAULT 'cli'
);

CREATE TABLE IF NOT EXISTS audit.source_lineage (
    lineage_id              BIGSERIAL PRIMARY KEY,
    etl_run_id              BIGINT REFERENCES audit.etl_execution_log(etl_run_id),
    target_schema           VARCHAR(64)  NOT NULL,
    target_table            VARCHAR(128) NOT NULL,
    target_surrogate_key    BIGINT,
    source_system           VARCHAR(80)  NOT NULL,
    source_file             VARCHAR(255) NOT NULL,
    source_collection       VARCHAR(128),
    source_page             INTEGER,
    source_record_reference VARCHAR(255) NOT NULL,
    record_hash             VARCHAR(64),
    is_synthetic            BOOLEAN      NOT NULL DEFAULT FALSE,
    data_type               VARCHAR(20)  NOT NULL DEFAULT 'actual',
    loaded_at_utc           TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_source_lineage_target
    ON audit.source_lineage (target_schema, target_table, source_record_reference);

CREATE TABLE IF NOT EXISTS audit.data_quality_issues (
    issue_id                BIGSERIAL PRIMARY KEY,
    etl_run_id              BIGINT REFERENCES audit.etl_execution_log(etl_run_id),
    source_system           VARCHAR(80)  NOT NULL,
    source_collection       VARCHAR(128) NOT NULL,
    source_record_reference VARCHAR(255) NOT NULL,
    field_name              VARCHAR(128),
    issue_type              VARCHAR(80)  NOT NULL,
    severity                VARCHAR(20)  NOT NULL CHECK (severity IN ('INFO', 'WARNING', 'REJECTED')),
    original_value          TEXT,
    corrected_value         TEXT,
    imputation_method       VARCHAR(80),
    is_imputed              BOOLEAN      NOT NULL DEFAULT FALSE,
    notes                   TEXT,
    detected_at_utc         TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit.reconciliation_report (
    reconciliation_id       BIGSERIAL PRIMARY KEY,
    etl_run_id              BIGINT REFERENCES audit.etl_execution_log(etl_run_id),
    source_collection       VARCHAR(128) NOT NULL,
    target_table            VARCHAR(128) NOT NULL,
    source_count            INTEGER      NOT NULL,
    staging_count           INTEGER      NOT NULL,
    warehouse_count         INTEGER      NOT NULL,
    rejected_count          INTEGER      NOT NULL,
    status                  VARCHAR(30)  NOT NULL CHECK (status IN ('MATCHED', 'VARIANCE_DETECTED')),
    checked_at_utc          TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
