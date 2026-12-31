import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")


def get_connection():
    if not DATABASE_URL:
        raise ValueError("DATABASE_URL is missing")

    return psycopg.connect(DATABASE_URL)


if __name__ == "__main__":
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT current_database();")
        print("Database:", cursor.fetchone()[0])

        cursor.execute("SELECT version();")
        print("Version:", cursor.fetchone()[0])

        print("Database connected successfully!")
