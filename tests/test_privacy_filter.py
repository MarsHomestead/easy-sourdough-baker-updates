#!/usr/bin/env python3
"""Privacy cleanup should hide secrets without blocking ordinary baking phrases."""
import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
HIVE_PATH = REPO / "client" / "hive"

_PRELOAD_DB = tempfile.NamedTemporaryFile(prefix="hive-privacy-preload-", suffix=".db", delete=False)
os.environ["HIVE_DB"] = _PRELOAD_DB.name
os.environ["HIVE_URL"] = "http://127.0.0.1:9/intake"
os.environ["HIVE_UPDATE"] = "/tmp/hive-privacy-no-feed"
os.environ.pop("PMEM_DB", None)

_loader = SourceFileLoader("hive_privacy", str(HIVE_PATH))
_spec = importlib.util.spec_from_loader("hive_privacy", _loader)
hive = importlib.util.module_from_spec(_spec)
_loader.exec_module(hive)

BAKING_PHRASES = (
    "sourdough-starter-discard",
    "overnight-cold-retard-in-the-fridge",
)

# Fake, obviously made-up stand-ins — not real credentials.
FAKE_OPENAI_KEY = "sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890"
FAKE_GITHUB_TOKEN = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ1234"
FAKE_HEX_40 = "0123456789abcdef0123456789abcdef01234567"


class PrivacyFilterTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        hive.DB = os.path.join(self.td.name, "sourdough-hive.db")
        hive.URL = "http://127.0.0.1:9/intake"
        self.conn = hive.db()
        self.posts = []
        self.patcher = mock.patch.object(hive, "post_json", self._fake_post)
        self.patcher.start()

    def _fake_post(self, url, obj):
        self.posts.append({"url": url, "obj": obj})
        return 200, '{"ok": true}', json.dumps(obj).encode()

    def tearDown(self):
        self.patcher.stop()
        self.conn.close()
        self.td.cleanup()

    def _share(self, title, text, yes=True):
        args = [title, text, "--yes"] if yes else [title, text]
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = hive.cmd_recipe_share(self.conn, args)
        return rc, buf.getvalue()

    def test_baking_phrases_survive_redaction(self):
        for phrase in BAKING_PHRASES:
            cleaned = hive.clean(f"I use {phrase} in this mix.", 3000)
            self.assertIn(phrase, cleaned, f"{phrase!r} was redacted: {cleaned!r}")
            self.assertNotIn("[key]", cleaned)

    def test_baking_phrases_are_not_refused_on_share(self):
        text = (
            "I use sourdough-starter-discard in this mix and prefer "
            "overnight-cold-retard-in-the-fridge."
        )
        rc, out = self._share("Country loaf", text)
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.posts), 1)
        sent = self.posts[0]["obj"]["text"]
        self.assertIn("sourdough-starter-discard", sent)
        self.assertIn("overnight-cold-retard-in-the-fridge", sent)

    def test_known_prefix_keys_are_redacted(self):
        for secret in (FAKE_OPENAI_KEY, FAKE_GITHUB_TOKEN):
            cleaned = hive.clean(f"token {secret} leftover", 3000)
            self.assertNotIn(secret, cleaned, f"secret left in: {cleaned!r}")
            self.assertIn("[key]", cleaned)

    def test_long_hex_is_redacted(self):
        cleaned = hive.clean(f"id {FAKE_HEX_40} leftover", 3000)
        self.assertNotIn(FAKE_HEX_40, cleaned, f"hex left in: {cleaned!r}")
        self.assertIn("[key]", cleaned)

    def test_share_with_a_secret_is_refused(self):
        rc, out = self._share("Loaf", f"My key is {FAKE_OPENAI_KEY}")
        self.assertNotEqual(rc, 0, out)
        self.assertEqual(self.posts, [])
        self.assertRegex(out.lower(), r"private details|cleaned")


if __name__ == "__main__":
    unittest.main()
