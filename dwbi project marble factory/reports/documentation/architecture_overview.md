# Marble Factory DWBI — System & Database Architecture

**Business:** Rana Abdullah Siddique Marble Factory  
**Modeling Paradigm:** Kimball Dimensional Modeling (Enterprise Bus Architecture + Conformed Dimensions + Star Schema)  
**Database Engine:** PostgreSQL (Layered Schemas inside a single analytical warehouse database)

---

## 1. Layered Warehouse Architecture

```mermaid
flowchart LR
    subgraph SRC["1. Source Layer"]
        A["Source A: Historical Urdu Registers<br/>(CamScanner PDFs)"]
        B["Source B: Desktop App Backup<br/>(RSMF_Factory_Backup_2026-11-15.json)"]
    end

    subgraph EXT["2. Extraction & Raw Layer (schema: raw)"]
        A1["Batch PDF Preprocessor<br/>(PyMuPDF + OpenCV + Human Review CSV)"]
        B1["Immutable JSON Extractor<br/>(Credential Stripper + Pydantic Validation)"]
        RAW["PostgreSQL raw.* + data/staging/*.jsonl"]
    end

    subgraph STG["3. Staging & Cleaning Layer (schema: staging)"]
        CLN["Standardization, Deduplication,<br/>Unit Preservation, Missing-Value Policy"]
        REJ["Rejected / Quarantined Records<br/>(data/rejected + audit.data_quality_issues)"]
    end

    subgraph DW["4. Enterprise Data Warehouse (schema: dw)"]
        DIM["Conformed Dimensions (SCD Type 1 & 2)<br/>dim_date, dim_customer, dim_supplier,<br/>dim_product, dim_category, dim_unit,<br/>dim_employee, dim_payment_method, dim_expense_category"]
        FACT["Fact Tables (Defined Grain)<br/>fact_sales, fact_customer_payments,<br/>fact_purchases, fact_supplier_payments,<br/>fact_inventory_movements, fact_inventory_snapshot,<br/>fact_expenses, fact_gate_passes"]
    end

    subgraph MARTS["5. Business Data Marts (SQL Views / Materialized Views)"]
        M1["mart_sales"]
        M2["mart_customer"]
        M3["mart_inventory"]
        M4["mart_purchase"]
        M5["mart_finance"]
    end

    subgraph BI["6. Analytics & BI Layer"]
        OLAP["OLAP SQL Queries (Roll-up, Drill-down, Slice, Dice, Pivot)"]
        PBI["Microsoft Power BI Desktop (5 Dashboard Pages + DAX)"]
    end

    A --> A1 --> RAW
    B --> B1 --> RAW
    RAW --> CLN --> DIM
    CLN --> FACT
    CLN --> REJ
    DIM --> M1 & M2 & M3 & M4 & M5
    FACT --> M1 & M2 & M3 & M4 & M5
    M1 & M2 & M3 & M4 & M5 --> OLAP & PBI
```

---

## 2. PostgreSQL Schema Separation

| Schema | Responsibility |
|---|---|
| `raw` | Immutable raw payloads, historical PDF candidate rows, source metadata & hashes |
| `staging` | Cleaned, standardized, matched entities and validated transactional staging tables |
| `dw` | Conformed Dimensions (including SCD Type 2 history) and Grain-enforced Fact Tables |
| `mart_sales` | Sales KPIs, daily/monthly/yearly aggregates, product/category/customer revenue |
| `mart_customer` | New vs. repeat customer analysis, purchase frequency, receivable balances |
| `mart_inventory` | Stock movements (in/out), current stock levels, low-stock alerts, cost valuation |
| `mart_purchase` | Supplier purchases, purchase trends, supplier payments, payables |
| `mart_finance` | Receipts, supplier payments, factory expenses, receivables, payables, cash-flow trends |
| `audit` | ETL execution logs, source-to-target lineage, data quality issues, reconciliation checks |

---

## 3. Core Business & Integrity Guardrails

1. **Security & Credential Exclusion:** Any authentication fields (`username`, `password`, `password_hash`, `token`, `salt`, etc.) or security-only collections (`users`, `sessions`, `auth`) are stripped at extraction and never enter `raw`, `staging`, `dw`, or any mart.
2. **Currency & Measurement Units:** Currency is `PKR`. Measurement units (`SQFT`, `RFT`, `MTR`, `PCS`, `SLAB`, `BOX`, `KG`, `TON`) preserve their physical dimension and are never combined across incompatible dimensions.
3. **Financial Integrity:** Invoice totals, customer receipts, advances, supplier payments, and factory expenses are modeled in separate fact grains so receipts are never double-counted as sales revenue.
4. **Missing-Value & Imputation Lineage:** Original values are preserved; any statistical imputation (only where appropriate) sets `is_imputed = TRUE` and records `imputation_method`. Dates, names, invoice numbers, and transactions are never fabricated.
5. **Synthetic Isolation:** Future synthetic records include `is_synthetic = TRUE`, `data_type = 'synthetic'`, and `source_system = 'synthetic_generator'` so Power BI and SQL queries filter actual vs. synthetic data explicitly.
6. **Star Schema Finalization Gate:** Exact columns and grain bindings for `dw.dim_*` and `dw.fact_*` tables will be finalized immediately after inspecting the actual `RSMF_Factory_Backup_2026-11-15.json` schema.
