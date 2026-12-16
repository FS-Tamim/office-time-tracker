#!/bin/bash
# Focus Time Tracker - macOS uninstaller
echo ""
echo "  Uninstalling Focus Time Tracker..."
pkill -f "FocusTimeTracker.pyw" >/dev/null 2>&1
launchctl unload "$HOME/Library/LaunchAgents/com.focustimetracker.plist" >/dev/null 2>&1
rm -f "$HOME/Library/LaunchAgents/com.focustimetracker.plist"
rm -rf "$HOME/Applications/Focus Time Tracker.app"
rm -rf "$HOME/Library/Application Support/FocusTimeTracker"
read -r -p "  Also delete your tracked history on this Mac? (y/N) " a
if [[ "$a" =~ ^[yY] ]]; then
    rm -rf "$HOME/.focus_time_tracker"
    echo "  History deleted. (Copies in your sync folder were not touched.)"
else
    echo "  History kept in ~/.focus_time_tracker"
fi
echo "  Focus Time Tracker has been removed."
