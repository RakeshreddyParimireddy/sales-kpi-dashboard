"""Create the two practice files used by the dashboard.

Run from the project folder:
    python scripts/make_sample_data.py

It writes:
    data/sample_sales.csv  about 5,000 clean order lines
    data/messy_sales.csv   50 rows with deliberate mistakes

All data is invented. The seed is fixed, so every run gives the same files.
"""

import calendar
import csv
import random
from datetime import date
from pathlib import Path

SEED = 42
DATA_FOLDER = Path(__file__).resolve().parent.parent / "data"

# The 18 full months: June 2025 to November 2026.
FIRST_YEAR, FIRST_MONTH = 2025, 6
NUMBER_OF_MONTHS = 18

ORDERS_PER_MONTH = 134  # a normal month, before the adjustments below
MONTHLY_GROWTH = 0.01  # the shop grows about 1% a month
NUMBER_OF_CUSTOMERS = 1800

# product: (category, normal price in rupees, cost as a share of the price)
PRODUCTS = {
    "Smartphone 5G": ("Mobiles", 18999, 0.84),
    "Smartphone Pro": ("Mobiles", 42999, 0.82),
    "Feature Phone": ("Mobiles", 1799, 0.80),
    "Laptop 14 inch": ("Computers", 46999, 0.85),
    "Tablet 10 inch": ("Computers", 17999, 0.81),
    "Wireless Mouse": ("Computers", 699, 0.58),
    "Bluetooth Earbuds": ("Audio", 1999, 0.60),
    "Bluetooth Speaker": ("Audio", 2999, 0.63),
    "Soundbar": ("Audio", 8999, 0.70),
    "LED TV 43 inch": ("Home Electronics", 27999, 0.80),
    "Mixer Grinder": ("Home Electronics", 3499, 0.72),
    "Power Bank": ("Accessories", 1299, 0.60),
    "Fast Charger": ("Accessories", 899, 0.52),
    "Phone Case": ("Accessories", 399, 0.40),
}
# How often each product is bought, in the same order as PRODUCTS.
PRODUCT_WEIGHTS = [9, 4, 5, 4, 4, 9, 12, 7, 3, 4, 5, 10, 11, 13]
CHEAP_PRICE = 3000  # items below this are sometimes bought 2 or 3 at a time

# Each region's share of orders.
REGION_SHARE = {"North": 0.27, "South": 0.30, "West": 0.25, "East": 0.18}

# Festival season: 1.70 means 70% more orders than normal.
# Diwali was in October in 2025 and is in November in 2026.
FESTIVAL_RISE = {
    (2025, 9): 1.10, (2025, 10): 1.70, (2025, 11): 1.25,
    (2026, 9): 1.10, (2026, 10): 1.45, (2026, 11): 1.60,
}

# The problem to find: this region loses orders in the last 3 months.
FALLING_REGION = "West"
FALL = {(2026, 9): 0.60, (2026, 10): 0.36, (2026, 11): 0.20}


def list_months():
    """Return the 18 months as (year, month) pairs."""
    months = []
    year, month = FIRST_YEAR, FIRST_MONTH
    for _ in range(NUMBER_OF_MONTHS):
        months.append((year, month))
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return months


def make_customers(rng):
    """Give each region its own customers. Some buy far more than others."""
    customers = {region: [] for region in REGION_SHARE}
    regions = list(REGION_SHARE)
    shares = list(REGION_SHARE.values())
    for number in range(1, NUMBER_OF_CUSTOMERS + 1):
        region = rng.choices(regions, weights=shares)[0]
        customers[region].append(f"C{number:04d}")
    weights = {
        region: [rng.paretovariate(1.5) for _ in ids]
        for region, ids in customers.items()
    }
    return customers, weights


def make_order_lines(rng, product_count):
    """Pick different products for one order and price each line."""
    chosen = []
    while len(chosen) < product_count:
        product = rng.choices(list(PRODUCTS), weights=PRODUCT_WEIGHTS)[0]
        if product not in chosen:
            chosen.append(product)

    lines = []
    for product in chosen:
        category, price, cost_share = PRODUCTS[product]
        quantity = 1
        if price < CHEAP_PRICE:
            quantity = rng.choices([1, 2, 3], weights=[75, 19, 6])[0]
        discount = rng.choice([0, 0, 0, 0.05, 0.10])
        sales_amount = round(price * quantity * (1 - discount))
        cost = round(price * quantity * cost_share)
        lines.append((product, category, quantity, sales_amount, cost))
    return lines


