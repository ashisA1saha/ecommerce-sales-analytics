"""Generate a larger, repeatable e-commerce dataset (several thousand orders).

Usage (from the project root):
    python src/generate_data.py                       # defaults: 4,000 customers
    python src/generate_data.py --customers 8000 --seed 7
    python src/generate_data.py --no-dirty            # perfectly clean data
    python src/generate_data.py --out data/other      # write somewhere else

Writes customers.csv, categories.csv, products.csv, orders.csv and
order_items.csv. The same --seed always produces the same files.

What the data looks like
  * 5 categories, 40 products, each with a list price and a cost_price.
    Margins differ by category (electronics are thin, books are rich).
  * Customers register between 2024-07 and 2026-11. Most place one order,
    some place several, and about 8% never order. Repeat customers wait
    roughly 1 to 2 months between orders.
  * Orders run from 2025-01-01 to 2026-11-30. Statuses are Delivered,
    Pending (mostly very recent orders) and Cancelled (more likely on
    large baskets).
  * About 15% of order lines are sold at a 5-15% discount, so unit_price
    is sometimes below the product's list price. This is why profit uses
    unit_price and not price.

Deliberately dirty rows (about 1% by default, set with --dirty-rate)
  Real-world files are messy, and src/data_cleaning.py has to deal with it:
  missing cities / emails / dates, messy casing and spacing, invalid and
  duplicate emails, blank names, missing or impossible quantities, missing
  unit prices, unknown product ids, bad order dates, missing order
  statuses, missing customer ids and duplicated order rows. The customer and
  product rows that cleaning REJECTS (invalid or duplicate email, blank name,
  bad products) are EXTRA rows with no orders attached, so they never remove
  real sales. Rows that cleaning only FIXES (missing city, messy spacing,
  casing) are mixed into real customers.
"""
import argparse
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

START_DATE = date(2025, 1, 1)       # first possible order
END_DATE = date(2026, 11, 30)       # last possible order
REG_START = date(2024, 7, 1)        # earliest customer registration
REG_END = date(2026, 11, 20)        # latest customer registration

CATEGORIES = [
    (1, "Electronics"),
    (2, "Home and Kitchen"),
    (3, "Stationery"),
    (4, "Fashion"),
    (5, "Books"),
]

# (low, high) profit margin on list price, by category id
CATEGORY_MARGIN = {
    1: (0.10, 0.22),
    2: (0.28, 0.40),
    3: (0.38, 0.50),
    4: (0.24, 0.38),
    5: (0.36, 0.48),
}

# (product_name, category_id, list price in rupees). Ids 1-15 match data/sample.
PRODUCT_SPECS = [
    ("Wireless Mouse", 1, 799), ("USB-C Cable", 1, 299),
    ("Bluetooth Speaker", 1, 1999), ("Power Bank 10000mAh", 1, 1499),
    ("Desk Lamp", 2, 899), ("Water Bottle", 2, 399), ("Non-stick Pan", 2, 1199),
    ("Notebook Pack", 3, 249), ("Gel Pen Set", 3, 149),
    ("Cotton T-Shirt", 4, 599), ("Running Shoes", 4, 2499), ("Denim Jacket", 4, 2199),
    ("Python Crash Course", 5, 699), ("SQL Cookbook", 5, 799),
    ("Data Engineering Basics", 5, 999),
    ("Wireless Earbuds", 1, 2499), ("Smart Watch", 1, 3999),
    ("Phone Stand", 1, 349), ("Laptop Sleeve", 1, 899),
    ("Steel Tiffin Box", 2, 649), ("Electric Kettle", 2, 1299),
    ("Cotton Bedsheet", 2, 1099), ("Coffee Mug Set", 2, 549),
    ("Storage Containers", 2, 799),
    ("Sticky Notes", 3, 129), ("Highlighter Pack", 3, 199), ("A5 Planner", 3, 449),
    ("Geometry Box", 3, 179), ("Marker Set", 3, 349), ("Desk Organiser", 3, 599),
    ("Leather Wallet", 4, 799), ("Sports Socks 3-Pack", 4, 299),
    ("Formal Shirt", 4, 1299), ("Canvas Backpack", 4, 1499), ("Sunglasses", 4, 999),
    ("Learning Pandas", 5, 899), ("Practical Statistics", 5, 1099),
    ("Business Analytics Handbook", 5, 849), ("Dashboard Design Guide", 5, 749),
    ("PostgreSQL Internals Explained", 5, 1299),
]

