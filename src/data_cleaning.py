"""Data cleaning and validation with Pandas.

Nothing is dropped silently. Every row that is rejected is recorded with the
table, its line number in the CSV file, the reason and its original values
(see write_logs() and the logs/ folder). Rows that are kept but repaired are
counted in the run summary.

MISSING-VALUE POLICY
  Required for analysis -> the row is REJECTED when the value is missing:
    customers    customer_id, customer_name
    categories   category_id, category_name
    products     product_id, product_name, price, cost_price, category_id
    orders       order_id, customer_id, order_date, order_status
    order_items  order_item_id, order_id, product_id, quantity
  Optional or safely repairable -> the row is KEPT and the value is FILLED:
    customers.city                missing -> 'Unknown'
    customers.email               missing -> left empty (NULL)
    customers.registration_date   missing or unreadable -> left empty (NULL)
    products.stock_quantity       missing -> 0 (stock is not used in sales or profit)
    order_items.unit_price        missing -> the product's list price
                                  (may overstate revenue slightly if the line was discounted)

  Why cost_price and quantity are never guessed: a made-up cost or quantity
  would silently distort profit and revenue, so a clear rejection in the log
  is the more honest result.

OTHER RULES
  * Text is trimmed; city and order_status are title-cased ('delivered' -> 'Delivered').
  * Emails are lower-cased. A badly formatted email rejects the row; a repeated
    email rejects the later row (the first one is kept).
  * Duplicate ids reject the later row.
  * Rows that point to a parent that was rejected (unknown customer, product or
    order) are rejected too, and the log says so.
  * An order whose items were all rejected is rejected as well.
  * Dates must be ISO format (YYYY-MM-DD).
"""
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import pandas as pd

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
VALID_STATUSES = {"Delivered", "Pending", "Cancelled"}
TABLE_ORDER = ["customers", "categories", "products", "orders", "order_items"]
REQUIRED_COLUMNS = {
    "customers": ["customer_id", "customer_name", "email", "city", "registration_date"],
    "categories": ["category_id", "category_name"],
    "products": ["product_id", "product_name", "category_id", "price", "cost_price", "stock_quantity"],
    "orders": ["order_id", "customer_id", "order_date", "order_status"],
    "order_items": ["order_item_id", "order_id", "product_id", "quantity", "unit_price"],
}
LOG_COLUMNS = ["table", "csv_line", "reason", "row_data"]


# ---------------------------------------------------------------- logging

class CleaningLog:
    """Collects rejected rows and counts of repaired values."""

    def __init__(self):
        self._parts = []
        self.rejected_counts = defaultdict(int)       # table -> rows rejected
        self.reasons = defaultdict(int)               # (table, reason) -> rows
        self.fills = defaultdict(int)                 # (table, description) -> values

    def reject(self, table, raw, index, reason):
        if len(index) == 0:
            return
        rows = raw.loc[index]
        records = rows.astype(object).where(rows.notna(), None).to_dict("records")
        self._parts.append(
            pd.DataFrame(
                {
                    "table": table,
                    # line 1 of the CSV is the header, so data row 0 is line 2
                    "csv_line": [int(i) + 2 for i in index],
                    "reason": reason,
                    "row_data": [json.dumps(r, default=str, ensure_ascii=False) for r in records],
                }
            )
        )
        self.rejected_counts[table] += len(index)
        self.reasons[(table, reason)] += len(index)

    def fill(self, table, description, count):
        if count:
            self.fills[(table, description)] += int(count)

    def rejected_frame(self):
        if not self._parts:
            return pd.DataFrame(columns=LOG_COLUMNS)
        return pd.concat(self._parts, ignore_index=True)[LOG_COLUMNS]


def drop_rows(df, mask, raw, log, table, reason):
    """Remove the rows where mask is True, record them in the log, return the rest."""
    mask = mask.fillna(False).astype(bool)
    log.reject(table, raw, df.index[mask.values], reason)
    return df.loc[~mask]


# ---------------------------------------------------------------- helpers

def _text(series):
    """Trim spaces; empty strings become missing (NA)."""
    s = series.astype("string").str.strip()
    return s.mask(s.eq("").fillna(False))


def _to_date(series):
    return pd.to_datetime(series, errors="coerce", format="ISO8601").dt.date


def _whole(series):
    """True where the value is present and a whole number."""
    return series.notna() & (series % 1 == 0)


def _count_changed(clean, raw):
    """How many kept values differ from the original text (spacing or casing fixed)."""
    raw_aligned = raw.loc[clean.index]
    both = clean.notna() & raw_aligned.notna()
    return int((clean[both].astype(object) != raw_aligned[both].astype(object)).sum())


def _finalize(df):
    """Plain Python objects with None for missing values, ready for to_sql."""
    return df.astype(object).where(df.notna(), None)


