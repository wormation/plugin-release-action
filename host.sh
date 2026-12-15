#!/bin/bash
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
host=$(mktemp -d "$RUNNER_TEMP/host.XXXXXXXX")
git init -q "$host"
cd "$host"
git fetch --depth=1 https://github.com/wormation/wormation.git 05a296df478cc182656bd0f0ae3c5d219cb937dd
git checkout --detach FETCH_HEAD
export RUSTUP_TOOLCHAIN=1.99.0
rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
if [[ $1 == verify ]]; then
    mkdir -p crates/plugin-host/examples
    cp "$root/verify.rs" crates/plugin-host/examples/
    cargo build --locked -p wormation-plugin-host --example verify
    echo "$host/target/debug/examples" >> "$GITHUB_PATH"
else
    cargo build --locked -p wormation-server
    echo "$host/target/debug" >> "$GITHUB_PATH"
    echo "HOST_WIT=$host/crates/plugin-sdk/wit/node.wit" >> "$GITHUB_ENV"
fi
