#!/bin/bash
# Installs the APK on the CI emulator, walks through the app and saves screenshots.
PKG=com.officetime.tracker
OUT=screens
mkdir -p "$OUT"

shot() { sleep "${2:-3}"; adb exec-out screencap -p > "$OUT/$1.png"; echo "saved $1"; }

# Tap the first on-screen element whose text/hint contains $1 (scrolls down if needed).
tap_text() {
  for i in 1 2 3 4; do
    adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1
    adb pull /sdcard/ui.xml ui.xml >/dev/null 2>&1
    pos=$(python3 - "$1" <<'PY'
import re, sys
t = sys.argv[1]
x = open('ui.xml', encoding='utf-8').read()
for n in re.findall(r'<node [^>]*>', x):
    if t in n:
        b = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', n)
        if b:
            x1, y1, x2, y2 = map(int, b.groups())
            print((x1 + x2) // 2, (y1 + y2) // 2)
            break
PY
)
    if [ -n "$pos" ]; then adb shell input tap $pos; echo "tapped $1"; return 0; fi
    adb shell input swipe 540 1700 540 700 300; sleep 1
  done
  echo "NOT FOUND: $1"
}

adb shell settings put secure location_mode 3
adb emu geo fix 90.3760 23.7465
adb install -r WorkPin.apk
adb shell monkey -p $PKG -c android.intent.category.LAUNCHER 1
shot 1-terms 15
tap_text "I have read and agree"
tap_text "Agree and continue"
shot 2-permissions 4

for p in ACCESS_FINE_LOCATION ACCESS_COARSE_LOCATION ACCESS_BACKGROUND_LOCATION POST_NOTIFICATIONS; do
  adb shell pm grant $PKG android.permission.$p
done
adb shell input keyevent KEYCODE_HOME; sleep 2
adb shell monkey -p $PKG -c android.intent.category.LAUNCHER 1
shot 3-setup 6

tap_text "Your office name"; sleep 1
adb shell input text "Head%sOffice"
adb shell input keyevent KEYCODE_BACK
tap_text "Use my current location"; sleep 8
shot 4-setup-filled 1
tap_text "Save and start tracking"
shot 5-today 10
adb shell cmd statusbar expand-notifications
shot 6-notifications 4
adb shell cmd statusbar collapse; sleep 1
tap_text "Reports"
shot 7-reports 3
tap_text "Settings"
shot 8-settings 3
adb shell cmd uimode night yes
tap_text "Today"
shot 9-today-dark 4
ls -l "$OUT"