def _check_columns(raw):
    for table, columns in REQUIRED_COLUMNS.items():
        missing = [c for c in columns if c not in raw[table].columns]
        if missing:
            raise ValueError(
                f"{table}.csv is missing column(s): {', '.join(missing)}. "
                "Re-run python src/generate_data.py (or add the column)."
            )


# ---------------------------------------------------------------- tables

def clean_customers(raw, log):
    t = "customers"
    df = raw.copy()
    df["customer_id"] = pd.to_numeric(df["customer_id"], errors="coerce")
    df["customer_name"] = _text(df["customer_name"])
    df["email"] = _text(df["email"]).str.lower()
    df["city"] = _text(df["city"]).str.title()
    df["registration_date"] = _to_date(df["registration_date"])

    df = drop_rows(df, ~_whole(df["customer_id"]), raw, log, t, "missing or non-integer customer_id")
    df = drop_rows(df, df["customer_id"].duplicated(), raw, log, t, "duplicate customer_id")
    df = drop_rows(df, df["customer_name"].isna(), raw, log, t, "missing customer_name")
    bad_email = df["email"].notna() & ~df["email"].str.match(EMAIL_PATTERN, na=False)
    df = drop_rows(df, bad_email, raw, log, t, "invalid email format")
    df = drop_rows(
        df, df["email"].notna() & df["email"].duplicated(), raw, log, t,
        "duplicate email (first row kept)",
    )

    log.fill(t, "city spacing/casing tidied", _count_changed(df["city"], raw["city"]))
    log.fill(t, "missing city filled with 'Unknown'", df["city"].isna().sum())
    df["city"] = df["city"].fillna("Unknown")
    log.fill(t, "missing email left empty (NULL)", df["email"].isna().sum())
    log.fill(t, "missing or unreadable registration_date left empty (NULL)", df["registration_date"].isna().sum())
    df["customer_id"] = df["customer_id"].astype(int)
    return df


def clean_categories(raw, log):
    t = "categories"
    df = raw.copy()
    df["category_id"] = pd.to_numeric(df["category_id"], errors="coerce")
    df["category_name"] = _text(df["category_name"])

    df = drop_rows(df, ~_whole(df["category_id"]), raw, log, t, "missing or non-integer category_id")
    df = drop_rows(df, df["category_id"].duplicated(), raw, log, t, "duplicate category_id")
    df = drop_rows(df, df["category_name"].isna(), raw, log, t, "missing category_name")
    df = drop_rows(df, df["category_name"].duplicated(), raw, log, t, "duplicate category_name")
    df["category_id"] = df["category_id"].astype(int)
    return df


