import pandas as pd
import pytest

from app.forecast import Scenario, actual_history, as_of_date, build_forecast

MONDAY = pd.Timestamp("2026-12-21")


def week(forecast, start: str) -> int:
    return forecast.week_starts.index(pd.Timestamp(start))


def test_forecast_starts_monday_after_last_payment(small_data):
    assert as_of_date(small_data) == MONDAY


def test_customer_pays_with_usual_delay(small_data):
    forecast = build_forecast(small_data, 10_000)
    invoice = forecast.flows[(forecast.flows["source"] == "Open item") & (forecast.flows["amount"] == 2000.0)]
    assert invoice["date"].iloc[0] == pd.Timestamp("2027-01-11")  # due 04.01. + 7 days
    assert forecast.table.loc["Customer receipts"].iloc[week(forecast, "2027-01-11")] == 2000.0


def test_overdue_invoice_is_expected_in_week_one(small_data):
    forecast = build_forecast(small_data, 10_000)
    assert forecast.table.loc["Raw materials"].iloc[0] == -500.0


def test_rent_is_projected_monthly_with_average(small_data):
    forecast = build_forecast(small_data, 10_000)
    rent = forecast.table.loc["Rent"]
    for start in ["2026-12-28", "2027-02-01", "2027-03-01"]:  # 01.01., 01.02., 01.03.
        assert rent.iloc[week(forecast, start)] == pytest.approx(-1100.0)
    assert rent.sum() == pytest.approx(-3300.0)


def test_usd_is_converted_with_planning_rate(small_data):
    forecast = build_forecast(small_data, 10_000)
    us = forecast.flows[forecast.flows["counterparty"] == "US Corp"]
    assert us["amount_eur"].iloc[0] == pytest.approx(1000.0)  # 1080 USD / 1.08


def test_closing_balance_adds_up(small_data):
    forecast = build_forecast(small_data, 10_000)
    balances = forecast.balances
    assert balances["opening"].iloc[0] == 10_000
    assert balances["closing"].iloc[-1] == pytest.approx(10_000 + forecast.table.to_numpy().sum())
    assert (balances["opening"].iloc[1:].to_numpy() == balances["closing"].iloc[:-1].to_numpy()).all()


def test_scenarios_change_the_right_flows(small_data):
    base = build_forecast(small_data, 10_000)
    stressed = build_forecast(small_data, 10_000, Scenario(fx_shock_pct=10, commodity_shock_pct=20, delay_days=7))
    assert stressed.table.loc["Raw materials"].sum() == pytest.approx(-600.0)  # +20%
    us = stressed.flows[stressed.flows["counterparty"] == "US Corp"]
    assert us["amount_eur"].iloc[0] == pytest.approx(1100.0)  # dollar 10% stronger
    # The 2000 EUR receipt moves one week later
    assert stressed.table.loc["Customer receipts"].iloc[week(base, "2027-01-18")] == pytest.approx(2000.0)
    assert stressed.table.loc["Rent"].sum() == base.table.loc["Rent"].sum()  # fixed costs do not change


def test_run_rate_fills_weeks_without_invoices():
    from tests.conftest import make_data
    rows = [{"invoice_date": "2026-09-01", "due_date": d, "paid_date": d, "category": "Customer receipts", "amount": 1200.0}
            for d in pd.date_range("2026-09-28", "2026-12-18", freq="W-FRI").strftime("%Y-%m-%d")]
    forecast = build_forecast(make_data(rows), 0)
    receipts = forecast.table.loc["Customer receipts"]
    assert (receipts.iloc[:2] == 0).all()  # first weeks: only invoices that exist
    assert receipts.iloc[2:].round(2).eq(1200.0).all()  # then the usual weekly amount


def test_history_ends_at_opening_balance(small_data):
    history = actual_history(small_data, MONDAY, 10_000)
    assert len(history) == 13
    assert history["closing"].iloc[-1] == 10_000
    assert history["closing"].iloc[-2] == 10_000 - 3000  # the receipt on 18.12. came in the last week
