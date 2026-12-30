"""Calculate every number in the app, using SQL.

DuckDB runs SQL directly on a pandas table, so no database server is needed.
In the queries below, "sales" is the cleaned table from src/loader.py.
A name such as $latest is a value that Python passes in to the query.
"""

from dataclasses import dataclass
from datetime import date

import duckdb
import pandas as pd

# Optional text columns we can group revenue by.
BREAKDOWN_FIELDS = ["product", "category", "region"]


@dataclass
class Periods:
    first_date: date
    last_date: date
    last_month_finished: bool
    latest: date | None  # first day of the latest full month
    previous: date | None  # first day of the month before it


@dataclass
class Kpis:
    """None means "cannot be calculated", which the screen shows as n/a."""

    periods: Periods
    revenue: float
    orders: int
    average_order_value: float | None
    growth_percent: float | None
    margin_percent: float | None
    margin_coverage_percent: float | None
    repeat_customer_percent: float | None
    monthly: pd.DataFrame
    breakdowns: dict[str, pd.DataFrame]  # only for columns the file has


# Finds the months to compare.
# Step 1 (dates): the first and last date, passed in by Python. They come from
#   the whole file and the date filter, not from the filtered rows. Otherwise
#   a region with no sale on the 30th would make its month look unfinished.
# Step 2 (months): a month is finished if the data reaches its last day.
#   If the last month is not finished, step back to the month before it.
# Step 3: a month before the data starts becomes NULL (missing).
PERIODS_SQL = """
WITH dates AS (
    SELECT
        CAST($first_date AS DATE) AS first_date,
        CAST($last_date AS DATE) AS last_date
),
months AS (
    SELECT
        first_date,
        last_date,
        last_date = LAST_DAY(last_date) AS finished,
        DATE_TRUNC('month', first_date) AS first_month,
        CASE
            WHEN last_date = LAST_DAY(last_date)
                THEN DATE_TRUNC('month', last_date)
            ELSE DATE_TRUNC('month', last_date) - INTERVAL 1 MONTH
        END AS latest
    FROM dates
)
SELECT
    first_date,
    last_date,
    finished,
    CAST(CASE WHEN latest >= first_month THEN latest END AS DATE),
    CAST(CASE WHEN latest - INTERVAL 1 MONTH >= first_month
              THEN latest - INTERVAL 1 MONTH END AS DATE)
FROM months
"""

# Revenue, orders and average order value, using every row.
# COUNT(DISTINCT ...) counts an order once, even if it has several lines.
# NULLIF turns 0 orders into NULL, so we never divide by zero.
TOTALS_SQL = """
SELECT
    ROUND(SUM(sales_amount), 2) AS revenue,
    COUNT(DISTINCT order_id) AS orders,
    SUM(sales_amount) / NULLIF(COUNT(DISTINCT order_id), 0)
        AS average_order_value
FROM sales
"""

# Revenue growth: the latest full month against the month before it.
# FILTER adds up only the rows of one month.
# If the previous month is missing, zero or negative, CASE returns NULL,
# because a percentage of it would have no meaning.
GROWTH_SQL = """
WITH two_months AS (
    SELECT
        COALESCE(SUM(sales_amount) FILTER (
            DATE_TRUNC('month', order_date) = CAST($latest AS DATE)
        ), 0) AS latest_revenue,
        SUM(sales_amount) FILTER (
            DATE_TRUNC('month', order_date) = CAST($previous AS DATE)
        ) AS previous_revenue
    FROM sales
)
SELECT
    CASE WHEN previous_revenue > 0
         THEN (latest_revenue - previous_revenue) / previous_revenue * 100
    END AS growth_percent
FROM two_months
"""

# Profit margin, using only rows that have a cost.
# The second number is the share of all revenue that those rows cover.
MARGIN_SQL = """
WITH totals AS (
    SELECT
        SUM(sales_amount) AS all_revenue,
        SUM(sales_amount) FILTER (cost IS NOT NULL) AS costed_revenue,
        SUM(cost) AS total_cost
    FROM sales
)
SELECT
    CASE WHEN costed_revenue > 0
         THEN (costed_revenue - total_cost) / costed_revenue * 100
    END AS margin_percent,
    CASE WHEN all_revenue > 0
         THEN COALESCE(costed_revenue, 0) / all_revenue * 100
    END AS coverage_percent
FROM totals
"""

