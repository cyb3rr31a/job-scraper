"""Run dbt with the settings from .env.   Example:  python run_dbt.py build

dbt does not read .env on its own, so this wrapper loads it first and points dbt at dbt_project/.
"""
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
PROJECT_DIR = ROOT / "dbt_project"


def main(args: list[str]) -> int:
    load_dotenv(ROOT / ".env")
    from dbt.cli.main import dbtRunner  # imported after load_dotenv so env vars are set

    result = dbtRunner().invoke([*args, "--project-dir", str(PROJECT_DIR), "--profiles-dir", str(PROJECT_DIR)])
    return 0 if result.success else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
