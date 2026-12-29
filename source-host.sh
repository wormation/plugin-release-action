#!/bin/bash
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
# Only the tools workflow builds the next revision. Source fallback for
# consumers must match the reviewed binaries, even during a tools refresh.
case "$1" in
    produce) revision=7ba7c4e1b86eee3f058eb6b318a0729032a5fa6a ;;
    build|verify) revision=$(python3 -I -c 'import json, sys; print(json.load(sys.stdin)["host"])' < "$root/tools.json") ;;
    *) exit 2 ;;
esac
[[ $revision =~ ^[0-9a-f]{40}$ ]]
host=$(mktemp -d "$RUNNER_TEMP/host.XXXXXXXX")
git init -q "$host"
cd "$host"
git fetch --depth=1 https://github.com/wormation/wormation.git "$revision"
git checkout --detach FETCH_HEAD
echo "RELEASE_HOST_ROOT=$host" >> "$GITHUB_ENV"
export RUSTUP_TOOLCHAIN=1.99.0
rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
mkdir -p crates/plugin-host/examples
cp "$root/verify.rs" crates/plugin-host/examples/
cargo build --locked -p wormation-plugin-host --example verify
echo "$host/target/debug/examples" >> "$GITHUB_PATH"
if [[ $1 != verify ]]; then
    cargo build --locked -p wormation-server
    echo "$host/target/debug" >> "$GITHUB_PATH"
    cargo metadata --format-version 1 --locked | python3 -c '
import json, sys
from pathlib import Path
sdk, = [Path(p["manifest_path"]).parent for p in json.load(sys.stdin)["packages"]
        if p["name"] == "wormation-plugin-sdk"]
for key, directory in [("HOST_WIT", "wit"), ("HOST_WIT_V3", "wit-v3")]:
    path = sdk / directory / "node.wit"
    if path.is_file():
        print(f"{key}={path}")
' >> "$GITHUB_ENV"
fi
