"""Append-only audit log with a hash chain.

Every computation is written as one JSON line. Each record stores the SHA-256 hash of the
previous record, so editing, deleting or reordering an old line breaks the chain and
``AuditLog.verify`` reports exactly which record is wrong. The log is only ever opened in
append mode: existing bytes are never rewritten.

Not designed for concurrent writers: run one command at a time per log file.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GENESIS = "0" * 64


class AuditError(ValueError):
    """The audit log is corrupt or the record to append is invalid."""


@dataclass(frozen=True)
class AuditRecord:
    """One log line: what happened, when, and the hash chain links."""

    seq: int
    time: str
    event: str
    data: dict[str, Any]
    prev: str
    hash: str


def _digest(seq: int, time: str, event: str, data: dict[str, Any], prev: str) -> str:
    body = json.dumps(
        {"seq": seq, "time": time, "event": event, "data": data, "prev": prev},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AuditLog:
    """A JSON-lines audit log at ``path``. The file is created on the first append."""

    def __init__(self, path: str | Path, clock: Callable[[], datetime] = _utc_now) -> None:
        self.path = Path(path)
        self._clock = clock

    def read(self) -> list[AuditRecord]:
        """Parse every record. Raises ``AuditError`` on a malformed line."""
        if not self.path.exists():
            return []
        records: list[AuditRecord] = []
        text = self.path.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), start=1):
            try:
                raw = json.loads(line)
                records.append(
                    AuditRecord(
                        seq=int(raw["seq"]),
                        time=str(raw["time"]),
                        event=str(raw["event"]),
                        data=dict(raw["data"]),
                        prev=str(raw["prev"]),
                        hash=str(raw["hash"]),
                    )
                )
            except (ValueError, KeyError, TypeError) as exc:
                raise AuditError(f"{self.path}: line {number} is not a valid record") from exc
        return records

    def verify(self) -> int:
        """Check the whole chain and return the number of records.

        Raises ``AuditError`` naming the first record whose number, link or hash is wrong.
        """
        prev = GENESIS
        records = self.read()
        for expected_seq, record in enumerate(records, start=1):
            ok = (
                record.seq == expected_seq
                and record.prev == prev
                and record.hash
                == _digest(record.seq, record.time, record.event, record.data, record.prev)
            )
            if not ok:
                raise AuditError(f"{self.path}: record {expected_seq} was altered or is missing")
            prev = record.hash
        return len(records)

    def append(self, event: str, data: dict[str, Any]) -> AuditRecord:
        """Add one record at the end of the log and return it."""
        if not event.strip():
            raise AuditError("the audit event name must not be blank")
        try:
            json.dumps(data)
        except (TypeError, ValueError) as exc:
            raise AuditError(f"audit data must be JSON serializable: {exc}") from exc

        records = self.read()
        prev = records[-1].hash if records else GENESIS
        seq = len(records) + 1
        time = self._clock().isoformat()
        record = AuditRecord(seq, time, event, data, prev, _digest(seq, time, event, data, prev))
        line = json.dumps(
            {
                "seq": record.seq,
                "time": record.time,
                "event": record.event,
                "data": record.data,
                "prev": record.prev,
                "hash": record.hash,
            }
        )
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")
        return record
