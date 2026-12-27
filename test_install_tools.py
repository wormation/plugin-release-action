import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import install_tools as tools


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.archive = self.root / "tools.tar.gz"
        self.contents = b"fixture"
        self.pin = {"files": {"verify": hashlib.sha256(self.contents).hexdigest()}}

    def bundle(self, entries):
        with tarfile.open(self.archive, "w:gz") as tar:
            for name, kind in entries:
                entry = tarfile.TarInfo(name)
                entry.type = kind
                entry.size = len(self.contents) if entry.isfile() else 0
                tar.addfile(entry, io.BytesIO(self.contents))
        self.pin.update(size=self.archive.stat().st_size,
                        sha256=hashlib.sha256(self.archive.read_bytes()).hexdigest())

    def test_hash_and_permissions(self):
        self.bundle([("verify", tarfile.REGTYPE)])
        tools.unpack(self.archive, self.root, self.pin)
        self.assertTrue(os.access(self.root / "verify", os.X_OK))
        self.assertEqual((self.root / "verify").read_bytes(), self.contents)

    def test_corruption_stops_install(self):
        self.bundle([("verify", tarfile.REGTYPE)])
        with self.assertRaisesRegex(ValueError, "archive"):
            tools.unpack(self.archive, self.root, {**self.pin, "sha256": "0"*64})
        self.assertFalse((self.root / "verify").exists())
        self.pin["files"]["verify"] = "0"*64
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            tools.unpack(self.archive, self.root, self.pin)
        self.assertFalse(os.access(self.root / "verify", os.X_OK))

    def test_only_exact_regular_files(self):
        valid = ("verify", tarfile.REGTYPE)
        for entries in [[], [("extra", tarfile.REGTYPE)], [("../verify", tarfile.REGTYPE)],
                        [("/verify", tarfile.REGTYPE)], [("verify", tarfile.SYMTYPE)],
                        [("verify", tarfile.LNKTYPE)], [valid, valid]]:
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                self.bundle(entries)
                tools.unpack(self.archive, self.root, self.pin)

    def test_independent_selection(self):
        for mode, guest, names in [
                ("verify", "", ["verify"]), ("build", "rust", ["host", "wasm-tools"]),
                ("build", "provider", ["host", "verify"]), ("build", "javascript", ["host"]),
                ("build", "python", ["host"])]:
            with self.subTest(guest=guest), patch.object(tools, "install", return_value=self.root) as get, \
                    patch.dict(os.environ, GITHUB_PATH=str(self.root / "path"), GITHUB_ENV=str(self.root / "env")):
                tools.main(mode, guest)
                self.assertEqual([call.args[0] for call in get.call_args_list], names)
                if mode == "verify":
                    self.assertFalse((self.root / "env").exists())
                else:
                    self.assertIn(f"HOST_WIT_V3={self.root}/node-v3.wit", (self.root / "env").read_text())

    def test_source_fetch_uses_reviewed_pin(self):
        git = self.root / "git"
        git.write_text('#!/bin/sh\nif [ "$1" = fetch ]; then echo "$4"; exit 42; fi\n')
        git.chmod(0o755)
        env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}", RUNNER_TEMP=str(self.root))
        pin = json.loads((tools.ROOT / "tools.json").read_text())
        for mode in ("build", "verify", "produce"):
            with self.subTest(mode=mode):
                result = subprocess.run(["bash", tools.ROOT / "source-host.sh", mode],
                                        env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 42, result.stderr)
                if mode == "produce":
                    self.assertRegex(result.stdout.strip(), r"^[0-9a-f]{40}$")
                else:
                    self.assertEqual(result.stdout.strip(), pin["host"])

    def test_recipe_matches_source(self):
        pin = json.loads((tools.ROOT / "tools.json").read_text())
        self.assertEqual(pin["verifier"], hashlib.sha256((tools.ROOT / "verify.rs").read_bytes()).hexdigest())
        self.assertEqual(set(pin["archives"]), {"host", "verify"})