def make_sample_rows(rng):
    """Build every order line, month by month."""
    customers, customer_weights = make_customers(rng)

    # Step 1: decide the date and region of every order.
    orders = []
    for position, (year, month) in enumerate(list_months()):
        days_in_month = calendar.monthrange(year, month)[1]
        for region, share in REGION_SHARE.items():
            expected = ORDERS_PER_MONTH * share
            expected *= (1 + MONTHLY_GROWTH) ** position
            expected *= FESTIVAL_RISE.get((year, month), 1)
            if region == FALLING_REGION:
                expected *= FALL.get((year, month), 1)
            expected *= rng.uniform(0.94, 1.06)  # small natural variation
            for _ in range(round(expected)):
                day = rng.randint(1, days_in_month)
                orders.append((date(year, month, day), region))

    # Step 2: sort by date so order IDs go up with time, then add the lines.
    orders.sort()
    rows = []
    for number, (order_date, region) in enumerate(orders, start=1):
        customer = rng.choices(
            customers[region], weights=customer_weights[region]
        )[0]
        product_count = rng.choices([1, 2, 3, 4], weights=[52, 29, 13, 6])[0]
        for product, category, quantity, amount, cost in make_order_lines(
            rng, product_count
        ):
            rows.append({
                "order_date": order_date.isoformat(),
                "order_id": f"ORD{number:05d}",
                "customer_id": customer,
                "product": product,
                "category": category,
                "region": region,
                "quantity": quantity,
                "sales_amount": amount,
                "cost": cost,
            })
    return rows


def make_messy_rows(rng):
    """Build 47 different rows, break some of them, then repeat 3 good ones."""
    rows = []
    for number in range(1, 48):
        product, category, quantity, amount, cost = make_order_lines(rng, 1)[0]
        order_date = date(2026, rng.choice([10, 11]), rng.randint(1, 30))
        rows.append({
            "Order Dt": order_date.strftime("%d/%m/%Y"),
            "Invoice No": f"INV-{number:03d}",
            "Cust Code": f"C{rng.randint(1, 25):04d}",
            "Item": product,
            "Dept": category,
            "Zone": rng.choice(list(REGION_SHARE)),
            "Qty": quantity,
            "Total Amt (INR)": amount,
            "Cost Price": cost,
        })

    # The numbers below are positions in the list, starting from 0.
    # No row gets two problems, so the bad rows are easy to count by hand.
    for i in (4, 13, 26, 39):  # 4 missing dates
        rows[i]["Order Dt"] = ""
    rows[9]["Order Dt"] = "31/02/2026"  # 2 dates that do not exist
    rows[31]["Order Dt"] = "not known"
    for i in (17, 35):  # 2 missing amounts
        rows[i]["Total Amt (INR)"] = ""
    rows[22]["Total Amt (INR)"] = "to be confirmed"  # 1 text amount

    # Good rows that need care: 2 returns, and amounts written as text.
    for i in (11, 29):
        for column in ("Qty", "Total Amt (INR)", "Cost Price"):
            rows[i][column] = -rows[i][column]
    rows[0].update({
        "Item": "Power Bank", "Dept": "Accessories", "Qty": 1,
        "Total Amt (INR)": "₹1,200", "Cost Price": 779,
    })
    for i in (2, 6, 15, 20, 24, 33, 37, 42):
        rows[i]["Total Amt (INR)"] = f"₹{rows[i]['Total Amt (INR)']:,}"
    for i in (7, 19, 28, 44):
        rows[i]["Total Amt (INR)"] = f"{rows[i]['Total Amt (INR)']:,}"

    # 3 exact duplicates of good rows. Insert from the end of the list
    # so the earlier positions do not move.
    for original, new_position in ((40, 45), (21, 30), (3, 8)):
        rows.insert(new_position, dict(rows[original]))
    return rows


def save_csv(rows, filename):
    """Write the rows. utf-8-sig lets Excel show the ₹ sign correctly."""
    path = DATA_FOLDER / filename
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Created {path.name}: {len(rows)} rows")


def main():
    DATA_FOLDER.mkdir(exist_ok=True)
    save_csv(make_sample_rows(random.Random(SEED)), "sample_sales.csv")
    save_csv(make_messy_rows(random.Random(SEED + 1)), "messy_sales.csv")


if __name__ == "__main__":
    main()
