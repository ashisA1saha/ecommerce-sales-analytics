"""Load the CSV files into PostgreSQL.

Usage (from the project root):
    python src/data_import.py --init             # create tables from database/schema.sql, then load data/
    python src/data_import.py                    # clear tables and reload (tables must exist)
    python src/data_import.py --init --sample    # load the original 40-order set in data/sample/
    python src/data_import.py --data-dir PATH    # load CSVs from another folder

Every run cleans the data first and writes:
    logs/rejected_rows.csv   every rejected row, with the reason (overwritten each run)
    logs/cleaning.log        a summary of each run (appended)
"""
import argparse
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from data_cleaning import clean_all, write_logs
from database import engine

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
LOG_DIR = ROOT / "logs"
SCHEMA_FILE = ROOT / "database" / "schema.sql"

# Parents first, so foreign keys are always satisfied
LOAD_ORDER = ["customers", "categories", "products", "orders", "order_items"]
ID_COLUMNS = {
    "customers": "customer_id",
    "categories": "category_id",
    "products": "product_id",
    "orders": "order_id",
    "order_items": "order_item_id",
}


def read_csvs(data_dir):
    """Read every CSV as text, so the rejected-rows log shows exactly what the file held."""
    raw = {}
    for name in LOAD_ORDER:
        path = Path(data_dir) / f"{name}.csv"
        if not path.exists():
            raise SystemExit(
                f"Missing {path}.\n"
                "Create the data first with:  python src/generate_data.py\n"
                "or use the small sample set:  python src/data_import.py --init --sample"
            )
        raw[name] = pd.read_csv(path, dtype=str)
    return raw


def run_schema(conn):
    print("Creating tables from database/schema.sql ...")
    conn.exec_driver_sql(SCHEMA_FILE.read_text(encoding="utf-8"))


def import_data(init=False, data_dir=DATA_DIR):
    print(f"Reading CSV files from {data_dir} ...")
    raw = read_csvs(data_dir)

    print("Cleaning data ...")
    clean, log = clean_all(raw)
    # Written before touching the database, so the log exists even if the load fails
    summary = write_logs(log, raw, clean, LOG_DIR, source=str(data_dir))
    print(summary)
    print(f"Rejected rows: {LOG_DIR / 'rejected_rows.csv'}")

    # One transaction: either everything loads or nothing does
    with engine.begin() as conn:
        if init:
            run_schema(conn)
        else:
            conn.execute(
                text(
                    "TRUNCATE order_items, orders, products, categories, customers "
                    "RESTART IDENTITY CASCADE"
                )
            )

        for name in LOAD_ORDER:
            clean[name].to_sql(
                name, conn, if_exists="append", index=False, method="multi", chunksize=1000
            )
            print(f"  loaded {len(clean[name])} row(s) into {name}")

        # Keep SERIAL counters ahead of the ids we inserted explicitly
        for name, id_col in ID_COLUMNS.items():
            conn.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{name}', '{id_col}'), "
                    f"COALESCE(MAX({id_col}), 1)) FROM {name}"
                )
            )

    print("Import complete.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import CSV data into PostgreSQL")
    parser.add_argument("--init", action="store_true", help="(re)create tables first")
    parser.add_argument("--sample", action="store_true", help="use data/sample/ (the original 40 orders)")
    parser.add_argument("--data-dir", help="folder that holds the five CSV files")
    args = parser.parse_args()

    if args.data_dir:
        folder = Path(args.data_dir)
    elif args.sample:
        folder = DATA_DIR / "sample"
    else:
        folder = DATA_DIR
    import_data(init=args.init, data_dir=folder)