def clean_products(raw, valid_category_ids, log):
    t = "products"
    df = raw.copy()
    for col in ("product_id", "category_id", "price", "cost_price", "stock_quantity"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["product_name"] = _text(df["product_name"])

    df = drop_rows(df, ~_whole(df["product_id"]), raw, log, t, "missing or non-integer product_id")
    df = drop_rows(df, df["product_id"].duplicated(), raw, log, t, "duplicate product_id")
    df = drop_rows(df, df["product_name"].isna(), raw, log, t, "missing product_name")
    df = drop_rows(df, df["price"].isna(), raw, log, t, "missing or non-numeric price")
    df = drop_rows(df, df["price"] < 0, raw, log, t, "negative price")
    df = drop_rows(df, df["cost_price"].isna(), raw, log, t, "missing or non-numeric cost_price")
    df = drop_rows(df, df["cost_price"] < 0, raw, log, t, "negative cost_price")
    df = drop_rows(
        df, df["category_id"].isna() | ~df["category_id"].isin(valid_category_ids), raw, log, t,
        "category_id missing or not in cleaned categories",
    )
    bad_stock = df["stock_quantity"].notna() & ((df["stock_quantity"] < 0) | (df["stock_quantity"] % 1 != 0))
    df = drop_rows(df, bad_stock, raw, log, t, "negative or non-integer stock_quantity")

    log.fill(t, "missing stock_quantity set to 0", df["stock_quantity"].isna().sum())
    df["stock_quantity"] = df["stock_quantity"].fillna(0).astype(int)
    for col in ("product_id", "category_id"):
        df[col] = df[col].astype(int)
    return df


def clean_orders(raw, valid_customer_ids, log):
    t = "orders"
    df = raw.copy()
    df["order_id"] = pd.to_numeric(df["order_id"], errors="coerce")
    df["customer_id"] = pd.to_numeric(df["customer_id"], errors="coerce")
    df["order_status"] = _text(df["order_status"]).str.title()
    df["order_date"] = _to_date(df["order_date"])

    df = drop_rows(df, ~_whole(df["order_id"]), raw, log, t, "missing or non-integer order_id")
    df = drop_rows(df, df["order_id"].duplicated(), raw, log, t, "duplicate order_id")
    df = drop_rows(df, df["customer_id"].isna(), raw, log, t, "missing customer_id")
    df = drop_rows(
        df, ~df["customer_id"].isin(valid_customer_ids), raw, log, t,
        "customer_id not in cleaned customers (unknown or rejected)",
    )
    df = drop_rows(df, df["order_date"].isna(), raw, log, t, "missing or unreadable order_date")
    df = drop_rows(df, df["order_status"].isna(), raw, log, t, "missing order_status")
    df = drop_rows(df, ~df["order_status"].isin(VALID_STATUSES), raw, log, t, "invalid order_status")

    log.fill(t, "order_status spacing/casing tidied", _count_changed(df["order_status"], raw["order_status"]))
    df["order_id"] = df["order_id"].astype(int)
    df["customer_id"] = df["customer_id"].astype(int)
    return df


def clean_order_items(raw, valid_order_ids, products, log):
    t = "order_items"
    df = raw.copy()
    for col in ("order_item_id", "order_id", "product_id", "quantity", "unit_price"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    valid_product_ids = set(products["product_id"])

    df = drop_rows(df, ~_whole(df["order_item_id"]), raw, log, t, "missing or non-integer order_item_id")
    df = drop_rows(df, df["order_item_id"].duplicated(), raw, log, t, "duplicate order_item_id")
    df = drop_rows(df, df["quantity"].isna(), raw, log, t, "missing or non-numeric quantity")
    df = drop_rows(df, df["quantity"] % 1 != 0, raw, log, t, "quantity is not a whole number")
    df = drop_rows(df, df["quantity"] <= 0, raw, log, t, "quantity is zero or negative")
    df = drop_rows(
        df, df["order_id"].isna() | ~df["order_id"].isin(valid_order_ids), raw, log, t,
        "order_id not in cleaned orders (unknown or rejected)",
    )
    df = drop_rows(
        df, df["product_id"].isna() | ~df["product_id"].isin(valid_product_ids), raw, log, t,
        "product_id not in cleaned products (unknown or rejected)",
    )
    df = drop_rows(df, df["unit_price"] < 0, raw, log, t, "negative unit_price")

    # Missing unit_price: use the product's list price
    missing_price = df["unit_price"].isna()
    price_map = products.set_index("product_id")["price"]
    df.loc[missing_price, "unit_price"] = df.loc[missing_price, "product_id"].astype(int).map(price_map)
    log.fill(t, "missing unit_price filled with the product's list price", missing_price.sum())

    for col in ("order_item_id", "order_id", "product_id", "quantity"):
        df[col] = df[col].astype(int)
    return df


# ---------------------------------------------------------------- everything

def clean_all(raw):
    """raw: dict of DataFrames (all text columns) keyed by table name.

    Returns (clean, log): a dict of cleaned DataFrames and a CleaningLog.
    """
    _check_columns(raw)
    log = CleaningLog()

    customers = clean_customers(raw["customers"], log)
    categories = clean_categories(raw["categories"], log)
    products = clean_products(raw["products"], set(categories["category_id"]), log)
    orders = clean_orders(raw["orders"], set(customers["customer_id"]), log)
    items = clean_order_items(raw["order_items"], set(orders["order_id"]), products, log)

    # An order with no valid item has no revenue or profit and would distort order counts
    orders = drop_rows(
        orders, ~orders["order_id"].isin(items["order_id"]), raw["orders"], log, "orders",
        "no valid order_items left for this order",
    )

    clean = {
        "customers": _finalize(customers),
        "categories": _finalize(categories),
        "products": _finalize(products),
        "orders": _finalize(orders),
        "order_items": _finalize(items),
    }
    return clean, log


def summarize(log, raw, clean):
    """Plain-text run summary. Also checks that every raw row was kept or rejected."""
    lines = []
    total_rejected = 0
    for name in TABLE_ORDER:
        n_in, n_kept = len(raw[name]), len(clean[name])
        n_rejected = log.rejected_counts.get(name, 0)
        if n_in != n_kept + n_rejected:
            raise ValueError(
                f"{name}: {n_in} rows read but {n_kept} kept + {n_rejected} rejected. "
                "A row went missing without being logged."
            )
        lines.append(f"{name}: {n_in} read, {n_kept} kept, {n_rejected} rejected")
        for (table, reason), count in log.reasons.items():
            if table == name:
                lines.append(f"    rejected {count:>6} x {reason}")
        for (table, description), count in log.fills.items():
            if table == name:
                lines.append(f"    repaired {count:>6} x {description}")
        total_rejected += n_rejected
    lines.append(f"Total rejected rows: {total_rejected}")
    return "\n".join(lines)


def write_logs(log, raw, clean, log_dir, source):
    """Write logs/rejected_rows.csv (overwritten) and append to logs/cleaning.log.

    Returns the summary text.
    """
    summary = summarize(log, raw, clean)
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    # utf-8-sig so the file opens correctly in Excel
    log.rejected_frame().to_csv(log_dir / "rejected_rows.csv", index=False, encoding="utf-8-sig")

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(log_dir / "cleaning.log", "a", encoding="utf-8") as handle:
        handle.write(f"=== Cleaning run {stamp} | source: {source} ===\n{summary}\n\n")
    return summary
