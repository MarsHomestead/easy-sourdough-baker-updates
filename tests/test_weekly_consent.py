#!/usr/bin/env python3
"""Consent tests for the hive client: nothing is sent without --yes.

Uses a temporary database and a fake send function. Does not touch the
network or any real baker database.
"""
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
HIVE_PATH = REPO / "client" / "hive"

# Bind env before the client module is loaded so it never opens a default DB.
_PRELOAD_DB = tempfile.NamedTemporaryFile(prefix="hive-consent-preload-", suffix=".db", delete=False)
os.environ["HIVE_DB"] = _PRELOAD_DB.name
os.environ["HIVE_URL"] = "http://127.0.0.1:9/intake"
os.environ["HIVE_UPDATE"] = "/tmp/hive-consent-no-feed"
os.environ.pop("PMEM_DB", None)

_loader = SourceFileLoader("hive_consent", str(HIVE_PATH))
_spec = importlib.util.spec_from_loader("hive_consent", _loader)
hive = importlib.util.module_from_spec(_spec)
_loader.exec_module(hive)


# Commands that must never send, even when sharing is on.
# Includes the old "auto" command so this test fails on a copy that still sends
# without --yes, and still passes after that command is removed (unknown
# commands should print usage and send nothing).
NO_YES_COMMANDS = [
    ["auto"],
    ["weekly"],
    ["preview"],
    ["status"],
    ["shared"],
    ["update"],
    ["news"],
    ["on"],
    ["off"],
    ["feedback", "send", "request", "please add a steam tip"],
    ["recipe", "share", "Simple loaf", "Mix 500 g flour with 350 g water and starter."],
]


class WeeklyConsentTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.td.name, "sourdough-hive.db")
        hive.DB = self.db
        hive.URL = "http://127.0.0.1:9/intake"
        hive.UPDATE_BASE = os.path.join(self.td.name, "no-feed")
        self.posts = []
        self.conn = hive.db()
        hive.meta(self.conn, "sharing", "on")
        self.conn.execute(
            "INSERT INTO hive_items(kind,topic,wrong,right,created,status) VALUES(?,?,?,?,?,?)",
            ("lesson", "mixing dough", "add salt first", "wait until after autolyse", hive.now_iso(), "new"),
        )
        self.conn.commit()
        self.patcher = mock.patch.object(hive, "post_json", self._fake_post)
        self.patcher.start()

    def _fake_post(self, url, obj):
        self.posts.append({"url": url, "obj": obj})
        return 200, '{"ok": true}', json.dumps(obj).encode()

    def tearDown(self):
        self.patcher.stop()
        self.conn.close()
        self.td.cleanup()

    def _run(self, args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = hive.main(args)
        return rc, buf.getvalue()

    def test_no_command_sends_without_yes(self):
        sent_by = []
        for args in NO_YES_COMMANDS:
            self.posts.clear()
            self._run(args)
            if self.posts:
                sent_by.append((" ".join(args), self.posts[:]))
        self.assertEqual(
            sent_by,
            [],
            "these commands sent a share without --yes: " + ", ".join(name for name, _ in sent_by),
        )

    def test_weekly_without_yes_does_not_send(self):
        rc, out = self._run(["weekly"])
        self.assertEqual(self.posts, [])
        self.assertEqual(rc, 0)
        self.assertIn("would_send", out)
        self.assertIn("mixing dough", out)

    def test_weekly_yes_sends(self):
        rc, _out = self._run(["weekly", "--yes"])
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.posts), 1)
        batch = self.posts[0]["obj"]["batch"]
        self.assertEqual(len(batch), 1)
        self.assertEqual(batch[0]["t"], "mixing dough")


if __name__ == "__main__":
    unittest.main()
