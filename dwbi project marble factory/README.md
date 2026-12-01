# Marble Factory Data Warehouse & Business Intelligence System

**Business:** Rana Abdullah Siddique Marble Factory  
**Platform:** Python + PostgreSQL (Kimball Dimensional Warehouse) + Power BI Desktop

---

## Project Status

| Phase | Scope | Status |
|---|---|---|
| Phase 1 | Workspace inspection, folder structure, `.venv`, dependencies, PostgreSQL config | **In Progress / Verifying** |
| Phase 2 | Full inspection & profiling of `RSMF_Factory_Backup_2026-11-15.json` | **Blocked on Missing Source JSON** |
| Phase 3 | Batch historical Urdu PDF preprocessing & manual verification framework | **Framework Implemented & Tested** |
| Phase 4–12 | Cleaning, Star Schema DDL, PostgreSQL ETL, Data Marts, OLAP, Power BI, Final Docs | **Pending Source JSON** |

---

## Where to Place Source Files

1. **Desktop Application JSON Backup (Source B)**  
   Place `RSMF_Factory_Backup_2026-11-15.json` at:
   ```text
   data/raw/application_json/RSMF_Factory_Backup_2026-11-15.json
   ```
2. **Historical CamScanner Urdu Register PDF (Source A)**  
   Place the scanned PDF(s) at:
   ```text
   data/raw/historical_registers/<filename>.pdf
   ```

> **Note:** Original files in `data/raw/` are treated as immutable and are never modified or committed to Git.

---

## Environment & Database Setup

1. Copy `.env.example` to `.env` and fill in your local PostgreSQL credentials:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Ensure the PostgreSQL 17 Windows service (`postgresql-x64-17`) is running and create the database `marble_factory_dw` in pgAdmin or `psql`:
   ```sql
   CREATE DATABASE marble_factory_dw;
   ```
3. Verify connectivity and initialize schemas (`raw`, `staging`, `dw`, `mart_*`, `audit`):
   ```powershell
   .\.venv\Scripts\python.exe main.py check-env
   .\.venv\Scripts\python.exe main.py init-db
   ```
4. Inspect and extract the JSON backup once placed:
   ```powershell
   .\.venv\Scripts\python.exe main.py inspect-json
   .\.venv\Scripts\python.exe main.py extract-json
   ```
5. Preprocess a historical register PDF in batches:
   ```powershell
   .\.venv\Scripts\python.exe main.py process-pdf --pdf-path data/raw/historical_registers/your_file.pdf
   ```

---

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
