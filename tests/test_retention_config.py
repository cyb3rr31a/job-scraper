"""The retention windows live in two files (config/retention.yml and dbt_project.yml). Check their order."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def test_windows_are_ordered_files_then_hidden_then_rows():
    retention = yaml.safe_load((ROOT / "config" / "retention.yml").read_text(encoding="utf-8"))
    dbt_vars = yaml.safe_load((ROOT / "dbt_project" / "dbt_project.yml").read_text(encoding="utf-8"))["vars"]

    files, hidden, rows = retention["raw_files_days"], dbt_vars["hide_closed_after_days"], retention["raw_rows_days"]

    # Files go first; closed jobs are hidden while their rows (and so their history) still exist.
    assert 0 < files <= hidden <= rows, f"need raw_files_days {files} <= hide_closed_after_days {hidden} <= raw_rows_days {rows}"