# Repeat customers: the inner query counts the orders of each customer.
# The outer query finds the share of customers with 2 or more.
# Rows without a customer ID are left out.
REPEAT_SQL = """
WITH customers AS (
    SELECT customer_id, COUNT(DISTINCT order_id) AS orders
    FROM sales
    WHERE customer_id IS NOT NULL
    GROUP BY customer_id
)
SELECT
    COUNT(*) FILTER (orders >= 2) * 100.0 / NULLIF(COUNT(*), 0)
        AS repeat_percent
FROM customers
"""

# Revenue by month. all_months lists every month from first to last, and
# LEFT JOIN keeps months without sales, so they show as 0 and not as a gap.
MONTHLY_SQL = """
WITH all_months AS (
    SELECT UNNEST(GENERATE_SERIES(
        DATE_TRUNC('month', CAST($first_date AS DATE)),
        DATE_TRUNC('month', CAST($last_date AS DATE)),
        INTERVAL 1 MONTH
    )) AS month
)
SELECT
    CAST(all_months.month AS DATE) AS month,
    ROUND(COALESCE(SUM(sales.sales_amount), 0), 2) AS revenue,
    LAST_DAY(all_months.month) <= CAST($last_date AS DATE) AS finished
FROM all_months
LEFT JOIN sales
    ON DATE_TRUNC('month', sales.order_date) = all_months.month
GROUP BY all_months.month
ORDER BY all_months.month
"""

# Revenue for each product, category or region. Python replaces {field} with
# one of the names in BREAKDOWN_FIELDS, never with text from the user's file.
# The inner query adds up all dates, the latest month and the previous month.
# The outer query works out the change in rupees and in percent.
# Something not sold in the previous month gets NULL for the percent.
BREAKDOWN_SQL = """
WITH grouped AS (
    SELECT
        COALESCE({field}, '(blank)') AS name,
        SUM(sales_amount) AS revenue,
        SUM(sales_amount) FILTER (
            DATE_TRUNC('month', order_date) = CAST($latest AS DATE)
        ) AS latest_sum,
        SUM(sales_amount) FILTER (
            DATE_TRUNC('month', order_date) = CAST($previous AS DATE)
        ) AS previous_sum
    FROM sales
    GROUP BY COALESCE({field}, '(blank)')
),
filled AS (
    SELECT
        name,
        revenue,
        CASE WHEN CAST($latest AS DATE) IS NOT NULL
             THEN COALESCE(latest_sum, 0) END AS latest_revenue,
        CASE WHEN CAST($previous AS DATE) IS NOT NULL
             THEN COALESCE(previous_sum, 0) END AS previous_revenue
    FROM grouped
)
SELECT
    name,
    ROUND(revenue, 2) AS revenue,
    ROUND(latest_revenue, 2) AS latest_revenue,
    ROUND(previous_revenue, 2) AS previous_revenue,
    ROUND(latest_revenue - previous_revenue, 2) AS change,
    CASE WHEN previous_revenue > 0
         THEN (latest_revenue - previous_revenue) / previous_revenue * 100
    END AS change_percent
FROM filled
ORDER BY revenue DESC, name
"""


def calculate(data, first_date=None, last_date=None):
    """Run every query on the cleaned data. The data needs at least 1 row.

    first_date and last_date are the period the data covers. If they are left
    out, the first and last order dates are used.
    """
    dates = {
        "first_date": first_date or data["order_date"].min().date(),
        "last_date": last_date or data["order_date"].max().date(),
    }
    with duckdb.connect() as connection:  # a new, empty database in memory
        connection.register("sales", data)

        def first_row(sql, values=None):
            return connection.execute(sql, values or {}).fetchone()

        periods = Periods(*first_row(PERIODS_SQL, dates))
        two_months = {"latest": periods.latest, "previous": periods.previous}

        revenue, orders, average_order_value = first_row(TOTALS_SQL)
        (growth,) = first_row(GROWTH_SQL, two_months)

        # These need optional columns, so skip them if the column is missing.
        margin = coverage = repeat = None
        if "cost" in data:
            margin, coverage = first_row(MARGIN_SQL)
        if "customer_id" in data:
            (repeat,) = first_row(REPEAT_SQL)

        monthly = connection.execute(MONTHLY_SQL, dates).df()
        breakdowns = {
            field: connection.execute(
                BREAKDOWN_SQL.format(field=field), two_months
            ).df()
            for field in BREAKDOWN_FIELDS
            if field in data
        }

    return Kpis(
        periods=periods,
        revenue=revenue,
        orders=orders,
        average_order_value=average_order_value,
        growth_percent=growth,
        margin_percent=margin,
        margin_coverage_percent=coverage,
        repeat_customer_percent=repeat,
        monthly=monthly,
        breakdowns=breakdowns,
    )
