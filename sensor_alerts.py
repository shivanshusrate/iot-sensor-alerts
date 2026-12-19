"""Replay sensor readings and emit changes in alert state."""

import argparse
import csv
import json
import math
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class Rule:
    limit: float
    breach_count: int
    recovery_count: int

    @classmethod
    def from_config(cls, sensor: str, value: object) -> "Rule":
        if not isinstance(value, dict) or set(value) != {
            "limit", "breach_count", "recovery_count"
        }:
            raise ValueError(f"{sensor}: expected limit, breach_count, recovery_count")
        limit = value["limit"]
        if type(limit) not in (int, float) or not math.isfinite(limit):
            raise ValueError(f"{sensor}: limit must be a finite number")
        counts = (value["breach_count"], value["recovery_count"])
        if any(type(count) is not int or count < 1 for count in counts):
            raise ValueError(f"{sensor}: counts must be positive integers")
        return cls(float(limit), *counts)


def load_rules(path: Path) -> dict[str, Rule]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not raw:
        raise ValueError("rules must be a non-empty object keyed by sensor ID")
    if any(not key or key != key.strip() for key in raw):
        raise ValueError("sensor IDs must be nonempty and have no surrounding whitespace")
    return {sensor: Rule.from_config(sensor, value) for sensor, value in raw.items()}


@dataclass
class SensorState:
    rule: Rule
    is_open: bool = False
    streak: int = 0
    last_timestamp: datetime | None = None

    def observe(self, timestamp: datetime, value: float) -> str | None:
        if self.last_timestamp is not None and timestamp <= self.last_timestamp:
            raise ValueError("timestamps must strictly increase for each sensor")
        self.last_timestamp = timestamp

        above_limit = value > self.rule.limit
        # Only count readings that would move the sensor out of its current state.
        if above_limit == self.is_open:
            self.streak = 0
            return None

        self.streak += 1
        required = self.rule.recovery_count if self.is_open else self.rule.breach_count
        if self.streak < required:
            return None

        self.is_open = not self.is_open
        self.streak = 0
        return "opened" if self.is_open else "resolved"


def replay(path: Path, rules: dict[str, Rule]) -> list[dict[str, object]]:
    states = {name: SensorState(rule) for name, rule in rules.items()}
    events: list[dict[str, object]] = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        expected = {"timestamp", "sensor_id", "value"}
        if rows.fieldnames is None or len(rows.fieldnames) != 3 or set(rows.fieldnames) != expected:
            raise ValueError("CSV header must contain timestamp, sensor_id, value")
        for row in rows:
            try:
                if None in row or any(cell is None or not cell.strip() for cell in row.values()):
                    raise ValueError("expected exactly three nonempty values")
                sensor_id = row["sensor_id"].strip()
                if sensor_id not in states:
                    raise ValueError(f"unknown sensor {sensor_id!r}")
                timestamp = datetime.fromisoformat(row["timestamp"].strip())
                if timestamp.tzinfo is None:
                    raise ValueError("timestamp must include a UTC offset")
                timestamp = timestamp.astimezone(timezone.utc)
                value = float(row["value"])
                if not math.isfinite(value):
                    raise ValueError("value must be finite")
                state = states[sensor_id]
                transition = state.observe(timestamp, value)
                if transition is not None:
                    events.append({
                        "timestamp": timestamp.isoformat().replace("+00:00", "Z"),
                        "sensor_id": sensor_id,
                        "event": transition,
                        "value": value,
                        "limit": state.rule.limit,
                    })
            except ValueError as exc:
                raise ValueError(f"CSV line {rows.line_num}: {exc}") from exc
    return events


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rules", required=True, type=Path, help="Sensor rules as JSON")
    parser.add_argument("--readings", required=True, type=Path, help="Sensor readings as CSV")
    args = parser.parse_args(argv)
    try:
        events = replay(args.readings, load_rules(args.rules))
    except (OSError, ValueError, OverflowError, csv.Error) as exc:
        print(f"sensor-alerts: {exc}", file=sys.stderr)
        return 2

    # Write only after replay succeeds so malformed input never emits a partial report.
    for event in events:
        print(json.dumps(event))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
