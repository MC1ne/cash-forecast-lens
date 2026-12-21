import pandas as pd
import pytest

from app.forecast import build_forecast
from app.kpis import liquidity, receivables_aging, working_capital

MONDAY = pd.Timestamp("2026-12-21")


def test_dso_is_weighted_by_amount(small_data):
    result = working_capital(small_data, MONDAY)
    # 1000 EUR paid after 38 days, 3000 EUR after 37 days
    assert result["dso_days"] == pytest.approx((1000 * 38 + 3000 * 37) / 4000, abs=0.05)
    assert result["avg_customer_delay_days"] == 7.0
    assert result["open_payables"] == -500.0


def test_aging_buckets(small_data):
    aging = receivables_aging(small_data, MONDAY)
    assert aging.loc["Customer A", "Not due"] == 2000.0
    assert aging.loc["US Corp", "Total"] == pytest.approx(1000.0)


def test_liquidity_finds_lowest_week(small_data):
    forecast = build_forecast(small_data, 1000)
    result = liquidity(forecast.balances, credit_line=5000, min_cash=800)
    assert result["min_balance"] == forecast.balances["closing"].min()
    assert result["headroom"] == pytest.approx(result["min_balance"] + 5000)
    assert result["weeks_below_min_cash"] == int((forecast.balances["closing"] < 800).sum())
