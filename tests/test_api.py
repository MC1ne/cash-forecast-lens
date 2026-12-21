"""API tests with the sample data in a temporary database."""

import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from app import database, main

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.db")
    with TestClient(main.app) as test_client:  # the app loads the sample data on start
        yield test_client


def test_forecast_has_13_weeks(client):
    data = client.get("/api/forecast").json()
    assert data["as_of"] == "2026-12-21"
    assert len(data["weeks"]) == 13
    assert len(data["balances"]["closing"]) == 13
    assert data["balances"]["closing"] == data["baseline_closing"]
    assert data["working_capital"]["dso_days"] > 0


def test_scenario_lowers_the_balance(client):
    base = client.get("/api/forecast").json()
    stressed = client.get("/api/forecast?commodity_shock_pct=30&delay_days=14").json()
    assert stressed["liquidity"]["min_balance"] < base["liquidity"]["min_balance"]


def test_invalid_input_is_rejected(client):
    assert client.get("/api/forecast?delay_days=500").status_code == 422


def test_upload_replaces_data(client):
    csv = (b"invoice_date,due_date,paid_date,counterparty,category,amount,currency\n"
           b"2026-11-01,2026-12-01,2026-12-04,A,Customer receipts,500,EUR\n"
           b"2026-12-01,2026-12-31,,A,Customer receipts,700,EUR\n")
    result = client.post("/api/upload", files={"file": ("p.csv", csv, "text/csv")}).json()
    assert result == {"rows_saved": 2, "open_items": 1}
    assert client.get("/api/forecast").json()["rows_in_data"] == 2


def test_bad_upload_returns_422(client):
    response = client.post("/api/upload", files={"file": ("p.csv", b"a,b\n1,2\n", "text/csv")})
    assert response.status_code == 422
    assert "Missing columns" in response.json()["detail"]


def test_excel_report(client):
    response = client.get("/api/report.xlsx?opening_balance=300000")
    assert response.status_code == 200
    workbook = load_workbook(io.BytesIO(response.content))
    assert workbook.sheetnames == ["Summary", "Forecast", "Cash flows", "Pivot by month", "AR aging",
                                   "Transactions", "Planning rates"]
    assert workbook["Summary"]["B5"].value == 300000
    assert workbook["Forecast"]["B4"].value.startswith("=SUMIFS(")


def test_dashboard_and_sample(client):
    assert "Cash Forecast Lens" in client.get("/").text
    assert client.get("/api/sample.csv").text.startswith("invoice_date,due_date")
