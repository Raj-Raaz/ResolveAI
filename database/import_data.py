import csv
from pathlib import Path

from psycopg import sql

if __package__:
    from database.connection import get_connection
else:
    from connection import get_connection

# Dataset directory
DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"


# Import order and expected row counts
TABLES = {
    "customers": 10000,
    "products": 1000,
    "sellers": 200,
    "seller_products": 2912,
    "orders": 50000,
    "order_items": 100841,
    "payments": 52355,
    "shipments": 88555,
    "shipment_items": 89006,
    "support_tickets": 20000,
    "conversations": 83563,
    "escalations": 5927,
    "human_approvals": 4963,
    "refunds": 7044,
    "customer_feedback": 6760,
}


def import_data():

    total_records = 0

    with get_connection() as conn, conn.cursor() as cursor:
        for table, expected_rows in TABLES.items():
            file_path = DATA_DIR / f"{table}.csv"

            print(f"\nImporting {table}...")

            if not file_path.exists():
                raise FileNotFoundError(file_path)

            query_count = sql.SQL("SELECT COUNT(*) FROM resolveai.{}").format(sql.Identifier(table))

            cursor.execute(query_count)

            if cursor.fetchone()[0] != 0:
                raise ValueError(f"{table} is not empty")

            with file_path.open("r", encoding="utf-8-sig", newline="") as file:
                columns = next(csv.reader(file))

                query = sql.SQL(
                    """
                        COPY resolveai.{} ({})
                        FROM STDIN
                        WITH (FORMAT CSV)
                        """
                ).format(sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, columns)))

                with cursor.copy(query) as copy:
                    while chunk := file.read(1024 * 1024):
                        copy.write(chunk)

            # Validate imported records
            cursor.execute(query_count)

            actual_rows = cursor.fetchone()[0]

            if actual_rows != expected_rows:
                raise ValueError(f"{table}: Expected {expected_rows}, received {actual_rows}")

            total_records += actual_rows

            print(f"Validated: {actual_rows:,} records")

    print("\nAll datasets imported successfully!")
    print(f"Total records: {total_records:,}")


if __name__ == "__main__":
    import_data()
