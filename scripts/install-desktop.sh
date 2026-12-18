#!/bin/sh
# Register this build for the current user. No polkit actions or system changes.
set -eu
test "$(id -u)" -ne 0 || { echo "Run as your desktop user" >&2; exit 1; }
cd "$(dirname "$0")/.."
test -x dist/nekodrop-linux
/usr/bin/python3 -c 'import gi, cairo
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw
assert Gtk.get_minor_version() >= 10 and Adw.get_minor_version() >= 5'
root=$(pwd -P)
case "$root" in
  *[!a-zA-Z0-9_./" "-]*) echo "Choose a simple directory name for desktop registration" >&2; exit 1;;
esac
base=${XDG_DATA_HOME:-"$HOME/.local/share"}
id=io.github.nekodrop.Linux
apps="$base/applications"
icons="$base/icons/hicolor/512x512/apps"
mkdir -p "$apps" "$icons"
file="$apps/$id.desktop"
if [ -L "$file" ] || { [ -f "$file" ] && ! grep -qx 'X-NekoDrop-Local=true' "$file"; }; then
    echo "A different desktop entry already exists at $file" >&2
    exit 1
fi
if [ -L "$icons/$id.png" ] || { [ -f "$icons/$id.png" ] && ! cmp -s desktop/assets/nekodrop.png "$icons/$id.png"; }; then
    echo "A different icon already exists for $id" >&2
    exit 1
fi
install -m644 desktop/assets/nekodrop.png "$icons/$id.png"
cat > "$file" <<EOF
[Desktop Entry]
Type=Application
Name=NekoDrop
GenericName=AirDrop file transfer
Comment=Send and receive files with nearby Apple devices
Exec=/usr/bin/python3 -Es "$root/desktop/nekodrop.py"
Icon=$id
StartupWMClass=$id
Terminal=false
Categories=Network;FileTransfer;
Keywords=AirDrop;Share;iPhone;Files;
X-NekoDrop-Local=true
EOF
if command -v desktop-file-validate >/dev/null; then
    desktop-file-validate "$file"
fi
echo "$file"
