import io
import os
import tempfile
import pandas as pd
import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_docintel.db"
os.environ["USE_CELERY"] = "false"
os.environ["LLM_PROVIDER"] = "fallback"

from app.main import app
from app.db.session import Base, engine

Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)
client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_csv_upload_validation_and_search():
    csv_content = (
        "invoice_number,invoice_date,supplier_name,customer_name,subtotal,tax,total,currency\n"
        "INV-1001,2026-11-01,Acme Supplies,Care Guide BD,1000.00,150.00,1150.00,USD\n"
        "INV-1002,2026-11-02,Beta Logistics,Care Guide BD,500.00,50.00,600.00,USD\n"
    )
    r = client.post(
        "/api/v1/documents/upload",
        files=[("files", ("ledger.csv", csv_content.encode("utf-8"), "text/csv"))],
    )
    assert r.status_code == 200
    doc_id = r.json()["uploaded"][0]["document_id"]

    detail = client.get(f"/api/v1/documents/{doc_id}").json()
    assert detail["status"] == "needs_review"  # INV-1002 has 500+50 != 600
    assert len(detail["invoices"]) == 2
    codes = [e["rule_code"] for e in detail["validation_errors"]]
    assert "TOTAL_CALCULATION_MISMATCH" in codes

    # Manual correction fixes the error
    bad_inv = [i for i in detail["invoices"] if i["invoice_number"] == "INV-1002"][0]
    corr = client.patch(
        f"/api/v1/documents/{doc_id}/correct",
        json={"invoice_id": bad_inv["id"], "total": 550.00, "reviewer_note": "Fixed total"},
    )
    assert corr.status_code == 200
    assert corr.json()["needs_review"] is False

    # Hybrid Search
    sr = client.post("/api/v1/search", json={"query": "Acme Supplies", "mode": "hybrid"})
    assert sr.status_code == 200
    assert sr.json()["count"] >= 1


def test_corrupted_file_handling():
    r = client.post(
        "/api/v1/documents/upload",
        files=[("files", ("broken.pdf", b"not-a-valid-pdf-stream", "application/pdf"))],
    )
    assert r.status_code == 200
    doc_id = r.json()["uploaded"][0]["document_id"]
    status = client.get(f"/api/v1/documents/{doc_id}/status").json()
    assert status["status"] == "failed"
    assert status["error_message"] is not None


def test_cross_verification():
    csv_a = (
        "invoice_number,invoice_date,supplier_name,customer_name,subtotal,tax,total,currency\n"
        "INV-9001,2026-11-10,Delta Corp,Care Guide BD,200.00,20.00,220.00,USD\n"
    )
    csv_b = (
        "invoice_number,invoice_date,supplier_name,customer_name,subtotal,tax,total,currency\n"
        "INV-9001,2026-11-10,Delta Corp,Care Guide BD,200.00,20.00,250.00,USD\n"
    )
    id_a = client.post("/api/v1/documents/upload", files=[("files", ("a.csv", csv_a.encode(), "text/csv"))]).json()["uploaded"][0]["document_id"]
    id_b = client.post("/api/v1/documents/upload", files=[("files", ("b.csv", csv_b.encode(), "text/csv"))]).json()["uploaded"][0]["document_id"]

    res = client.post("/api/v1/cross-verify", json={"source_document_id": id_a, "target_document_id": id_b})
    assert res.status_code == 200
    summary = res.json()["verification"]["summary"]
    assert summary["mismatch_count"] == 1