# (city, weight)
CITIES = [
    ("Kolkata", 14), ("Mumbai", 14), ("Delhi", 14), ("Bengaluru", 12),
    ("Hyderabad", 9), ("Chennai", 9), ("Pune", 8), ("Ahmedabad", 5),
    ("Jaipur", 4), ("Lucknow", 4), ("Kochi", 4), ("Patna", 3),
]

FIRST_NAMES = [
    "Aarav", "Priya", "Rohan", "Ananya", "Vikram", "Sneha", "Arjun", "Meera",
    "Kabir", "Isha", "Rahul", "Diya", "Aditya", "Neha", "Sourav", "Tanvi",
    "Manish", "Pooja", "Farhan", "Kavya", "Nikhil", "Riya", "Siddharth", "Aisha",
    "Karan", "Shreya", "Dev", "Nandini", "Imran", "Lakshmi",
]
LAST_NAMES = [
    "Sharma", "Das", "Mehta", "Iyer", "Singh", "Patel", "Nair", "Reddy", "Khan",
    "Gupta", "Bose", "Joshi", "Rao", "Verma", "Ghosh", "Kulkarni", "Yadav",
    "Menon", "Ali", "Shetty", "Banerjee", "Chopra", "Desai", "Mukherjee", "Pillai",
]

# Number of orders a customer places, and how likely each count is
ORDER_COUNTS = [0, 1, 2, 3, 4, 5, 6]
ORDER_COUNT_WEIGHTS = [8, 52, 22, 9, 5, 3, 1]


# ---------------------------------------------------------------- clean data

def build_products(rng):
    rows = []
    for product_id, (name, category_id, price) in enumerate(PRODUCT_SPECS, start=1):
        low, high = CATEGORY_MARGIN[category_id]
        cost = round(price * (1 - rng.uniform(low, high)))
        rows.append(
            {
                "product_id": product_id,
                "product_name": name,
                "category_id": category_id,
                "price": float(price),
                "cost_price": float(cost),
                "stock_quantity": rng.randint(30, 500),
            }
        )
    return pd.DataFrame(rows)


def build_customers(rng, count):
    city_names = [c for c, _ in CITIES]
    city_weights = [w for _, w in CITIES]
    span = (REG_END - REG_START).days
    rows = []
    for customer_id in range(1, count + 1):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        registered = REG_START + timedelta(days=rng.randint(0, span))
        rows.append(
            {
                "customer_id": customer_id,
                "customer_name": f"{first} {last}",
                # the id in the address keeps every email unique
                "email": f"{first.lower()}.{last.lower()}{customer_id}@example.com",
                "city": rng.choices(city_names, weights=city_weights)[0],
                "registration_date": registered.isoformat(),
            }
        )
    return pd.DataFrame(rows)


def pick_status(rng, order_date, total):
    r = rng.random()
    if (END_DATE - order_date).days < 10:       # very recent orders are mostly Pending
        if r < 0.65:
            return "Pending"
        return "Delivered" if r < 0.93 else "Cancelled"
    cancel_chance = 0.07 + (0.06 if total > 5000 else 0.0)   # big baskets cancel more
    if r < cancel_chance:
        return "Cancelled"
    if r < cancel_chance + 0.02:
        return "Pending"
    return "Delivered"


def build_orders_and_items(rng, customers, products):
    product_ids = products["product_id"].tolist()
    prices = dict(zip(product_ids, products["price"].tolist()))
    # Cheaper products sell more often; the random factor spreads popularity out
    popularity = [(1 / prices[p] ** 0.35) * rng.uniform(0.6, 1.4) for p in product_ids]

    # 1) when does each customer order?
    placed = []
    for cust in customers.to_dict("records"):
        n_orders = rng.choices(ORDER_COUNTS, weights=ORDER_COUNT_WEIGHTS)[0]
        if n_orders == 0:
            continue
        registered = date.fromisoformat(cust["registration_date"])
        if registered < START_DATE:
            # Registered before the data window: their first order can fall anywhere in
            # it. Without this, all of them would order in January 2025 (a fake spike).
            when = START_DATE + timedelta(days=rng.randint(0, 540))
        else:
            when = registered + timedelta(days=rng.randint(0, 30))
        for _ in range(n_orders):
            if when > END_DATE:
                break
            placed.append((when, cust["customer_id"]))
            when += timedelta(days=3 + int(rng.expovariate(1 / 45)))
    placed.sort()          # order ids run in date order

    # 2) what is in each order?
    order_rows, item_rows = [], []
    item_id = 1
    for order_id, (when, customer_id) in enumerate(placed, start=1):
        n_items = min(rng.choices([1, 2, 3, 4], weights=[55, 28, 12, 5])[0], len(product_ids))
        pool = list(zip(product_ids, popularity))
        chosen = []
        for _ in range(n_items):          # pick without repeating a product
            pos = rng.choices(range(len(pool)), weights=[w for _, w in pool])[0]
            chosen.append(pool.pop(pos)[0])

        total = 0.0
        for product_id in chosen:
            list_price = prices[product_id]
            if list_price < 500:
                quantity = rng.choices([1, 2, 3, 4, 5], weights=[40, 25, 15, 10, 10])[0]
            else:
                quantity = rng.choices([1, 2, 3], weights=[72, 20, 8])[0]
            unit_price = list_price
            if rng.random() < 0.15:       # a discounted line
                unit_price = float(round(list_price * rng.uniform(0.85, 0.95)))
            item_rows.append(
                {
                    "order_item_id": item_id,
                    "order_id": order_id,
                    "product_id": product_id,
                    "quantity": quantity,
                    "unit_price": unit_price,
                }
            )
            total += quantity * unit_price
            item_id += 1

        order_rows.append(
            {
                "order_id": order_id,
                "customer_id": customer_id,
                "order_date": when.isoformat(),
                "order_status": pick_status(rng, when, total),
            }
        )
    return pd.DataFrame(order_rows), pd.DataFrame(item_rows)


