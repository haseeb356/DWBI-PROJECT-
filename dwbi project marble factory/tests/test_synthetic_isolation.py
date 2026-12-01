"""Tests ensuring synthetic generator produces isolated, schema-consistent test data."""

from __future__ import annotations

from src.synthetic.generator import SyntheticConfig, generate_synthetic_dataset


def test_synthetic_generator_markers_and_financial_consistency() -> None:
    dataset = generate_synthetic_dataset(
        SyntheticConfig(seed=123, num_customers=5, num_suppliers=2, num_products=4, num_sales_invoices=6)
    )
    assert set(dataset.keys()) == {
        "customers",
        "suppliers",
        "products",
        "sales_invoices",
        "sales_invoice_lines",
        "customer_payments",
    }
    for name, df in dataset.items():
        assert not df.empty, f"Expected non-empty DataFrame for {name}"
        assert (df["is_synthetic"] == True).all()  # noqa: E712
        assert (df["data_type"] == "synthetic").all()
        assert (df["source_system"] == "synthetic_generator").all()

    # Check invoice header total equals sum of line totals
    line_sums = dataset["sales_invoice_lines"].groupby("invoice_id")["line_total_pkr"].sum().round(2)
    inv_totals = dataset["sales_invoices"].set_index("invoice_id")["total_amount_pkr"].round(2)
    assert line_sums.equals(inv_totals)
