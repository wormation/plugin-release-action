"""Build in the caller's checkout or independently inspect a downloaded bundle."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib

NUMBER = r"(?:0|[1-9][0-9]*)"
IDENT = rf"(?:{NUMBER}|[0-9]*[A-Za-z-][A-Za-z0-9-]*)"
VERSION = rf"{NUMBER}\.{NUMBER}\.{NUMBER}(?:-{IDENT}(?:\.{IDENT})*)?"
MAX_SIZE = 33 * 1024 * 1024


def identity(manifest, tag):
    name, version = manifest["id"], manifest["version"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name):
        raise ValueError("Invalid package id")
    if len(version) > 64 or not re.fullmatch(VERSION, version):
        raise ValueError("Expected canonical SemVer without build metadata")
    if tag is not None and tag != "v" + version:
        raise ValueError(f"Expected tag v{version}")
    return name, version


def project(workspace, directory, language, tag):
    root = (workspace / directory).resolve()
    if not root.is_relative_to(workspace.resolve()):
        raise ValueError("Project must be within the checkout")
    identity(tomllib.loads((root / "manifest.toml").read_text()), tag)
    entries = {"rust": ["Cargo.toml", "src/lib.rs"],
               "javascript": ["guest.js"], "python": ["guest.py"]}
    found = [lang for lang, files in entries.items() if all((root / p).is_file() for p in files)]
    if language == "auto" and len(found) == 1:
        language = found[0]
    if language not in found:
        raise ValueError("Select an available language explicitly: rust, javascript or python")
    return root, language


def output(**values):
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        for key, value in values.items():
            print(f"{key.replace('_', '-')}={value}", file=out)


def inspect_bundle(path, tag, verify=False):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= MAX_SIZE:
        raise ValueError("Expected one regular bundle of at most 33 MiB")
    data = path.read_bytes()
    bundle = json.loads(data)
    if len(json.dumps(bundle["manifest"], ensure_ascii=False, separators=(",", ":")).encode()) > 16384:
        raise ValueError("Plugin manifest exceeds 16 KiB")
    name, version = identity(bundle["manifest"], tag)
    digest = hashlib.sha256(base64.b64decode(bundle["component"], validate=True)).hexdigest()
    if verify and subprocess.check_output(["verify", path], text=True).strip() != digest:
        raise ValueError("Host component digest mismatch")
    output(package_id=name, version=version, bundle_path=path,
           filename=f"{name}-{version}.wormation-plugin",
           bundle_sha256=hashlib.sha256(data).hexdigest(), component_sha256=digest)


def main(mode):
    tag = os.getenv("GITHUB_REF_NAME") if os.getenv("GITHUB_REF_TYPE") == "tag" else None
    if mode == "verify":
        path, = Path("incoming").iterdir()
        inspect_bundle(path, tag, verify=True)
        return
    root, language = project(Path(os.environ["GITHUB_WORKSPACE"]), os.environ["PROJECT"],
                             os.environ["LANGUAGE"], tag)
    if mode == "detect":
        output(language=language)
        return
    os.chdir(root)
    if language != "rust":
        current = Path(os.environ["HOST_WIT"]).read_bytes()
        legacy = current.replace(b"package wormation:node@0.2.0;", b"package rustmation:node@0.2.0;", 1)
        contract = Path("wit/node.wit")
        if contract.exists():
            if contract.read_bytes() not in (current, legacy):
                raise ValueError("Refresh wit/node.wit from the matching wormation/plugin-sdk release")
        else:
            pin = Path("sdk-wit.sha256")
            if not pin.is_file() or pin.read_text().strip() != hashlib.sha256(current).hexdigest():
                raise ValueError("Expected sdk-wit.sha256 matching the host WIT contract")
    Path("plugin.wasm").unlink(missing_ok=True)
    subprocess.run(["sh", "build.sh"], check=True)
    if not Path("plugin.wasm").is_file():
        raise ValueError("build.sh must produce plugin.wasm")
    if Path("check.py").exists():
        subprocess.run(["python3", "check.py"], check=True)
    path = Path(tempfile.mkdtemp(dir=os.environ["RUNNER_TEMP"])) / "bundle.wormation-plugin"
    subprocess.run(["wormation-server", "plugin", "pack", "--manifest", "manifest.toml",
                    "--component", "plugin.wasm", "--output", path], check=True)
    inspect_bundle(path, tag)


if __name__ == "__main__":
    main(sys.argv[1])
