#!/bin/sh
# Exercise the actual GTK window and Rust protocol without a desktop or radio.
set -eu
cd "$(dirname "$0")/.."
test "$(id -u)" -ne 0
dbus-run-session -- /usr/bin/python3 tests/tray.py
cargo test -p nekodrop-linux --bin nekodrop-linux --locked --no-run --message-format=json |
    /usr/bin/python3 -c 'import json,sys; print(next(i["executable"] for i in map(json.loads,sys.stdin) if i.get("executable") and i["target"]["name"]=="nekodrop-linux"))' |
    (read -r bin
    export GSETTINGS_BACKEND=memory GDK_BACKEND=x11 GIO_USE_VFS=local GSK_RENDERER=cairo GTK_USE_PORTAL=0 GTK_A11Y=none
    export DBUS_SESSION_BUS_ADDRESS=unix:path=/dev/null
    xvfb-run -a -s '-screen 0 1366x900x24' /usr/bin/python3 tests/desktop.py "$bin")
