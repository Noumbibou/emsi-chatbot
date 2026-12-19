import tempfile
import unittest
from pathlib import Path

from telemetry import TelemetryStore, collect_token_usage, record_token_usage


class TelemetryStoreTests(unittest.TestCase):
    def test_summary_is_scoped_to_user_and_aggregates_usage(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = TelemetryStore(Path(temporary_directory) / "telemetry.sqlite3")
            store.record_request(
                "user-1",
                latency_ms=120,
                first_token_ms=40,
                input_tokens=100,
                output_tokens=25,
                succeeded=True,
            )
            store.record_request(
                "user-1",
                latency_ms=320,
                first_token_ms=80,
                input_tokens=200,
                output_tokens=50,
                succeeded=False,
            )
            store.record_request(
                "user-2",
                latency_ms=10,
                first_token_ms=None,
                input_tokens=900,
                output_tokens=800,
                succeeded=True,
            )

            summary = store.summary("user-1")

        self.assertEqual(summary["tokens"], {"input": 300, "output": 75, "total": 375})
        self.assertEqual(summary["requests"], 2)
        self.assertEqual(summary["failures"], 1)
        self.assertEqual(summary["error_rate"], 0.5)
        self.assertEqual(summary["latency_ms"]["p50"], 120)
        self.assertEqual(summary["latency_ms"]["p95"], 320)
        self.assertEqual(summary["latency_ms"]["first_token_average"], 60)

    def test_token_usage_is_collected_only_in_active_request_context(self):
        record_token_usage(10, 4)
        with collect_token_usage() as usage:
            record_token_usage(3, 2)

        self.assertEqual(usage.input_tokens, 3)
        self.assertEqual(usage.output_tokens, 2)
