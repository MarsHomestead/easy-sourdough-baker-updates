#!/usr/bin/env python3
"""The hive client must keep its notebook out of the baker's private memory file."""
import importlib.util
import os
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HIVE_PATH = REPO / "client" / "hive"

_PRELOAD_DB = tempfile.NamedTemporaryFile(prefix="hive-defaultdb-preload-", suffix=".db", delete=False)
os.environ["HIVE_DB"] = _PRELOAD_DB.name
os.environ["HIVE_URL"] = "http://127.0.0.1:9/intake"
os.environ["HIVE_UPDATE"] = "/tmp/hive-defaultdb-no-feed"
os.environ.pop("PMEM_DB", None)

_loader = SourceFileLoader("hive_default_db", str(HIVE_PATH))
_spec = importlib.util.spec_from_loader("hive_default_db", _loader)
hive = importlib.util.module_from_spec(_spec)
_loader.exec_module(hive)


class DefaultDbTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.home = self.td.name
        self.brain = os.path.join(self.home, "memory", "sourdough-brain.db")
        os.makedirs(os.path.dirname(self.brain), exist_ok=True)
        Path(self.brain).write_bytes(b"")
        self._env = {k: os.environ.get(k) for k in ("HOME", "HIVE_DB", "PMEM_DB")}
        os.environ["HOME"] = self.home
        os.environ.pop("HIVE_DB", None)
        os.environ.pop("PMEM_DB", None)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.td.cleanup()

    def test_default_db_does_not_use_brain_file(self):
        path = hive.default_db()
        self.assertEqual(path, os.path.join(self.home, "hive-mind", "sourdough-hive.db"))
        self.assertNotEqual(os.path.realpath(path), os.path.realpath(self.brain))
        self.assertTrue(
            os.path.isdir(os.path.dirname(path)),
            "the hive-mind folder should be created when it is missing",
        )

    def test_pmem_db_is_not_used_as_a_fallback(self):
        os.environ["PMEM_DB"] = self.brain
        path = hive.default_db()
        self.assertEqual(path, os.path.join(self.home, "hive-mind", "sourdough-hive.db"))

    def test_hive_db_override_is_respected(self):
        chosen = os.path.join(self.home, "custom", "my-hive.db")
        os.environ["HIVE_DB"] = chosen
        self.assertEqual(hive.default_db(), chosen)


if __name__ == "__main__":
    unittest.main()
