"""Tests for the append-only, hash-chained audit log."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from court_clock import AuditError, AuditLog


def fixed_clock() -> datetime:
    return datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def make_log(tmp_path: Path) -> AuditLog:
    return AuditLog(tmp_path / "audit.jsonl", clock=fixed_clock)


def test_missing_file_reads_as_empty_and_verifies(tmp_path: Path) -> None:
    log = make_log(tmp_path)
    assert log.read() == []
    assert log.verify() == 0


def test_append_creates_numbered_records(tmp_path: Path) -> None:
    log = make_log(tmp_path)
    first = log.append("deadline", {"term": 5})
    second = log.append("simulate", {"cases": 3})
    assert (first.seq, second.seq) == (1, 2)
    assert second.prev == first.hash
    assert first.time == "2026-01-02T03:04:05+00:00"
    assert [r.event for r in log.read()] == ["deadline", "simulate"]
    assert log.verify() == 2


def test_log_is_only_appended_never_rewritten(tmp_path: Path) -> None:
    log = make_log(tmp_path)
    log.append("deadline", {"term": 5})
    before = log.path.read_bytes()
    log.append("deadline", {"term": 6})
    after = log.path.read_bytes()
    assert after.startswith(before)
    assert len(after) > len(before)


def test_new_instance_continues_the_chain(tmp_path: Path) -> None:
    make_log(tmp_path).append("a", {})
    record = make_log(tmp_path).append("b", {})
    assert record.seq == 2
    assert make_log(tmp_path).verify() == 2


def test_editing_an_old_record_is_detected(tmp_path: Path) -> None:
    log = make_log(tmp_path)
    log.append("deadline", {"term": 5})
    log.append("deadline", {"term": 6})
    lines = log.path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[0])
    tampered["data"]["term"] = 99
    lines[0] = json.dumps(tampered)
    log.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(AuditError, match="record 1"):
        log.verify()


def test_deleting_a_record_is_detected(tmp_path: Path) -> None:
    log = make_log(tmp_path)
    for i in range(3):
        log.append("e", {"i": i})
    lines = log.path.read_text(encoding="utf-8").splitlines()
    log.path.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
    with pytest.raises(AuditError, match="record 2"):
        log.verify()


def test_garbage_line_is_a_clear_error(tmp_path: Path) -> None:
    log = make_log(tmp_path)
    log.path.write_text("not json\n", encoding="utf-8")
    with pytest.raises(AuditError, match="line 1"):
        log.verify()
    with pytest.raises(AuditError, match="line 1"):
        log.append("e", {})


def test_blank_event_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(AuditError, match="event"):
        make_log(tmp_path).append("  ", {})


def test_data_must_be_json_serializable(tmp_path: Path) -> None:
    with pytest.raises(AuditError, match="JSON"):
        make_log(tmp_path).append("e", {"bad": object()})
