"""P2-08: `main()` dispatch for the import/export/migrate commands (output and exit codes).

The async command functions are replaced by stubs, so no database or file is touched. These tests
pin the behaviour of the branches whose local variables were renamed to satisfy mypy.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.cli import main as cli
from app.domain.carousel_csv import CsvCarousel, CsvParseResult
from app.domain.php_connections import PhpParseResult
from app.services.central_migration import MigrationReport
from app.services.config_import import ImportReport


def _stub(result: Any) -> Any:
    async def run(*args: Any, **kwargs: Any) -> Any:
        return result

    return run


def _plant_args(tmp_path: Path, *extra: str) -> list[str]:
    return ["import-plant-connections", "--php", str(tmp_path / "Database.php"), *extra]


def test_migrate_central_data_prints_the_report_and_exits_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    report = MigrationReport(dry_run=True, warnings=["w1"])
    report.table("plants").inserted = 2
    monkeypatch.setattr(cli, "migrate_central_data", _stub(report))
    assert cli.main(["migrate-central-data"]) == 0
    out = capsys.readouterr().out
    assert "migrate-central-data: DRY RUN (nothing written)" in out
    assert "plants" in out and "inserted=2" in out and "warning: w1" in out


def test_import_plant_connections_output_and_exit_code(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    report = ImportReport(dry_run=False, inserted=["kochi"], unmatched=["ghost"])
    parsed = PhpParseResult(skipped_groups=["default", "tests"], problems=["bad group"])
    monkeypatch.setattr(cli, "import_plant_connections", _stub((report, parsed)))
    assert cli.main(_plant_args(tmp_path, "--confirm")) == 0  # problems do not fail this command
    out = capsys.readouterr().out
    assert "import-plant-connections: APPLIED" in out
    assert "inserted=1" in out and "unmatched=1" in out and "inserted: kochi" in out
    assert "skipped non-plant groups: default, tests" in out and "problem: bad group" in out


def test_import_plant_connections_without_skipped_groups_shows_a_dash(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(
        cli, "import_plant_connections", _stub((ImportReport(dry_run=True), PhpParseResult()))
    )
    assert cli.main(_plant_args(tmp_path)) == 0
    assert "skipped non-plant groups: -" in capsys.readouterr().out


@pytest.mark.parametrize(("problems", "exit_code"), [([], 0), (["row 3 skipped"], 1)])
def test_import_carousel_config_exit_code_follows_skipped_rows(
    problems: list[str],
    exit_code: int,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    report = ImportReport(dry_run=True, updated=["kochi"])
    parsed = CsvParseResult(problems=problems, warnings=["kept row note"])
    monkeypatch.setattr(cli, "import_carousel_config", _stub((report, parsed)))
    assert cli.main(["import-carousel-config", "--csv", str(tmp_path / "c.csv")]) == exit_code
    out = capsys.readouterr().out
    assert "import-carousel-config: DRY RUN (nothing written)" in out and "note: kept row note" in out
    assert all(f"skipped row: {p}" in out for p in problems)


@pytest.mark.parametrize(("confirm", "mode"), [(False, "DRY RUN (file not written)"), (True, "WRITTEN to")])
def test_export_static_config_output_and_exit_code(
    confirm: bool,
    mode: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    carousels = [CsvCarousel.__new__(CsvCarousel) for _ in range(3)]  # only len() is used
    parsed = CsvParseResult(carousels=carousels, problems=["row 9 skipped"])
    monkeypatch.setattr(
        cli, "export_static_config", _stub(("yaml", parsed, ["sap-1"], ["plant-without-config"]))
    )
    args = ["export-static-config", "--csv", str(tmp_path / "c.csv"), "--output", str(tmp_path / "o.yaml")]
    assert cli.main([*args, *(["--confirm"] if confirm else [])]) == 1  # a skipped row fails the command
    out = capsys.readouterr().out
    assert f"export-static-config: {mode}" in out
    assert "carousels exported: 2 rows matched" in out  # 3 parsed - 1 unmatched
    assert "unmatched sap_id: sap-1" in out and "plants without carousel config: plant-without-config" in out
    assert "skipped row: row 9 skipped" in out


def test_export_static_config_success_exits_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(cli, "export_static_config", _stub(("yaml", CsvParseResult(), [], [])))
    assert cli.main(["export-static-config", "--csv", str(tmp_path / "c.csv")]) == 0
    out = capsys.readouterr().out
    assert "carousels exported: 0 rows matched" in out and "unmatched" not in out
