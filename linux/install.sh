#!/bin/sh
# Install CaffeinateBar (Linux) for the current user. No sudo needed.
#
#   ./install.sh              copies to ~/.local/share/caffeinatebar,
#                             adds ~/.local/bin/caffeinatebar + a menu entry
#   ./install.sh --autostart  also start it at graphical login
#
# Uninstall: rm -rf ~/.local/share/caffeinatebar ~/.local/bin/caffeinatebar
#            ~/.local/share/applications/caffeinate-bar.desktop
#            ~/.config/autostart/caffeinate-bar.desktop
set -eu

SRC_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DATA_HOME=${XDG_DATA_HOME:-"$HOME/.local/share"}
BIN_HOME=${XDG_BIN_HOME:-"$HOME/.local/bin"}
CONFIG_HOME=${XDG_CONFIG_HOME:-"$HOME/.config"}
DEST="$DATA_HOME/caffeinatebar"

mkdir -p "$DEST" "$BIN_HOME" "$DATA_HOME/applications"
cp "$SRC_DIR/caffeinate_bar.py" "$SRC_DIR/caffeinate_core.py" \
   "$SRC_DIR/linux_awake.py" "$SRC_DIR/startup.py" "$DEST/"
cp -R "$SRC_DIR/assets" "$DEST/"
chmod +x "$DEST/caffeinate_bar.py"

cat > "$BIN_HOME/caffeinatebar" <<EOF
#!/bin/sh
exec python3 "$DEST/caffeinate_bar.py" "\$@"
EOF
chmod +x "$BIN_HOME/caffeinatebar"

cat > "$DATA_HOME/applications/caffeinate-bar.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=CaffeinateBar
Comment=Keep this computer awake (system tray)
Exec=$BIN_HOME/caffeinatebar
Icon=$DEST/assets/caffeinate-active.png
Terminal=false
Categories=Utility;
EOF

if [ "${1:-}" = "--autostart" ]; then
    mkdir -p "$CONFIG_HOME/autostart"
    cp "$DATA_HOME/applications/caffeinate-bar.desktop" "$CONFIG_HOME/autostart/caffeinate-bar.desktop"
    echo "Autostart enabled: $CONFIG_HOME/autostart/caffeinate-bar.desktop"
fi

echo "Installed to $DEST"
echo "Run it with: caffeinatebar            (tray, needs a desktop session)"
echo "         or: caffeinatebar --headless --minutes 30"
case ":$PATH:" in
    *":$BIN_HOME:"*) ;;
    *) echo "Note: $BIN_HOME is not on your PATH; add it or run $BIN_HOME/caffeinatebar directly." ;;
esac