# ---------------------------------------------------------------- dirty data

def take(rng, size, counts):
    """Pick disjoint random row positions: one list per entry in counts."""
    picked = rng.sample(range(size), sum(counts))
    groups, pos = [], 0
    for count in counts:
        groups.append(picked[pos:pos + count])
        pos += count
    return groups


def dirty_customers(rng, df, rate):
    df = df.copy()
    n = len(df)
    sizes = [max(1, round(n * p)) for p in (0.02, 0.03, 0.015, 0.01)]
    miss_city, messy_city, miss_email, miss_reg = take(rng, n, sizes)

    df.loc[miss_city, "city"] = None
    for i in messy_city:
        city = df.at[i, "city"]
        df.at[i, "city"] = rng.choice([f"  {city.lower()}  ", city.upper()])
    df.loc[miss_email, "email"] = None
    df.loc[miss_reg, "registration_date"] = None

    # Extra rows with no orders, so rejecting them never removes real sales
    k = max(3, round(n * rate / 2))
    real_emails = df["email"].dropna().tolist()
    extra = []
    next_id = n + 1
    for j in range(k):                      # invalid email format
        extra.append(
            {
                "customer_id": next_id, "customer_name": f"Invalid Email {j + 1}",
                "email": rng.choice(["not-an-email", "missing-at-sign.com", "user@@example", "user@nodot"]),
                "city": "Delhi", "registration_date": "2025-06-01",
            }
        )
        next_id += 1
    for j in range(k):                      # same email as an existing customer
        extra.append(
            {
                "customer_id": next_id, "customer_name": f"Duplicate Person {j + 1}",
                "email": rng.choice(real_emails),
                "city": "Mumbai", "registration_date": "2025-07-01",
            }
        )
        next_id += 1
    for j in range(max(2, k // 2)):         # blank name
        extra.append(
            {
                "customer_id": next_id, "customer_name": rng.choice(["", "   "]),
                "email": f"blank.name{j + 1}@example.com",
                "city": "Pune", "registration_date": "2025-08-01",
            }
        )
        next_id += 1
    counts = {
        "missing city": len(miss_city), "messy city text": len(messy_city),
        "missing email": len(miss_email), "missing registration date": len(miss_reg),
        "extra invalid-email rows": k, "extra duplicate-email rows": k,
        "extra blank-name rows": max(2, k // 2),
    }
    return pd.concat([df, pd.DataFrame(extra)], ignore_index=True), counts


def dirty_products(df):
    extra = [
        {"product_id": len(df) + 1, "product_name": "Mystery Gadget", "category_id": 1,
         "price": 999.0, "cost_price": None, "stock_quantity": 10},           # no cost_price
        {"product_id": len(df) + 2, "product_name": "Pricing Error Item", "category_id": 3,
         "price": -50.0, "cost_price": 20.0, "stock_quantity": 15},           # negative price
        {"product_id": len(df) + 3, "product_name": "Unknown Category Item", "category_id": 99,
         "price": 499.0, "cost_price": 250.0, "stock_quantity": 20},          # category does not exist
        {"product_id": len(df) + 4, "product_name": "Ghost Item", "category_id": 2,
         "price": 699.0, "cost_price": 400.0, "stock_quantity": None},        # no stock figure
    ]
    out = pd.concat([df, pd.DataFrame(extra)], ignore_index=True)
    out["stock_quantity"] = out["stock_quantity"].astype("Int64")
    return out, {"extra bad product rows": len(extra)}


def dirty_orders(rng, df, rate):
    df = df.copy()
    n = len(df)
    k = max(2, round(n * rate / 4))
    case_idx, miss_status, bad_date, miss_cust, dup_idx = take(
        rng, n, [max(1, round(n * 0.01)), k, k, k, k]
    )
    df["customer_id"] = df["customer_id"].astype("Int64")

    for i in case_idx:                      # fixable: casing and spaces
        status = df.at[i, "order_status"]
        df.at[i, "order_status"] = rng.choice([status.lower(), status.upper(), f" {status} "])
    df.loc[miss_status, "order_status"] = None
    for i in bad_date:
        df.at[i, "order_date"] = rng.choice(["not a date", "2025-02-30", "2025-13-01"])
    df.loc[miss_cust, "customer_id"] = pd.NA

    dups = df.iloc[dup_idx]                 # exact copies of valid rows
    counts = {
        "status casing/spacing": len(case_idx), "missing status": len(miss_status),
        "bad order date": len(bad_date), "missing customer id": len(miss_cust),
        "duplicated order rows": len(dup_idx),
    }
    return pd.concat([df, dups], ignore_index=True), counts


def dirty_items(rng, df, rate):
    df = df.copy()
    n = len(df)
    k = max(2, round(n * rate / 4))
    miss_price, miss_qty, bad_qty, bad_prod = take(rng, n, [k * 2, k, k, k])
    df["quantity"] = df["quantity"].astype("Int64")

    df.loc[miss_price, "unit_price"] = float("nan")     # cleaning fills from list price
    df.loc[miss_qty, "quantity"] = pd.NA                # cleaning rejects
    for i in bad_qty:
        df.at[i, "quantity"] = rng.choice([0, -1])      # cleaning rejects
    df.loc[bad_prod, "product_id"] = 9999               # product does not exist
    counts = {
        "missing unit price": len(miss_price), "missing quantity": len(miss_qty),
        "zero/negative quantity": len(bad_qty), "unknown product id": len(bad_prod),
    }
    return df, counts


# ---------------------------------------------------------------- main

def write_csv(df, path):
    # float_format keeps prices as 799.00; missing values are written as empty cells
    df.to_csv(path, index=False, float_format="%.2f")


def main():
    parser = argparse.ArgumentParser(description="Generate the e-commerce CSV files")
    parser.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    parser.add_argument("--customers", type=int, default=4000,
                        help="number of customers (default 4000, about 6,000 orders)")
    parser.add_argument("--dirty-rate", type=float, default=0.01,
                        help="share of dirty rows to inject, 0 to 0.1 (default 0.01)")
    parser.add_argument("--no-dirty", action="store_true", help="skip the dirty rows")
    parser.add_argument("--out", default=str(ROOT / "data"), help="output folder (default data/)")
    args = parser.parse_args()

    if args.customers < 100:
        parser.error("--customers must be at least 100")
    if not 0 <= args.dirty_rate <= 0.1:
        parser.error("--dirty-rate must be between 0 and 0.1")

    rng = random.Random(args.seed)
    categories = pd.DataFrame(CATEGORIES, columns=["category_id", "category_name"])
    products = build_products(rng)
    customers = build_customers(rng, args.customers)
    orders, items = build_orders_and_items(rng, customers, products)
    n_clean = {"customers": len(customers), "orders": len(orders), "order_items": len(items)}

    injected = {}
    if not args.no_dirty:
        customers, injected["customers"] = dirty_customers(rng, customers, args.dirty_rate)
        products, injected["products"] = dirty_products(products)
        orders, injected["orders"] = dirty_orders(rng, orders, args.dirty_rate)
        items, injected["order_items"] = dirty_items(rng, items, args.dirty_rate)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, df in (
        ("customers", customers), ("categories", categories), ("products", products),
        ("orders", orders), ("order_items", items),
    ):
        write_csv(df, out / f"{name}.csv")
        print(f"  wrote {len(df):>6} row(s) -> {out / (name + '.csv')}")

    print(f"\nSeed {args.seed}. Clean rows before dirt: {n_clean}")
    for table, counts in injected.items():
        print(f"Dirty rows injected into {table}: {counts}")
    if args.no_dirty:
        print("Dirty rows: none (--no-dirty)")


if __name__ == "__main__":
    main()
