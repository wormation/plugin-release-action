import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

import package
from publish import publish as publisher


class ProjectTests(unittest.TestCase):
    def test_extended_guest_requires_matching_world_before_build(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), patch.dict(
                os.environ, GITHUB_WORKSPACE=tmp, LANGUAGE="auto", PROJECT=".",
                GITHUB_REF_TYPE="branch", HOST_WIT="legacy.wit"):
            os.environ.pop("HOST_WIT_V3", None)
            Path("manifest.toml").write_text('id="demo"\nversion="1.0.0"\nprotocol="0.3.0"')
            Path("guest.js").touch()
            Path("build.sh").write_text("exit 42")
            Path("legacy.wit").write_text("package wormation:node@0.2.0;")
            Path("extended.wit").write_text("package wormation:node@0.3.0;")
            pin = Path("sdk-wit.sha256")
            pin.write_text(hashlib.sha256(Path("legacy.wit").read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError, "Upgrade the release host"):
                package.main("build")
            os.environ["HOST_WIT_V3"] = "extended.wit"
            with self.assertRaisesRegex(ValueError, "sdk-wit.sha256"):
                package.main("build")
            pin.write_text(hashlib.sha256(Path("extended.wit").read_bytes()).hexdigest())
            with self.assertRaises(subprocess.CalledProcessError) as error:
                package.main("build")
            self.assertEqual(error.exception.returncode, 42)

    def test_verifier_must_agree_with_component_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.wormation-plugin"
            path.write_text(json.dumps(dict(manifest=dict(id="demo", version="1.0.0"),
                                            component="YQ==")))
            with patch.object(subprocess, "check_output", return_value="b" * 64):
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    package.inspect_bundle(path, "v1.0.0", verify=True)

    def test_provider_is_data_only_and_uses_verified_contract_pin(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), patch.dict(
                os.environ, GITHUB_OUTPUT="outputs"):
            root = Path(tmp)
            path = root / "provider.wormation-plugin"
            manifest = dict(id="account", version="1.0.0", credential_provider=True, kinds=[])
            (root / "manifest.toml").write_text(
                'id="account"\nversion="1.0.0"\ncredential_provider=true\nkinds=[]')
            self.assertEqual(package.project(root, ".", "auto", "v1.0.0")[1], "provider")
            with self.assertRaisesRegex(ValueError, "Data-only"):
                package.project(root, ".", "rust", None)
            path.write_text(json.dumps(dict(manifest=manifest, component="YQ==")))
            with self.assertRaisesRegex(ValueError, "component bytes"):
                package.inspect_bundle(path, None)
            path.write_text(json.dumps(dict(manifest=manifest, component="")))
            with patch.object(subprocess, "check_output", return_value="b"*64) as verify:
                package.inspect_bundle(path, "v1.0.0", verify=True)
                verify.assert_called_once_with(["verify", path], text=True)
            self.assertIn("component-sha256=" + "b"*64, Path("outputs").read_text())

    def test_guest_wit_accepts_only_the_two_supported_namespaces(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), patch.dict(
                os.environ, GITHUB_WORKSPACE=tmp, LANGUAGE="auto", PROJECT=".",
                GITHUB_REF_TYPE="branch", HOST_WIT="host.wit"):
            Path("manifest.toml").write_text('id="demo"\nversion="1.0.0"')
            Path("guest.py").touch()
            Path("build.sh").write_text("exit 42")
            Path("wit").mkdir()
            Path("host.wit").write_text("package wormation:node@0.2.0;")
            for name in ("wormation", "rustmation"):
                Path("wit/node.wit").write_text(f"package {name}:node@0.2.0;")
                with self.assertRaises(subprocess.CalledProcessError) as error:
                    package.main("build")
                self.assertEqual(error.exception.returncode, 42)
            Path("wit/node.wit").write_text("package rustmation:node@0.3.0;")
            with self.assertRaisesRegex(ValueError, "Refresh wit"):
                package.main("build")
            Path("wit/node.wit").unlink()
            pin = Path("sdk-wit.sha256")
            pin.write_text(hashlib.sha256(Path("host.wit").read_bytes()).hexdigest())
            with self.assertRaises(subprocess.CalledProcessError) as error:
                package.main("build")
            self.assertEqual(error.exception.returncode, 42)
            pin.write_text("0" * 64)
            with self.assertRaisesRegex(ValueError, "sdk-wit"):
                package.main("build")

    def test_failed_checks_stop_packaging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "manifest.toml").write_text('id="demo"\nversion="1.0.0"')
            (root / "src").mkdir()
            (root / "src/lib.rs").touch()
            (root / "Cargo.toml").touch()
            (root / "build.sh").write_text("touch plugin.wasm")
            (root / "check.py").write_text("raise SystemExit(42)")
            with chdir(root), patch.dict(os.environ, GITHUB_WORKSPACE=tmp, LANGUAGE="auto",
                            PROJECT=".", GITHUB_REF_TYPE="branch"):
                with self.assertRaises(subprocess.CalledProcessError) as error:
                    package.main("build")
                self.assertEqual(error.exception.returncode, 42)

    def test_select(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "manifest.toml").write_text('id="my-format"\nversion="1.2.0-rc.1"')
            for entry in ("guest.py", "guest.js"):
                (root / entry).touch()
            with self.assertRaisesRegex(ValueError, "Expected tag v1.2.0-rc.1"):
                package.project(root, ".", "auto", "v2")
            with self.assertRaisesRegex(ValueError, "explicitly"):
                package.project(root, ".", "auto", None)
            with self.assertRaisesRegex(ValueError, "checkout"):
                package.project(root, "..", "python", None)
            self.assertEqual(package.project(root, ".", "python", "v1.2.0-rc.1")[1], "python")

    def test_invalid_versions(self):
        for version in ("1.2.3+build", "1.02.0", "1.0", "1.2.3-00", "1.2.3-rc..1"):
            with self.assertRaises(ValueError):
                package.identity({"id": "test", "version": version}, None)

    def test_size(self):
        with tempfile.NamedTemporaryFile() as f:
            f.write(b'{"manifest":{"id":"' + b'a' * package.MAX_MANIFEST + b'"}}')
            f.flush()
            with self.assertRaisesRegex(ValueError, "96 KiB"):
                package.inspect_bundle(Path(f.name), None)
        with tempfile.NamedTemporaryFile() as f:
            f.truncate(package.MAX_SIZE + 1)
            with self.assertRaisesRegex(ValueError, "33 MiB"):
                package.inspect_bundle(Path(f.name), None)


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.tag = "v1.2.3-rc.1"
        self.name = "my-format-1.2.3-rc.1.wormation-plugin"
        self.data = b"fixture"
        self.digest = hashlib.sha256(self.data).hexdigest()
        self.releases = []
        self.commit = "abc"
        self.writes = []
        self.enterContext(patch.object(publisher, "api", self.api))
        self.enterContext(patch.object(publisher, "download", lambda _: self.data))
        self.upload = self.enterContext(patch.object(publisher, "upload", self.attach))

    def attach(self, release_id, name, data):
        self.writes.append("upload")
        self.releases[0]["assets"].append(dict(id=2, state="uploaded", name=name))

    def api(self, path, method="GET", **fields):
        if method != "GET":
            self.writes.append(method)
        if path.startswith("git/ref/"):
            return dict(object=dict(type="tag", sha="def"))
        if path == "git/tags/def":
            return dict(object=dict(type="commit", sha=self.commit))
        if path.startswith("releases?"):
            return self.releases
        if path == "releases/generate-notes":
            return dict(body="notes")
        if path == "releases":
            self.releases.append(dict(id=1, html_url="release", assets=[], **fields))
        elif path == "releases/1":
            self.releases[0].update(fields)
        else:
            self.fail(path)
        return self.releases[0]

    def run_release(self):
        return publisher.publish(self.tag, "abc", self.name, self.digest, b"fixture")

    def test_release_contract(self):
        fixtures = Path(__file__).parent / "fixtures/releases.json"
        for expected in json.loads(fixtures.read_text()):
            self.releases.clear()
            self.tag = expected["tag_name"]
            self.name = expected["assets"][0]["name"]
            self.run_release()
            self.assertEqual(self.releases[0]["prerelease"], expected["prerelease"])
            self.assertEqual(self.releases[0]["assets"][0]["name"], self.name)

    def test_duplicate_and_conflict(self):
        self.assertEqual(self.run_release(), "release")
        self.assertEqual(self.releases[0]["make_latest"], "false")
        self.writes.clear()
        self.run_release()
        self.data = b"different"
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.run_release()
        self.assertFalse(self.writes)

    def test_interrupted_upload(self):
        with patch.object(publisher, "upload", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.run_release()
        self.assertTrue(self.releases[0]["draft"])
        self.run_release()
        self.assertFalse(self.releases[0]["draft"])

    def test_partial_and_unrelated(self):
        self.run_release()
        item = self.releases[0]
        item["draft"] = True
        item["assets"][0]["state"] = "starter"
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.run_release()
        item["body"] = "user draft"
        with self.assertRaisesRegex(ValueError, "Unrelated"):
            self.run_release()
        self.assertTrue(item["draft"])

    def test_moved_tag_and_corrupt_artifact(self):
        self.commit = "changed"
        with self.assertRaisesRegex(ValueError, "moved"):
            self.run_release()
        self.digest = "changed"
        with self.assertRaisesRegex(ValueError, "Artifact changed"):
            self.run_release()
        self.assertFalse(self.writes)
