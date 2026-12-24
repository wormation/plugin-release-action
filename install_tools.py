"""Install checksum-pinned binaries without executing anything from the guest."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time


ROOT = Path(__file__).resolve().parent
RELEASE = "https://github.com/wormation/plugin-release-action/releases/download"
WASM = "wasm-tools-1.264.0-x86_64-linux"
WASM_URL = f"https://github.com/bytecodealliance/wasm-tools/releases/download/v1.264.0/{WASM}.tar.gz"
WASM_ARCHIVE = {
    "size": 6095953,
    "sha256": "cd8f0476b2cf39b5ea938b1617cfd26b288323049ba623db111b49da718fd4a1",
    "files": {
        "wasm-tools": "b3da8951da00ec4a0347a699c141deb3ee7b07415dbf5f4a7d1dcf4c35fbc415",
        "LICENSE-APACHE": "a60eea817514531668d7e00765731449fe14d059d3249e0bc93b36de45f759f2",
        "LICENSE-MIT": "23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3",
        "LICENSE-Apache-2.0_WITH_LLVM-exception": "268872b9816f90fd8e85db5a28d33f8150ebb8dd016653fb39ef1f94f2686bc5",
        "README.md": "76318b8f2abd8cbdfc6c21d42b0cc0ce878f7cb3ff4e02c185b5b925c262beeb",
    },
}


def digest(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def unpack(archive, dest, pin, prefix=""):
    with archive.open("rb") as stream:
        if archive.stat().st_size != pin["size"] or digest(stream) != pin["sha256"]:
            raise ValueError("Release tool archive size or SHA-256 mismatch")
    remaining = dict(pin["files"])
    budget = 512 * 1024 * 1024
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if prefix and member.isdir() and member.name == prefix:
                continue
            name = member.name.removeprefix(prefix + "/") if prefix else member.name
            if (not member.isfile() or name not in remaining or Path(name).name != name
                    or (prefix and member.name != f"{prefix}/{name}")):
                raise ValueError(f"Unexpected release tool entry: {member.name!r}")
            budget -= member.size
            if budget < 0:
                raise ValueError("Release tools exceed extraction limit")
            path = dest / name
            with tar.extractfile(member) as source, path.open("xb") as target:
                while chunk := source.read(1024 * 1024):
                    target.write(chunk)
            with path.open("rb") as stream:
                if digest(stream) != remaining.pop(name):
                    raise ValueError(f"SHA-256 mismatch for {name}")
    if remaining:
        raise ValueError(f"Missing release tools: {sorted(remaining)}")
    for binary in {"wormation-server", "verify", "wasm-tools"} & pin["files"].keys():
        (dest / binary).chmod(0o755)


def install(name, url, pin, prefix=""):
    dest = Path(tempfile.mkdtemp(prefix="wormation-", dir=os.environ["RUNNER_TEMP"]))
    archive = dest / "download.tar.gz"
    start = time.monotonic()
    try:
        subprocess.run(["curl", "--disable", "--fail", "--silent", "--show-error",
                        "--proto", "=https", "--location", "--max-redirs", "5",
                        "--connect-timeout", "10", "--max-time", "90", "--retry", "2",
                        "--max-filesize", str(pin["size"]), "--output", archive, url],
                       check=True, timeout=300)
        downloaded = time.monotonic()
        unpack(archive, dest, pin, prefix)
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Cannot install {url}: {error}. Check the pinned release or revert "
                         "the action pin; do not override the checksum.") from error
    finally:
        archive.unlink(missing_ok=True)
    print(f"tool {name}: {pin['size']} bytes, download {downloaded-start:.3f}s, "
          f"verify and extract {time.monotonic()-downloaded:.3f}s")
    return dest


def main(mode, language="provider"):
    manifest = json.loads((ROOT / "tools.json").read_text())
    if mode not in ("build", "verify") or manifest["platform"] != "linux-x86_64":
        raise ValueError("Unexpected release mode or platform")
    tools = []
    if mode == "build":
        tools.append("host")
        if language == "rust":
            tools.append("wasm-tools")
    if mode == "verify" or language == "provider":
        tools.append("verify")
    paths = {}
    for name in tools:
        if name == "wasm-tools":
            paths[name] = install(name, WASM_URL, WASM_ARCHIVE, WASM)
        else:
            url = f"{RELEASE}/{manifest['tag']}/{name}-linux-x86_64.tar.gz"
            paths[name] = install(name, url, manifest["archives"][name])
    with open(os.environ["GITHUB_PATH"], "a") as out:
        for path in paths.values():
            print(path, file=out)
    if mode == "build":
        with open(os.environ["GITHUB_ENV"], "a") as out:
            print(f"HOST_WIT={paths['host']}/node.wit", file=out)
            print(f"HOST_WIT_V3={paths['host']}/node-v3.wit", file=out)


if __name__ == "__main__":
    main(*sys.argv[1:])
