import json
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "app" / "data" / "snapshot.json"


class ApplicationDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build_app_data.py")],
            cwd=ROOT,
            check=True,
        )
        cls.data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))

    def test_operational_model_is_the_published_model(self):
        model = self.data["models"]["operational"]
        self.assertEqual("published", model["status"])
        self.assertEqual("random_forest", model["algorithm"])
        self.assertAlmostEqual(0.515, model["amber"]["threshold"])
        self.assertAlmostEqual(0.3738, model["amber"]["auc_pr"])

    def test_candidate_is_not_reported_as_deployed(self):
        self.assertEqual(
            "experimental_not_deployed",
            self.data["models"]["candidate"]["status"],
        )

    def test_snapshot_contains_reproducible_evidence(self):
        self.assertEqual(18, len(self.data["monthly_monitoring"]))
        self.assertGreater(len(self.data["model_metrics"]), 40)
        self.assertEqual(8, len(self.data["risk_findings"]))


if __name__ == "__main__":
    unittest.main()
