"""Database connection and schema setup."""
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def connect() -> psycopg.Connection:
    """Open a connection using the POSTGRES_* variables from .env."""
    return psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )


def ensure_tables(conn: psycopg.Connection) -> None:
    """Create the raw tables if they don't exist yet. Does not commit."""
    conn.execute((SQL_DIR / "001_raw_fetches.sql").read_text(encoding="utf-8"))
