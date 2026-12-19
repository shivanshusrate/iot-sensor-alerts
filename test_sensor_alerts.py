import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from sensor_alerts import Rule, replay


PROJECT = Path(__file__).resolve().parent


class SensorAlertsTest(unittest.TestCase):
    def replay_rows(self, *rows):
        with tempfile.TemporaryDirectory() as temp:
            readings = Path(temp) / "readings.csv"
            readings.write_text(
                "timestamp,sensor_id,value\n" + "\n".join(rows), encoding="utf-8"
            )
            return replay(readings, {"sensor": Rule(10, 2, 2), "other": Rule(10, 2, 2)})

    def test_spike_does_not_open_and_steady_breach_emits_once(self):
        events = self.replay_rows(
            "2026-01-01T00:00:00Z,sensor,11",
            "2026-01-01T00:01:00Z,sensor,10",
            "2026-01-01T00:02:00Z,sensor,11",
            "2026-01-01T00:03:00Z,sensor,12",
            "2026-01-01T00:04:00Z,sensor,13",
            "2026-01-01T00:05:00Z,sensor,10",
            "2026-01-01T00:06:00Z,sensor,11",
            "2026-01-01T00:07:00Z,sensor,9",
            "2026-01-01T00:08:00Z,sensor,10",
        )
        self.assertEqual(
            [(event["event"], event["value"]) for event in events],
            [("opened", 12.0), ("resolved", 10.0)],
        )

    def test_interleaved_sensors_have_independent_state(self):
        events = self.replay_rows(
            "2026-01-01T00:01:00Z,sensor,11",
            "2026-01-01T00:00:00Z,other,11",
            "2026-01-01T00:02:00Z,sensor,12",
        )
        self.assertEqual([event["sensor_id"] for event in events], ["sensor"])

    def test_out_of_order_reading_is_rejected_after_utc_normalization(self):
        with self.assertRaisesRegex(ValueError, "line 3: timestamps"):
            self.replay_rows(
                "2026-01-01T10:00:00+05:30,sensor,11",
                "2026-01-01T04:30:00Z,sensor,12",
            )

    def test_invalid_config_count(self):
        with self.assertRaisesRegex(ValueError, "positive integers"):
            Rule.from_config("sensor", {"limit": 10, "breach_count": True, "recovery_count": 2})

    def test_malformed_tail_emits_no_partial_output(self):
        with tempfile.TemporaryDirectory() as temp:
            readings = Path(temp) / "invalid.csv"
            sample = (PROJECT / "readings.csv").read_text(encoding="utf-8")
            readings.write_text(sample + "2026-01-15T10:06:00Z,cold-room-01,NaN\n", encoding="utf-8")
            result = self.run_cli(readings)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("value must be finite", result.stderr)

    def test_cli_sample(self):
        result = self.run_cli(PROJECT / "readings.csv")
        self.assertEqual(result.returncode, 0, result.stderr)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([event["event"] for event in events], ["opened", "resolved"])
        self.assertEqual({event["sensor_id"] for event in events}, {"cold-room-01"})

    @staticmethod
    def run_cli(path):
        return subprocess.run(
            [sys.executable, str(PROJECT / "sensor_alerts.py"),
             "--rules", str(PROJECT / "rules.json"), "--readings", str(path)],
            capture_output=True, text=True, check=False,
        )


if __name__ == "__main__":
    unittest.main()
