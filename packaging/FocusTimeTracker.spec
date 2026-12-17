# PyInstaller spec - builds FocusTimeTracker.exe (Windows) or Focus Time Tracker.app (macOS)
import os
import sys

from PyInstaller.utils.hooks import collect_data_files

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
IS_MAC = sys.platform == "darwin"
TARGET_ARCH = os.environ.get("FTT_TARGET_ARCH") or None

a = Analysis(
    [os.path.join(ROOT, "FocusTimeTracker.pyw")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "icon.png"), "."), (os.path.join(ROOT, "icon.ico"), ".")]
          + collect_data_files("sv_ttk"),
    hiddenimports=["sv_ttk"] + (["pystray._win32", "PIL.Image"] if sys.platform == "win32"
                                else ["AppKit", "Foundation", "objc"] if IS_MAC else []),
    excludes=["numpy", "matplotlib", "pandas", "unittest", "pydoc"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FocusTimeTracker",
    console=False,
    upx=False,
    target_arch=TARGET_ARCH if IS_MAC else None,
    icon=os.path.join(ROOT, "packaging", "AppIcon.icns") if IS_MAC
    else os.path.join(ROOT, "icon.ico"),
)

coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="FocusTimeTracker")

if IS_MAC:
    app = BUNDLE(
        coll,
        name="Focus Time Tracker.app",
        icon=os.path.join(ROOT, "packaging", "AppIcon.icns"),
        bundle_identifier="com.focustimetracker.app",
        version="2.6",
        info_plist={
            "CFBundleDisplayName": "Focus Time Tracker",
            "CFBundleShortVersionString": "2.6",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "NSAppleEventsUsageDescription":
                "Focus Time Tracker reads the name of the front window and browser "
                "tab to measure your productive time.",
        },
    )
