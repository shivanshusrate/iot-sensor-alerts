# IoT Sensor Alerts

Offline alert replay for temperature sensors in a cold room and server rack. A short spike should not wake an operator; a sustained breach should produce one alert, followed by one recovery event when readings settle.

## Run the demo

Python 3.10+, standard library only. The example thresholds and readings are synthetic, not operational recommendations.

```sh
python sensor_alerts.py --rules rules.json --readings readings.csv
python -m unittest -v
```

Expected output:

```json
{"timestamp": "2026-01-15T10:02:00Z", "sensor_id": "cold-room-01", "event": "opened", "value": 8.5, "limit": 8.0}
{"timestamp": "2026-01-15T10:05:00Z", "sensor_id": "cold-room-01", "event": "resolved", "value": 7.8, "limit": 8.0}
```

## How the alert rules work

- The JSON config maps a sensor ID to its upper `limit`, `breach_count`, and `recovery_count`. The two counts are positive integers.
- The CSV needs `timestamp`, `sensor_id`, and `value`. Times include an offset and must increase within each sensor's stream. Multiple sensors can be interleaved.
- A value strictly above the limit counts toward opening. A value at or below counts toward recovery. A reading in the opposite direction resets the current streak.
- Output is JSON Lines on stdout, with timestamps normalized to UTC. Invalid input produces a diagnostic on stderr and exits with status 2 without printing partial events.

`Rule` captures config and `SensorState` tracks one sensor. The CLI separates file replay from printing, so parsing and alert behavior are easy to test.

## Scope

This is a batch demo, not a live monitoring service. It starts fresh on every run, holds emitted events until input validation succeeds, and sends no notifications. Possible production extensions include checkpointed sensor state, durable event delivery, and a separate check for stale or absent readings.
