#!/bin/sh
# Test the workspace, review its release build and stage the user client.
set -eu
cd "$(dirname "$0")/.."
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-3}"
cargo test --workspace --locked
python3 scripts/check-licenses.py
mkdir -p dist
install -m755 "${CARGO_TARGET_DIR:-target}/release/nekodrop-linux" dist/nekodrop-linux
(cd dist && sha256sum nekodrop-linux > client.sha256)
