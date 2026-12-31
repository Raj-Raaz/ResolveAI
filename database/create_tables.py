from pathlib import Path

if __package__:
    from database.connection import get_connection
else:
    from connection import get_connection

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def create_tables():
    schema = SCHEMA_PATH.read_text(encoding="utf-8-sig")

    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute(schema)
        cursor.execute(SCHEMA_PATH.with_name("knowledge.sql").read_text(encoding="utf-8"))

        cursor.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'resolveai'
                ORDER BY table_name;
            """)

        tables = cursor.fetchall()

        for table in tables:
            print(table[0])

        print(f"\nTotal tables: {len(tables)}")

    print("Schema created successfully!")


if __name__ == "__main__":
    create_tables()
