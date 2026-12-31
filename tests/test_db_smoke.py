"""Smoke test: can we connect to Postgres, and do the three ELT schemas exist?"""
import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

EXPECTED_SCHEMAS = {"raw", "staging", "marts"}


def connect():
    return psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )


def test_connects_and_has_schemas():
    with connect() as conn:
        rows = conn.execute("SELECT schema_name FROM information_schema.schemata").fetchall()
    found = {r[0] for r in rows}
    assert EXPECTED_SCHEMAS <= found, f"missing schemas: {EXPECTED_SCHEMAS - found}"
