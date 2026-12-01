"""Synthetic test data generator for future DWBI testing (isolated from actual data).

IMPORTANT:
- Do NOT mix synthetic data with actual factory data.
- All generated records carry:
    is_synthetic = True
    data_type = "synthetic"
    source_system = "synthetic_generator"
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
from faker import Faker

SYNTHETIC_METADATA: dict[str, Any] = {
    "is_synthetic": True,
    "data_type": "synthetic",
    "source_system": "synthetic_generator",
}


@dataclass(frozen=True)
class SyntheticConfig:
    """Configuration for generating realistic synthetic factory test datasets."""

    seed: int = 42
    num_customers: int = 20
    num_suppliers: int = 6
    num_products: int = 15
    num_sales_invoices: int = 30


def generate_synthetic_dataset(config: SyntheticConfig | None = None) -> dict[str, pd.DataFrame]:
    """Generate a coherent, unit-respecting synthetic dataset in memory for testing."""
    cfg = config or SyntheticConfig()
    fake = Faker()
    Faker.seed(cfg.seed)
    rng = np.random.default_rng(cfg.seed)

    units = [("SQFT", "area"), ("RFT", "linear"), ("PCS", "count"), ("SLAB", "count")]
    categories = ["Marble Slabs", "Marble Tiles", "Granite", "Skirting & Borders"]

    customers = pd.DataFrame(
        [
            {
                "customer_id": f"SYN_CUST_{i:04d}",
                "customer_name": fake.name(),
                "city": fake.city(),
                **SYNTHETIC_METADATA,
            }
            for i in range(1, cfg.num_customers + 1)
        ]
    )

    suppliers = pd.DataFrame(
        [
            {
                "supplier_id": f"SYN_SUP_{i:04d}",
                "supplier_name": f"{fake.company()} Stones",
                **SYNTHETIC_METADATA,
            }
            for i in range(1, cfg.num_suppliers + 1)
        ]
    )

    products_rows: list[dict[str, Any]] = []
    for i in range(1, cfg.num_products + 1):
        unit_code, unit_dim = units[i % len(units)]
        products_rows.append(
            {
                "product_id": f"SYN_PROD_{i:04d}",
                "product_name": f"Synthetic Marble Variant {i}",
                "category_name": categories[i % len(categories)],
                "unit_code": unit_code,
                "unit_dimension": unit_dim,
                "unit_price_pkr": float(np.round(rng.uniform(180.0, 1450.0), 2)),
                **SYNTHETIC_METADATA,
            }
        )
    products = pd.DataFrame(products_rows)

    invoices_rows: list[dict[str, Any]] = []
    lines_rows: list[dict[str, Any]] = []
    payments_rows: list[dict[str, Any]] = []
    base_date = date(2026, 1, 1)

    for inv_idx in range(1, cfg.num_sales_invoices + 1):
        inv_id = f"SYN_INV_{inv_idx:05d}"
        cust_id = customers.iloc[int(rng.integers(0, len(customers)))]["customer_id"]
        inv_date = base_date + timedelta(days=int(rng.integers(0, 300)))
        num_lines = int(rng.integers(1, 4))
        inv_total = 0.0

        for line_no in range(1, num_lines + 1):
            prod = products.iloc[int(rng.integers(0, len(products)))]
            qty = float(np.round(rng.uniform(10.0, 250.0), 2))
            rate = float(prod["unit_price_pkr"])
            line_total = round(qty * rate, 2)
            inv_total = round(inv_total + line_total, 2)
            lines_rows.append(
                {
                    "invoice_id": inv_id,
                    "line_no": line_no,
                    "product_id": prod["product_id"],
                    "quantity": qty,
                    "unit_code": prod["unit_code"],
                    "unit_price_pkr": rate,
                    "line_total_pkr": line_total,
                    **SYNTHETIC_METADATA,
                }
            )

        invoices_rows.append(
            {
                "invoice_id": inv_id,
                "customer_id": cust_id,
                "invoice_date": inv_date.isoformat(),
                "total_amount_pkr": inv_total,
                **SYNTHETIC_METADATA,
            }
        )

        # Partial or full payment receipt
        paid_ratio = float(rng.choice([0.0, 0.5, 1.0]))
        if paid_ratio > 0:
            payments_rows.append(
                {
                    "payment_id": f"SYN_PAY_{inv_idx:05d}",
                    "invoice_id": inv_id,
                    "customer_id": cust_id,
                    "payment_date": (inv_date + timedelta(days=int(rng.integers(0, 15)))).isoformat(),
                    "amount_pkr": round(inv_total * paid_ratio, 2),
                    **SYNTHETIC_METADATA,
                }
            )

    return {
        "customers": customers,
        "suppliers": suppliers,
        "products": products,
        "sales_invoices": pd.DataFrame(invoices_rows),
        "sales_invoice_lines": pd.DataFrame(lines_rows),
        "customer_payments": pd.DataFrame(payments_rows),
    }
