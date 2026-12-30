"""KPI formulas, on tables small enough to work out by hand."""

from datetime import date

import pytest

from src import kpis

BASIC = "order_date order_id sales_amount"


@pytest.fixture
def shop(make_sales):
    """January: 100 + 200 + 100 = 400. February: 500. Total: 900.

    Order A1 has two lines. Customer C1 has 2 orders and C2 has 1.
    Costs: 60 + 120 + 60 + 300 = 540.
    """
    return make_sales(
        BASIC + " customer_id product region cost",
        ("2026-01-01", "A1", 100.0, "C1", "Mouse", "North", 60.0),
        ("2026-01-01", "A1", 200.0, "C1", "Phone", "North", 120.0),
        ("2026-01-20", "A2", 100.0, "C2", "Mouse", "South", 60.0),
        ("2026-02-28", "A3", 500.0, "C1", "Phone", "North", 300.0),
    )


# ---------- Each formula ----------

def test_revenue_is_the_sum_of_amounts(shop):
    assert kpis.calculate(shop).revenue == 900


def test_order_with_several_lines_counts_once(shop):
    assert kpis.calculate(shop).orders == 3  # 4 lines, but 3 orders


def test_average_order_value(shop):
    assert kpis.calculate(shop).average_order_value == 300  # 900 / 3


def test_growth(shop):
    # (500 - 400) / 400 * 100
    assert kpis.calculate(shop).growth_percent == pytest.approx(25)


def test_margin(shop):
    result = kpis.calculate(shop)
    assert result.margin_percent == pytest.approx(40)  # (900 - 540) / 900
    assert result.margin_coverage_percent == pytest.approx(100)


def test_margin_uses_only_rows_with_a_cost(make_sales):
    result = kpis.calculate(make_sales(
        BASIC + " cost",
        ("2026-01-01", "A1", 100.0, 80.0),
        ("2026-01-31", "A2", 300.0, None),
    ))
    assert result.margin_percent == pytest.approx(20)  # (100 - 80) / 100
    assert result.margin_coverage_percent == pytest.approx(25)  # 100 / 400


def test_repeat_customers(shop):
    assert kpis.calculate(shop).repeat_customer_percent == 50  # C1 of C1, C2


def test_two_lines_in_one_order_do_not_make_a_repeat_customer(make_sales):
    result = kpis.calculate(make_sales(
        BASIC + " customer_id",
        ("2026-01-01", "A1", 10.0, "C1"),
        ("2026-01-01", "A1", 20.0, "C1"),
    ))
    assert result.repeat_customer_percent == 0


# ---------- Returns ----------

def test_returns_reduce_revenue(make_sales):
    result = kpis.calculate(make_sales(
        BASIC,
        ("2026-01-01", "A1", 500.0),
        ("2026-01-31", "A2", 300.0),
        ("2026-01-31", "A1", -200.0),
    ))
    assert result.revenue == 600
    assert result.orders == 2
    assert result.average_order_value == 300


# ---------- Which months are compared ----------

def test_unfinished_last_month_is_ignored(make_sales):
    result = kpis.calculate(make_sales(
        BASIC,
        ("2026-01-01", "A1", 100.0),
        ("2026-02-28", "A2", 150.0),
        ("2026-03-05", "A3", 9.0),
    ))
    assert not result.periods.last_month_finished
    assert result.periods.latest == date(2026, 2, 1)
    assert result.periods.previous == date(2026, 1, 1)
    assert result.growth_percent == pytest.approx(50)  # 100 to 150
    assert result.revenue == 259  # the other cards still include March
    assert list(result.monthly["finished"]) == [True, True, False]


def test_last_date_decides_if_the_month_is_finished(make_sales):
    # The last sale is on the 27th, but the whole file runs to the 28th.
    data = make_sales(
        BASIC, ("2026-01-05", "A1", 100.0), ("2026-02-27", "A2", 50.0)
    )
    result = kpis.calculate(data, date(2026, 1, 1), date(2026, 2, 28))
    assert result.periods.last_month_finished
    assert result.growth_percent == pytest.approx(-50)


@pytest.mark.parametrize("january", [
    [("2026-01-01", "A1", 100.0), ("2026-01-02", "A1", -100.0)],  # zero
    [("2026-01-01", "A1", -100.0)],  # below zero
    [],  # no January at all
])
def test_growth_is_none_without_a_useful_previous_month(make_sales, january):
    data = make_sales(BASIC, *january, ("2026-02-28", "A2", 50.0))
    assert kpis.calculate(data).growth_percent is None


def test_month_without_sales_shows_as_zero(make_sales):
    monthly = kpis.calculate(make_sales(
        BASIC, ("2026-01-01", "A1", 100.0), ("2026-03-31", "A2", 50.0)
    )).monthly
    assert list(monthly["revenue"]) == [100, 0, 50]


# ---------- Breakdowns ----------

def test_change_by_region(shop):
    table = kpis.calculate(shop).breakdowns["region"].set_index("name")
    # North: 300 in January, 500 in February.
    assert table.loc["North", "revenue"] == 800
    assert table.loc["North", "change"] == 200
    assert table.loc["North", "change_percent"] == pytest.approx(66.6667)
    # South: 100 in January, nothing in February.
    assert table.loc["South", "change"] == -100
    assert table.loc["South", "change_percent"] == -100


def test_new_product_has_no_percent(make_sales):
    table = kpis.calculate(make_sales(
        BASIC + " product",
        ("2026-01-01", "A1", 100.0, "Mouse"),
        ("2026-02-28", "A2", 70.0, "Phone"),
    )).breakdowns["product"].set_index("name")
    assert table.loc["Phone", "change"] == 70
    assert table["change_percent"].isna()["Phone"]


# ---------- Missing optional columns ----------

def test_only_required_columns(make_sales):
    result = kpis.calculate(make_sales(BASIC, ("2026-01-31", "A1", 100.0)))
    assert result.revenue == 100
    assert result.margin_percent is None
    assert result.margin_coverage_percent is None
    assert result.repeat_customer_percent is None
    assert result.breakdowns == {}
