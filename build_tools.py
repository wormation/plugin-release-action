"""Package only the locked Linux host tools, from a clean GitHub runner."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tomllib


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def notices(core):
    licenses = core / "admin-ui/public/licenses"
    text = licenses / "THIRD_PARTY_LICENSES.txt"
    inventory = json.loads((licenses / "third-party-licenses.json").read_text())
    if (inventory["generated_from"]["Cargo.lock"] != sha(core / "Cargo.lock")
            or inventory["notice_sha256"] != sha(text)
            or inventory["wormation_license_text"] != (core / "LICENSE").read_text()):
        raise ValueError("Stale core notice snapshot")
    covered = {(c["name"], "v" + c["version"]) for c in inventory["components"]
               if c["ecosystem"] == "rust" and c["license_text_id"] in inventory["license_texts"]}
    tree = subprocess.check_output([
        "cargo", "tree", "--locked", "--offline", "--prefix", "none", "--target", "x86_64-unknown-linux-gnu",
        "-e", "normal,no-proc-macro", "-p", "wormation-server", "-p", "wormation-plugin-host",
    ], cwd=core, text=True)
    missing = {tuple(line.split()[:2]) for line in tree.splitlines()
               if line.strip() and f"({core}/" not in line} - covered
    if missing:
        raise ValueError(f"Missing redistribution notices: {sorted(missing)}")
    return {"LICENSE": core / "LICENSE", text.name: text}


def main():
    core = Path(os.environ["RELEASE_HOST_ROOT"])
    out = Path("dist")
    out.mkdir()
    common = notices(core)
    provenance = {
        "host": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=core, text=True).strip(),
        "lock": sha(core / "Cargo.lock"),
        "sdk": next(p["version"] for p in tomllib.loads((core / "Cargo.lock").read_text())["package"]
                    if p["name"] == "wormation-plugin-sdk"),
        "recipe": os.environ["GITHUB_SHA"],
        "tag": os.environ["GITHUB_REF_NAME"],
        "platform": "linux-x86_64",
        "rust": subprocess.check_output(["rustc", "--version"], text=True).strip(),
        "verifier": sha(Path("verify.rs")),
        "archives": {},
    }
    for name, binary, extra in [
        ("host", "wormation-server", {"node.wit": Path(os.environ["HOST_WIT"]),
                                     "node-v3.wit": Path(os.environ["HOST_WIT_V3"])}),
        ("verify", "examples/verify", {}),
    ]:
        path = core / "target/debug" / binary
        subprocess.run(["strip", "--strip-unneeded", path], check=True)
        files = {path.name: path, **extra, **common}
        archive = out / f"{name}-linux-x86_64.tar.gz"
        with tarfile.open(archive, "w:gz", compresslevel=6) as tar:
            for entry, source in files.items():
                tar.add(source, arcname=entry, recursive=False)
        provenance["archives"][name] = {
            "size": archive.stat().st_size, "sha256": sha(archive),
            "files": {k: sha(v) for k, v in files.items()},
        }
    print(json.dumps(provenance, indent=2))
    (out / "tools.json").write_text(json.dumps(provenance, indent=2) + "\n")


if __name__ == "__main__":
    main()
