import unittest
from scripts.repository_hygiene import MAX_BLOB, violations

class RepositoryHygieneTest(unittest.TestCase):
    def test_local_artifacts_blocked(self):
        for path in (".venv-pilot/bin/python", "sub/.venv/lib/a", "x/site-packages/a", "x.sqlite3", "weights.onnx", ".env.prod", "qualification/report.json", "private.pem"):
            with self.subTest(path=path):
                self.assertTrue(violations(path, 1))

    def test_normative_sources_allowed(self):
        for path in ("tests/fixtures/sample.json", "docs/contracts/schema.json", "backend/studio/model_manager.py", ".env.example"):
            with self.subTest(path=path):
                self.assertEqual(violations(path, 100), [])

    def test_size_and_symlink(self):
        self.assertTrue(violations("large.bin", MAX_BLOB + 1))
        self.assertTrue(violations("link", 12, "120000"))
        self.assertEqual(violations("fixture.png", MAX_BLOB), [])
