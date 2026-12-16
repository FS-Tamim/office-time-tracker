#!/bin/bash
# Focus Time Tracker - macOS installer (per-user, no admin needed)
set -u
SRC="$(cd "$(dirname "$0")/.." && pwd)"
SUP="$HOME/Library/Application Support/FocusTimeTracker"
APP="$HOME/Applications/Focus Time Tracker.app"

echo ""
echo "  Installing Focus Time Tracker..."
echo ""

PY=""
for c in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/3.1[0-9]/bin/python3 \
         /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
    [ -x "$c" ] || continue
    if [ "$c" = "/usr/bin/python3" ] && ! xcode-select -p >/dev/null 2>&1; then
        continue        # avoid triggering the Xcode tools popup
    fi
    if "$c" -c "import tkinter, sqlite3, sys; assert sys.version_info >= (3, 9); tkinter.Tcl()" >/dev/null 2>&1; then
        PY="$c"; break
    fi
done

if [ -z "$PY" ]; then
    echo "  Python 3 (with its window toolkit) is needed, one time."
    echo "  Your browser will open python.org - download the macOS installer,"
    echo "  install it, then double-click 'Install on Mac.command' again."
    open "https://www.python.org/downloads/macos/"
    exit 1
fi
echo "  Using Python: $PY"

echo "  Adding menu-bar support..."
"$PY" -m pip install --user --quiet pyobjc-framework-Cocoa sv-ttk >/dev/null 2>&1 || \
  "$PY" -m pip install --user --quiet --break-system-packages pyobjc-framework-Cocoa sv-ttk >/dev/null 2>&1
pkill -f "FocusTimeTracker.pyw" >/dev/null 2>&1
mkdir -p "$SUP"
cp "$SRC/FocusTimeTracker.pyw" "$SRC/icon.png" "$SUP/"
cp "$SRC/mac/uninstall.sh" "$SUP/"

# Build a real .app bundle
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cat > "$APP/Contents/MacOS/FocusTimeTracker" <<EOF
#!/bin/bash
export FTT_APP_BUNDLE="$APP"
exec "$PY" "$SUP/FocusTimeTracker.pyw"
EOF
chmod +x "$APP/Contents/MacOS/FocusTimeTracker"

cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Focus Time Tracker</string>
  <key>CFBundleDisplayName</key><string>Focus Time Tracker</string>
  <key>CFBundleIdentifier</key><string>com.focustimetracker.app</string>
  <key>CFBundleVersion</key><string>2.0</string>
  <key>CFBundleShortVersionString</key><string>2.0</string>
  <key>CFBundleExecutable</key><string>FocusTimeTracker</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppleEventsUsageDescription</key><string>Focus Time Tracker reads the name of the front window and browser tab to measure your productive time.</string>
</dict></plist>
EOF

# App icon
ICONSET="$(mktemp -d)/AppIcon.iconset"
mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
    sips -z $s $s "$SRC/icon_1024.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null 2>&1
    d=$((s*2))
    sips -z $d $d "$SRC/icon_1024.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null 2>&1
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns" >/dev/null 2>&1
xattr -dr com.apple.quarantine "$APP" >/dev/null 2>&1
touch "$APP"

echo ""
echo "  Done! 'Focus Time Tracker' is in your Applications folder (in your home folder)."
echo "  It will also start by itself every time you log in."
echo ""
echo "  macOS will ask for permissions the first time - please allow them:"
echo "    System Settings > Privacy & Security > Accessibility     -> Focus Time Tracker ON"
echo "    System Settings > Privacy & Security > Input Monitoring  -> Focus Time Tracker ON"
echo ""
open "$APP"
open "$HOME/Applications"
