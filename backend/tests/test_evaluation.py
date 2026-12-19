import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from eval.run_eval import run_evaluation


class EmptyEmbedder:
    def encode(self, query, normalize_embeddings):
        return SimpleNamespace(tolist=lambda: [0.0, 0.0])


class EmptyQdrant:
    def query_points(self, collection_name, query, limit):
        return SimpleNamespace(points=[])


class EvaluationTests(unittest.TestCase):
    def test_run_evaluation_writes_a_report_with_summary_and_results(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            report_path = Path(temporary_directory) / "report.json"
            report = run_evaluation(
                EmptyEmbedder(),
                EmptyQdrant(),
                report_path=report_path,
            )

            self.assertTrue(report_path.exists())
            self.assertEqual(report["summary"]["questions"], 5)
            self.assertEqual(len(report["results"]), 5)
            self.assertIn("generated_at", report)
