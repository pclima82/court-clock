"""Tests for the command-line interface, run on the bundled sample calendars."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from court_clock import AuditLog
from court_clock.cli import main

ROOT = Path(__file__).resolve().parent.parent
US = str(ROOT / "calendars" / "us-federal.yaml")
BR = str(ROOT / "calendars" / "br-labor.yaml")


def log_args(tmp_path: Path) -> list[str]:
    return ["--log", str(tmp_path / "audit.jsonl")]


# --- deadline ---------------------------------------------------------------------------------


def test_deadline_prints_the_date_and_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["deadline", "--calendar", US, "--start", "2026-12-14", "--term", "10",
         *log_args(tmp_path)]
    )  # fmt: skip
    assert code == 0
    assert "2026-12-29" in capsys.readouterr().out


def test_deadline_differs_between_jurisdictions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--start", "2026-12-14", "--term", "10", *log_args(tmp_path)]
    assert main(["deadline", "--calendar", BR, *args]) == 0
    assert "2027-01-28" in capsys.readouterr().out


def test_deadline_in_calendar_days(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        ["deadline", "--calendar", US, "--start", "2026-03-02", "--term", "7",
         "--unit", "calendar", *log_args(tmp_path)]
    )  # fmt: skip
    assert code == 0
    assert "2026-03-09" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--start", "2026-02-30", "--term", "5"], "invalid date"),
        (["--start", "2026-03-02", "--term", "0"], "at least 1"),
        (["--start", "2030-03-02", "--term", "5"], "coverage"),
    ],
)
def test_deadline_errors_exit_one_with_a_clear_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str], message: str
) -> None:
    code = main(["deadline", "--calendar", US, *extra, *log_args(tmp_path)])
    captured = capsys.readouterr()
    assert code == 1
    assert message in captured.err
    assert captured.out == ""


def test_missing_calendar_file_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["deadline", "--calendar", str(tmp_path / "nope.yaml"), "--start", "2026-03-02",
         "--term", "5", *log_args(tmp_path)]
    )  # fmt: skip
    assert code == 1
    assert "nope.yaml" in capsys.readouterr().err


# --- simulate ---------------------------------------------------------------------------------


def test_simulate_healthy_run_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["simulate", "--cases", "25", "--seed", "42", *log_args(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0
    assert "stalled: no" in out


def test_simulate_with_a_broken_chamber_recovers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["simulate", "--cases", "20", "--seed", "1", "--broken", "chamber-b", *log_args(tmp_path)]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "stalled: yes" in out
    assert "recovery ok: yes" in out
    assert "pending after recovery: 0" in out


def test_simulate_is_deterministic(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["simulate", "--cases", "20", "--seed", "3", "--broken", "chamber-c"]
    main([*args, *log_args(tmp_path)])
    first = capsys.readouterr().out
    main([*args, *log_args(tmp_path)])
    assert capsys.readouterr().out == first


def test_simulate_all_chambers_broken_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["simulate", "--cases", "5", "--chambers", "2", "--broken", "chamber-a",
         "--broken", "chamber-b", *log_args(tmp_path)]
    )  # fmt: skip
    assert code == 1
    assert "every chamber is broken" in capsys.readouterr().err


def test_simulate_unknown_broken_chamber_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["simulate", "--cases", "5", "--broken", "chamber-z", *log_args(tmp_path)])
    assert code == 1
    assert "unknown" in capsys.readouterr().err


# --- audit ------------------------------------------------------------------------------------


def test_commands_append_to_the_audit_log(tmp_path: Path) -> None:
    main(
        ["deadline", "--calendar", US, "--start", "2026-03-02", "--term", "5", *log_args(tmp_path)]
    )
    main(["simulate", "--cases", "10", "--seed", "1", *log_args(tmp_path)])
    records = AuditLog(tmp_path / "audit.jsonl").read()
    assert [r.event for r in records] == ["deadline", "simulate"]
    assert records[0].data["deadline"] == "2026-03-09"


def test_failed_commands_are_not_logged(tmp_path: Path) -> None:
    main(
        ["deadline", "--calendar", US, "--start", "2026-03-02", "--term", "0", *log_args(tmp_path)]
    )
    assert not (tmp_path / "audit.jsonl").exists()


def test_audit_prints_a_summary_and_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["simulate", "--cases", "10", "--seed", "1", *log_args(tmp_path)])
    capsys.readouterr()
    code = main(["audit", *log_args(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0
    assert "1 record" in out
    assert "chain ok" in out


def test_audit_on_a_missing_log_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["audit", *log_args(tmp_path)]) == 0
    assert "0 records" in capsys.readouterr().out


def test_audit_detects_tampering_and_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["simulate", "--cases", "10", "--seed", "1", *log_args(tmp_path)])
    path = tmp_path / "audit.jsonl"
    path.write_text(path.read_text(encoding="utf-8").replace('"seed": 1', '"seed": 2'), "utf-8")
    capsys.readouterr()
    assert main(["audit", *log_args(tmp_path)]) == 1
    assert "record 1" in capsys.readouterr().err


# --- entry point ------------------------------------------------------------------------------


def test_python_dash_m_runs_the_cli(tmp_path: Path) -> None:
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "court_clock", "deadline", "--calendar", US,
         "--start", "2026-12-14", "--term", "10", *log_args(tmp_path)],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert result.returncode == 0
    assert "2026-12-29" in result.stdout
