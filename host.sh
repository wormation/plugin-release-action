#!/bin/bash
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
if [[ $(uname -sm) == 'Linux x86_64' ]] &&
    grep -qs '^VERSION_ID="24.04"$' /etc/os-release && grep -qs '^ID=ubuntu$' /etc/os-release; then
    echo "release-tools linux-x86_64 prebuilt no-cache"
    python3 -I "$root/install_tools.py" "$@"
    if [[ $1 == build && ${2:-} == rust ]]; then
        start=$SECONDS
        rustup toolchain install 1.99.0 --profile minimal --target wasm32-unknown-unknown
        echo "release-stage rustup $((SECONDS-start))s"
    fi
else
    bash "$root/source-host.sh" "$@"
    if [[ $1 == build && ${2:-} == rust ]]; then
        export RUSTUP_TOOLCHAIN=1.99.0
        rustup target add wasm32-unknown-unknown
        cargo install wasm-tools --version 1.264.0 --locked
    fi
fi
