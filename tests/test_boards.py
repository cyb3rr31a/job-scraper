"""Company boards: the shared CSV, one source per board, and running a platform's boards."""
from pathlib import Path

import pytest
import responses

from extract.base import ExtractionError, Extractor, RateLimitedError, SourceDisabledError
from extract.boards import board_source_name, load_boards, run_boards
from extract.config import load_sources

SOURCES_YML = """
sources:
  remotive: {enabled: true, url: "https://remotive.test", ext: json, min_interval_seconds: 0}
board_platforms:
  greenhouse:
    enabled: true
    url: https://boards.test/v1/boards/{slug}/jobs
    ext: json
    min_interval_seconds: 86400
    params: {content: "true"}
    options: {board_delay_seconds: 2}
"""


def write(tmp_path: Path, boards_csv: str, sources_yml: str = SOURCES_YML):
    (tmp_path / "boards.csv").write_text(boards_csv, encoding="utf-8")
    (tmp_path / "sources.yml").write_text(sources_yml, encoding="utf-8")
    return tmp_path / "sources.yml", tmp_path / "boards.csv"


def test_source_names_are_safe_folder_names():
    assert board_source_name("greenhouse", "andela") == "greenhouse_andela"
    assert board_source_name("ashby", "My Company.io") == "ashby_my-company-io"


def test_each_board_becomes_its_own_source_with_the_slug_in_the_url(tmp_path):
    sources_yml, boards_csv = write(tmp_path, "platform,slug,company,enabled,note\n"
                                              "greenhouse,canonical,Canonical,true,\n"
                                              "greenhouse,old co,Old Co,false,no data roles\n")

    sources = load_sources(sources_yml, boards_csv)

    board = sources["greenhouse_canonical"]
    assert board.url == "https://boards.test/v1/boards/canonical/jobs"
    assert board.params == {"content": "true"}
    assert board.enabled is True
    assert board.options == {"board_delay_seconds": 2, "platform": "greenhouse", "company": "Canonical"}
    assert sources["greenhouse_old-co"].url == "https://boards.test/v1/boards/old%20co/jobs"  # slug is URL-quoted
    assert sources["greenhouse_old-co"].enabled is False
    assert "remotive" in sources


def test_disabling_a_platform_disables_all_its_boards(tmp_path):
    sources_yml, boards_csv = write(tmp_path, "platform,slug,company,enabled\ngreenhouse,canonical,Canonical,true\n",
                                    SOURCES_YML.replace("    enabled: true\n    url: https://boards", "    enabled: false\n    url: https://boards"))

    assert load_sources(sources_yml, boards_csv)["greenhouse_canonical"].enabled is False


@pytest.mark.parametrize("csv_text", [
    "platform,slug,company,enabled\ngreenhouse,a,A,true\ngreenhouse,A,A again,true\n",  # same source name
    "platform,slug,company,enabled\ngreenhouse,,A,true\n",                              # no slug
    "platform,slug,company,enabled\ngreenhouse,a,A,yes\n",                              # enabled not true/false
])
def test_bad_rows_are_rejected(tmp_path, csv_text):
    (tmp_path / "boards.csv").write_text(csv_text, encoding="utf-8")
    with pytest.raises(ValueError):
        load_boards(tmp_path / "boards.csv")


def test_unknown_platform_is_rejected(tmp_path):
    sources_yml, boards_csv = write(tmp_path, "platform,slug,company,enabled\nworkday,acme,Acme,true\n")
    with pytest.raises(ValueError):
        load_sources(sources_yml, boards_csv)


@responses.activate
def test_a_failing_board_does_not_stop_the_others(tmp_path):
    sources_yml, boards_csv = write(tmp_path, "platform,slug,company,enabled\n"
                                              "greenhouse,good,Good,true\n"
                                              "greenhouse,gone,Gone,true\n"
                                              "greenhouse,off,Off,false\n"
                                              "greenhouse,also-good,Also Good,true\n")
    for slug, status in [("good", 200), ("gone", 404), ("also-good", 200)]:
        responses.add(responses.GET, f"https://boards.test/v1/boards/{slug}/jobs", json={"jobs": []}, status=status)
    configs = [c for c in load_sources(sources_yml, boards_csv).values() if c.options.get("platform") == "greenhouse"]
    sleeps = []

    outcomes = run_boards(
        configs, lambda c: Extractor(c, raw_dir=tmp_path / "raw"), sleeps.append, 2,
        (SourceDisabledError, RateLimitedError, ExtractionError),
    )

    result = dict(outcomes)
    assert result["greenhouse_good"].complete is True
    assert isinstance(result["greenhouse_gone"], ExtractionError)
    assert isinstance(result["greenhouse_off"], SourceDisabledError)
    assert result["greenhouse_also-good"].complete is True   # still ran after the failure
    assert sleeps == [2, 2, 2]                                 # a pause between boards, none before the first


def test_real_company_list_loads():
    sources = load_sources()
    boards = [c for c in sources.values() if "platform" in c.options]
    assert boards, "company_boards.csv has no boards"
    assert all(c.options["platform"] in ("greenhouse", "lever", "ashby") for c in boards)
