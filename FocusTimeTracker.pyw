#!/usr/bin/env python3
"""
Focus Time Tracker
==================
* Tracks which app / website you use, all day, automatically.
* ONLY the apps and websites on YOUR productive list count as productive.
  Everything else is shown separately (Entertainment / Surfing / Other) but
  never counted as work.
* Counts mouse clicks and keystrokes (numbers only - it never records WHICH
  keys you press).
* Focus timer for a task, with a nudge when you drift to distractions.
* Daily / weekly / monthly reports that combine all your computers through a
  Google Drive / OneDrive / Dropbox folder.

Windows and macOS. Python 3.9+ standard library only (no extra packages).
"""

import csv
import ctypes
import json
import os
import platform
import re
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_NAME = "Focus Time Tracker"
VERSION = "2.6"
SYSTEM = platform.system()                    # "Windows", "Darwin", "Linux"
HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
LOCAL_DIR = os.path.join(os.path.expanduser("~"), ".focus_time_tracker")
LOCAL_DB = os.path.join(LOCAL_DIR, "local.db")
SETTINGS_PATH = os.path.join(LOCAL_DIR, "settings.json")
POLL_SECONDS = 1.0
SNAPSHOT_EVERY = 300
INSTANCE_PORT = 47613

CATEGORIES = ["Productive", "Entertainment", "Surfing", "Other", "Idle"]
CAT_LABEL = {"Productive": "Productive", "Entertainment": "Entertainment",
             "Surfing": "Surfing", "Other": "Other (not counted)",
             "Idle": "Away"}
COLORS = {"Productive": "#2e9d5b", "Entertainment": "#e0533d",
          "Surfing": "#e5a823", "Other": "#7a86a1", "Idle": "#c9cdd6"}
DISTRACTING = {"Entertainment", "Surfing"}
THEMES = {
    "light": dict(bg="#fafafa", card="#ffffff", fg="#1f2937", muted="#6b7280",
                  grid="#eef0f4", header="#0f172a", header2="#1e293b",
                  accent="#2e9d5b", line="#334155"),
    "dark": dict(bg="#1c1c1c", card="#262626", fg="#f3f4f6", muted="#9ca3af",
                 grid="#363636", header="#0b1220", header2="#16213a",
                 accent="#34b36a", line="#93c5fd"),
}
BROWSER_PROCS = ["chrome", "msedge", "microsoft edge", "firefox", "brave",
                 "opera", "vivaldi", "safari", "arc", "chromium"]
BROWSER_TITLE_PARTS = ["google chrome", "mozilla firefox", "microsoft edge",
                       "brave", "opera", "vivaldi", "safari", "chromium"]

# Offered on first run - nothing is productive until YOU tick it or add it.
SUGGESTIONS = [
    ("Overleaf", ["overleaf"]),
    ("VS Code", ["visual studio code", "code.exe", "code |"]),
    ("PyCharm", ["pycharm"]),
    ("Jupyter / Colab", ["jupyter", "colab"]),
    ("GitHub", ["github"]),
    ("Kaggle", ["kaggle"]),
    ("Stack Overflow", ["stack overflow"]),
    ("ChatGPT", ["chatgpt"]),
    ("Claude", ["claude"]),
    ("Google Scholar", ["google scholar"]),
    ("arXiv / papers", ["arxiv", "ieee xplore", "researchgate", "sciencedirect",
                        "springer", "acl anthology", "openreview",
                        "semantic scholar"]),
    ("Gmail", ["gmail"]),
    ("Outlook", ["outlook"]),
    ("Google Docs/Sheets/Slides", ["google docs", "google sheets", "google slides"]),
    ("Google Drive", ["google drive"]),
    ("Google Classroom", ["classroom"]),
    ("Microsoft Word", ["winword", "microsoft word"]),
    ("Microsoft Excel", ["excel"]),
    ("Microsoft PowerPoint", ["powerpnt", "microsoft powerpoint"]),
    ("PDF readers", ["acrobat", ".pdf", "preview |"]),
    ("Zotero / Mendeley", ["zotero", "mendeley"]),
    ("Notion", ["notion"]),
    ("Zoom / Teams / Meet", ["zoom", "teams", "google meet"]),
    ("Terminal", ["terminal", "powershell", "cmd.exe", "anaconda"]),
    ("YouTube lectures only", ["youtube + lecture", "youtube + tutorial",
                               "youtube + course"]),
    ("GRE / IELTS prep", ["gregmat", "ielts", "magoosh"]),
]

DEFAULT_CONFIG = {
    "version": 2,
    "idle_minutes": 2,
    "daily_goal_hours": 6,
    "distraction_alert_minutes": 5,
    "productive": [],
    "entertainment": ["youtube", "netflix", "prime video", "hoichoi", "chorki",
                      "bioscope", "twitch", "spotify", "tiktok", "9gag", "vlc",
                      "media player", "quicktime", "steam"],
    "surfing": ["facebook", "instagram", "reddit", "twitter", " / x",
                "pinterest", "quora", "prothom alo", "prothomalo", "bdnews24",
                "the daily star", "linkedin", "whatsapp", "messenger"],
    "deleted": [],            # [{"label", "from", "to"}] history removed by the user
    "ignored": [],            # sites/apps never tracked
    "no_idle_when_title_has": ["youtube", "netflix", "prime video", "hoichoi",
                               "chorki", "zoom", "google meet",
                               "microsoft teams", "vlc", "media player",
                               "quicktime"],
}


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def fmt_hm(sec):
    sec = int(sec or 0)
    h, m = divmod(sec // 60, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


def fmt_hms(sec):
    sec = int(sec or 0)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def fmt_n(n):
    n = int(n or 0)
    return f"{n / 1000:.1f}k" if n >= 10000 else f"{n:,}"


def device_name():
    name = socket.gethostname().split(".")[0] or "computer"
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)


def open_path(path):
    try:
        if SYSTEM == "Windows":
            os.startfile(path)  # type: ignore[attr-defined]
        elif SYSTEM == "Darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showerror(APP_NAME, f"Could not open {path}\n{e}")


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def flat_button(parent, text, command, bg, hover=None, fg="white", font=None,
                padx=10, pady=4, width=None):
    """A coloured button made from a Label, because macOS ignores tk.Button colours."""
    b = tk.Label(parent, text=text, bg=bg, fg=fg, font=font, padx=padx, pady=pady,
                 cursor="hand2")
    if width:
        b.config(width=width)
    b._bg, b._hover = bg, hover or bg

    def set_colors(new_bg, new_hover=None):
        b._bg, b._hover = new_bg, new_hover or new_bg
        b.config(bg=new_bg)
    b.set_colors = set_colors
    b.bind("<ButtonRelease-1>", lambda e: command())
    b.bind("<Enter>", lambda e: b.config(bg=b._hover))
    b.bind("<Leave>", lambda e: b.config(bg=b._bg))
    return b


def log_error(text):
    try:
        os.makedirs(LOCAL_DIR, exist_ok=True)
        with open(os.path.join(LOCAL_DIR, "error.log"), "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}\n")
    except Exception:
        pass


# --------------------------------------------------------------------------
# Settings (this computer) and config (shared through the sync folder)
# --------------------------------------------------------------------------
class Settings:
    def __init__(self):
        os.makedirs(LOCAL_DIR, exist_ok=True)
        self.data = load_json(SETTINGS_PATH, {})
        self.data.setdefault("sync_folder", "")
        self.data.setdefault("device", device_name())

    def save(self):
        save_json(SETTINGS_PATH, self.data)

    @property
    def sync_folder(self):
        f = self.data.get("sync_folder") or ""
        return f if f and os.path.isdir(f) else ""

    @property
    def device(self):
        return self.data["device"]

    @property
    def config_path(self):
        return os.path.join(self.sync_folder or LOCAL_DIR, "config.json")

    @property
    def todos_path(self):
        return os.path.join(self.sync_folder or LOCAL_DIR, "todos.json")

    def config_exists(self):
        return os.path.exists(self.config_path)

    def load_config(self):
        cfg = load_json(self.config_path, None)
        if not isinstance(cfg, dict):
            cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        for k, v in DEFAULT_CONFIG.items():
            cfg.setdefault(k, json.loads(json.dumps(v)))
        return cfg

    def save_config(self, cfg):
        save_json(self.config_path, cfg)


# --------------------------------------------------------------------------
# Categorising
# --------------------------------------------------------------------------
def entry_matches(entry, text):
    """'overleaf' matches if present; 'youtube + lecture' needs both words."""
    parts = [p.strip().lower() for p in entry.split(" + ")] if " + " in entry \
        else [entry.lower()]
    parts = [p for p in parts if p]
    return bool(parts) and all(p in text for p in parts)


def categorize(app, title, cfg):
    text = f"{app} | {title}".lower()
    for e in cfg.get("productive", []):
        if entry_matches(e, text):
            return "Productive"
    for e in cfg.get("entertainment", []):
        if entry_matches(e, text):
            return "Entertainment"
    for e in cfg.get("surfing", []):
        if entry_matches(e, text):
            return "Surfing"
    if is_browser(app):
        return "Surfing"
    return "Other"


def deleted_index(cfg):
    idx = {}
    for d in cfg.get("deleted", []):
        idx.setdefault(str(d.get("label", "")).lower(), []).append(
            (d.get("from", "0000-00-00"), d.get("to", "9999-12-31")))
    return idx


def is_deleted(idx, label, day):
    ranges = idx.get((label or "").lower())
    return bool(ranges) and any(a <= day <= b for a, b in ranges)


_SEP = re.compile(r"\s+[-–—|]\s+")


def app_display(app):
    base = os.path.basename(app or "")
    return re.sub(r"\.exe$", "", base, flags=re.I) or "Unknown"


def is_browser(app):
    a = (app or "").lower()
    return any(b in a for b in BROWSER_PROCS)


def make_label(app, title):
    """Short name for reports: the website for browsers, otherwise the app."""
    name = app_display(app)
    if name.lower() == "applicationframehost" and title:
        return title[:60]
    if not is_browser(app) or not title:
        return name
    t = title.replace("​", "")
    t = re.sub(r"^\(\d+\+?\)\s*", "", t)
    clean = []
    for p in (x.strip() for x in _SEP.split(t)):
        if not p:
            continue
        pl = p.lower()
        if any(b in pl for b in BROWSER_TITLE_PARTS):
            continue
        if re.fullmatch(r"(personal|work|default|profile \d+|private browsing|"
                        r"incognito|inprivate)", pl):
            continue
        clean.append(re.sub(r"\s+and \d+ more pages?$", "", p))
    if not clean:
        return f"{name} (new tab)"
    return clean[-1][:60]


# --------------------------------------------------------------------------
# Mouse-click and keystroke COUNTER (never records which keys)
# --------------------------------------------------------------------------
class InputCounter:
    def __init__(self):
        self.lock = threading.Lock()
        self.clicks = 0
        self.keys = 0
        self.available = False
        self.note = ""
        if SYSTEM == "Windows":
            threading.Thread(target=self._win_thread, daemon=True).start()
        elif SYSTEM == "Darwin":
            self._mac_setup()
        else:
            self.note = "Click/keystroke counting is available on Windows and macOS."

    # ---- Windows: low-level hooks that only increment counters ----
    def _win_thread(self):
        try:
            from ctypes import wintypes
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            LRESULT = ctypes.c_ssize_t
            HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int,
                                          wintypes.WPARAM, wintypes.LPARAM)
            user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC,
                                                 wintypes.HINSTANCE, wintypes.DWORD]
            user32.SetWindowsHookExW.restype = ctypes.c_void_p
            user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                              wintypes.WPARAM, wintypes.LPARAM]
            user32.CallNextHookEx.restype = LRESULT
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG),
                                           wintypes.HWND, wintypes.UINT,
                                           wintypes.UINT]
            kernel32.GetModuleHandleW.restype = wintypes.HMODULE
            kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]

            class KBD(ctypes.Structure):
                _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                            ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                            ("extra", ctypes.c_size_t)]
            last_down = {}

            def kb_proc(n, w, l):
                try:
                    if n == 0 and w in (0x100, 0x104):          # key down
                        vk = ctypes.cast(l, ctypes.POINTER(KBD)).contents.vkCode
                        now = time.monotonic()
                        prev = last_down.get(vk)
                        last_down[vk] = now
                        if prev is None or now - prev > 0.8:    # ignore auto-repeat
                            with self.lock:
                                self.keys += 1
                    elif n == 0 and w in (0x101, 0x105):        # key up
                        vk = ctypes.cast(l, ctypes.POINTER(KBD)).contents.vkCode
                        last_down.pop(vk, None)
                except Exception:
                    pass
                return user32.CallNextHookEx(None, n, w, l)

            def mouse_proc(n, w, l):
                if n == 0 and w in (0x201, 0x204, 0x207, 0x20B):  # button down
                    with self.lock:
                        self.clicks += 1
                return user32.CallNextHookEx(None, n, w, l)

            self._kb = HOOKPROC(kb_proc)        # keep references alive
            self._ms = HOOKPROC(mouse_proc)
            hmod = kernel32.GetModuleHandleW(None)
            h1 = user32.SetWindowsHookExW(13, self._kb, hmod, 0)
            h2 = user32.SetWindowsHookExW(14, self._ms, hmod, 0)
            if not h1 and not h2:
                self.note = f"Could not start counting (error {ctypes.get_last_error()})"
                return
            self.available = True
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as e:
            self.note = f"Click/key counting unavailable: {e}"

    # ---- macOS: system event counters (no hook needed) ----
    def _mac_setup(self):
        try:
            self.cg = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices."
                                  "framework/ApplicationServices")
            f = self.cg.CGEventSourceCounterForEventType
            f.restype = ctypes.c_uint32
            f.argtypes = [ctypes.c_int32, ctypes.c_uint32]
            self._mac_last = self._mac_read()
            self.available = True
        except Exception as e:
            self.note = f"Click/key counting unavailable: {e}"

    def _mac_read(self):
        f = self.cg.CGEventSourceCounterForEventType
        clicks = sum(f(1, t) for t in (1, 3, 25))   # left, right, other down
        keys = f(1, 10)                             # key down
        return clicks, keys

    def take(self):
        """Return (clicks, keys) since the last call."""
        if SYSTEM == "Darwin" and self.available:
            try:
                c, k = self._mac_read()
                lc, lk = self._mac_last
                self._mac_last = (c, k)
                dc, dk = c - lc, k - lk
                return (dc if 0 <= dc < 1000 else 0, dk if 0 <= dk < 1000 else 0)
            except Exception:
                return 0, 0
        with self.lock:
            c, k = self.clicks, self.keys
            self.clicks = self.keys = 0
        return c, k


# --------------------------------------------------------------------------
# Active window + idle time
# --------------------------------------------------------------------------
class WindowProbe:
    def __init__(self):
        self.error = ""
        if SYSTEM == "Windows":
            self._win_setup()
        elif SYSTEM == "Darwin":
            try:
                cg = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices."
                                 "framework/ApplicationServices")
                cg.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double
                cg.CGEventSourceSecondsSinceLastEventType.argtypes = [
                    ctypes.c_int32, ctypes.c_uint32]
                self.cg = cg
            except Exception:
                self.cg = None

    def _win_setup(self):
        from ctypes import wintypes
        self.wt = wintypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                               ctypes.POINTER(wintypes.DWORD)]
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD)]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.GetTickCount.restype = wintypes.DWORD

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
        u.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
        self.u, self.k, self.LII = u, k, LASTINPUTINFO

    def _win_active(self):
        wt = self.wt
        hwnd = self.u.GetForegroundWindow()
        if not hwnd:
            return "", ""
        n = self.u.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        self.u.GetWindowTextW(hwnd, buf, n + 1)
        pid = wt.DWORD()
        self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        app = ""
        h = self.k.OpenProcess(0x1000, False, pid.value)
        if h:
            size = wt.DWORD(1024)
            pbuf = ctypes.create_unicode_buffer(1024)
            if self.k.QueryFullProcessImageNameW(h, 0, pbuf, ctypes.byref(size)):
                app = os.path.basename(pbuf.value)
            self.k.CloseHandle(h)
        return app, buf.value

    def _win_idle(self):
        lii = self.LII()
        lii.cbSize = ctypes.sizeof(lii)
        if not self.u.GetLastInputInfo(ctypes.byref(lii)):
            return 0
        return ((self.k.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0

    _MAC_SCRIPT = '''
    tell application "System Events"
        set p to first application process whose frontmost is true
        set appName to name of p
        set winTitle to ""
        try
            set winTitle to name of front window of p
        end try
    end tell
    return appName & "|||" & winTitle
    '''

    def _mac_active(self):
        r = subprocess.run(["osascript", "-e", self._MAC_SCRIPT],
                           capture_output=True, text=True, timeout=3)
        if r.returncode != 0:
            self.error = r.stderr.strip() or "permission needed"
            return "", ""
        self.error = ""
        app, _, title = r.stdout.strip().partition("|||")
        if is_browser(app):
            tab = self._mac_browser_tab(app)
            if tab:
                title = tab
        return app, title

    def _mac_browser_tab(self, app):
        if "safari" in app.lower():
            s = (f'tell application "{app}" to return (name of front document) '
                 f'& " | " & (URL of front document)')
        elif "firefox" in app.lower():
            return ""
        else:
            s = (f'tell application "{app}" to return (title of active tab of '
                 f'front window) & " | " & (URL of active tab of front window)')
        try:
            r = subprocess.run(["osascript", "-e", s], capture_output=True,
                               text=True, timeout=2)
            t = r.stdout.strip()
            if r.returncode == 0 and t:
                name, _, url = t.rpartition(" | ")
                host = re.sub(r"^https?://(www\.)?", "", url).split("/")[0]
                return f"{name} - {app} ({host})"
        except Exception:
            pass
        return ""

    def _mac_idle(self):
        if self.cg is not None:
            return self.cg.CGEventSourceSecondsSinceLastEventType(1, 0xFFFFFFFF)
        r = subprocess.run(["ioreg", "-c", "IOHIDSystem"], capture_output=True,
                           text=True, timeout=3)
        m = re.search(r'"HIDIdleTime" = (\d+)', r.stdout)
        return int(m.group(1)) / 1e9 if m else 0

    def _linux_active(self):
        def run(cmd):
            return subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=2).stdout.strip()
        title = run(["xdotool", "getactivewindow", "getwindowname"])
        pid = run(["xdotool", "getactivewindow", "getwindowpid"])
        app = ""
        if pid.isdigit():
            try:
                with open(f"/proc/{pid}/comm") as f:
                    app = f.read().strip()
            except OSError:
                pass
        return app, title

    def active(self):
        try:
            if SYSTEM == "Windows":
                return self._win_active()
            if SYSTEM == "Darwin":
                return self._mac_active()
            return self._linux_active()
        except Exception as e:
            self.error = str(e)
            return "", ""

    def idle_seconds(self):
        try:
            if SYSTEM == "Windows":
                return self._win_idle()
            if SYSTEM == "Darwin":
                return self._mac_idle()
            out = subprocess.run(["xprintidle"], capture_output=True, text=True,
                                 timeout=2).stdout.strip()
            return int(out) / 1000.0
        except Exception:
            return 0


# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS segments(
    id INTEGER PRIMARY KEY, device TEXT, day TEXT, start REAL, end REAL,
    app TEXT, label TEXT, title TEXT, category TEXT, task TEXT,
    clicks INTEGER DEFAULT 0, keys INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS seg_day ON segments(day);
CREATE TABLE IF NOT EXISTS sessions(
    id INTEGER PRIMARY KEY, device TEXT, day TEXT, task TEXT, start REAL,
    end REAL, elapsed REAL, focused REAL, distracted REAL, away REAL,
    clicks INTEGER DEFAULT 0, keys INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ses_day ON sessions(day);
"""


def db_connect(path=LOCAL_DB):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    for table in ("segments", "sessions"):
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for col in ("clicks", "keys"):
            if col not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} INTEGER DEFAULT 0")
    conn.commit()
    return conn


def snapshot_to_sync(settings):
    folder = settings.sync_folder
    if not folder:
        return False
    dest = os.path.join(folder, f"device_{settings.device}.db")
    tmp = dest + ".part"
    src = sqlite3.connect(LOCAL_DB, timeout=10)
    try:
        if os.path.exists(tmp):
            os.remove(tmp)
        out = sqlite3.connect(tmp)
        src.backup(out)
        out.execute("PRAGMA journal_mode=DELETE")
        out.close()
        os.replace(tmp, dest)
        return True
    finally:
        src.close()


class Store:
    """Reads this computer's data + the snapshots of your other computers."""

    def __init__(self, settings):
        self.s = settings

    def _sources(self):
        srcs = [LOCAL_DB]
        folder = self.s.sync_folder
        if folder:
            mine = f"device_{self.s.device}.db"
            try:
                for fn in sorted(os.listdir(folder)):
                    if fn.startswith("device_") and fn.endswith(".db") and fn != mine:
                        srcs.append(os.path.join(folder, fn))
            except OSError:
                pass
        return srcs

    def devices(self):
        return [self.s.device] + [os.path.basename(p)[7:-3]
                                  for p in self._sources()[1:]]

    def rows(self, s, e, cfg):
        """(device, day, task, label, category, seconds, clicks, keys).
        Categories are recomputed from the CURRENT shared list, so data from
        every computer is judged by the same rules immediately."""
        raw = self.query(
            "SELECT device, day, task, app, title, label, category='Idle', "
            "SUM(end-start), SUM(clicks), SUM(keys) FROM segments "
            "WHERE day BETWEEN ? AND ? "
            "GROUP BY device, day, task, app, title, label, category='Idle'", (s, e))
        cache, out = {}, []
        dele = deleted_index(cfg)
        for dev, day, task, app, title, label, idle, sec, cl, ky in raw:
            if dele and is_deleted(dele, label, day):
                continue
            if idle:
                cat = "Idle"
            else:
                k = (app, title)
                cat = cache.get(k)
                if cat is None:
                    cat = cache[k] = categorize(app or "", title or "", cfg)
            out.append((dev or "?", day, task or "", label, cat, sec or 0,
                        cl or 0, ky or 0))
        return out

    def day_segments(self, day, cfg):
        out, cache = [], {}
        dele = deleted_index(cfg)
        for st, en, app, title, cat, cl, ky, label in self.query(
                "SELECT start, end, app, title, category, clicks, keys, label "
                "FROM segments WHERE day=?", (day,)):
            if dele and is_deleted(dele, label, day):
                continue
            if cat != "Idle":
                k = (app, title)
                cat = cache.get(k) or cache.setdefault(
                    k, categorize(app or "", title or "", cfg))
            out.append((st, en, cat, cl or 0, ky or 0))
        return out

    def query(self, sql, params=()):
        rows = []
        for path in self._sources():
            try:
                if path == LOCAL_DB:
                    conn = sqlite3.connect(path, timeout=5)
                else:
                    uri = "file:" + path.replace("\\", "/") + "?mode=ro&immutable=1"
                    conn = sqlite3.connect(uri, uri=True, timeout=5)
                rows.extend(conn.execute(sql, params).fetchall())
                conn.close()
            except sqlite3.Error:
                continue
        return rows


# --------------------------------------------------------------------------
# Background tracker
# --------------------------------------------------------------------------
class Tracker(threading.Thread):
    def __init__(self, settings):
        super().__init__(daemon=True)
        self.settings = settings
        self.cfg = settings.load_config()
        self.probe = WindowProbe()
        self.inputs = InputCounter()
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.current = None
        self.now = {"app": "", "label": "Starting…", "title": "", "category": "Other"}
        self.timer_task = ""
        self.timer_running = False
        self.timer_start = None
        self.t_elapsed = self.t_focus = self.t_distract = self.t_away = 0.0
        self.t_clicks = self.t_keys = 0
        self.distract_streak = 0.0
        self.alerted = False
        self.pending_alert = None
        self.last_snapshot = time.time() - SNAPSHOT_EVERY + 20
        self.sync_status = ""

    # ---- timer ----
    def start_timer(self, task):
        with self.lock:
            if self.timer_start is None:
                self.timer_start = time.time()
                self.t_elapsed = self.t_focus = self.t_distract = self.t_away = 0.0
                self.t_clicks = self.t_keys = 0
            self.timer_task = task.strip() or "Untitled task"
            self.timer_running = True
            self.distract_streak, self.alerted = 0.0, False

    def pause_timer(self):
        with self.lock:
            self.timer_running = False

    def stop_timer(self):
        with self.lock:
            if self.timer_start is None:
                return None
            row = (self.settings.device, date.today().isoformat(), self.timer_task,
                   self.timer_start, time.time(), self.t_elapsed, self.t_focus,
                   self.t_distract, self.t_away, self.t_clicks, self.t_keys)
            self.timer_running = False
            self.timer_start = None
        if row[5] >= 5:
            conn = db_connect()
            conn.execute("INSERT INTO sessions(device,day,task,start,end,elapsed,"
                         "focused,distracted,away,clicks,keys) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?)", row)
            conn.commit()
            conn.close()
        return row

    def timer_state(self):
        with self.lock:
            return dict(task=self.timer_task, running=self.timer_running,
                        active=self.timer_start is not None, elapsed=self.t_elapsed,
                        focused=self.t_focus, distracted=self.t_distract,
                        away=self.t_away, clicks=self.t_clicks, keys=self.t_keys)

    # ---- loop ----
    def run(self):
        conn = db_connect()
        last = time.time()
        while not self.stop_event.wait(POLL_SECONDS):
            now = time.time()
            dt = now - last
            last = now
            if dt > 15:                 # computer slept: don't count the gap
                dt = 0
                self.current = None
                self.inputs.take()
            try:
                self._tick(conn, now, dt)
            except Exception as e:
                self.probe.error = str(e)
            if now - self.last_snapshot > SNAPSHOT_EVERY:
                self.snapshot()
        conn.close()

    def snapshot(self):
        self.last_snapshot = time.time()
        try:
            if snapshot_to_sync(self.settings):
                self.sync_status = "Synced " + datetime.now().strftime("%H:%M")
            else:
                self.sync_status = "This computer only (no sync folder)"
        except Exception as e:
            self.sync_status = f"Sync error: {e}"

    def _tick(self, conn, now, dt):
        cfg = self.cfg
        app, title = self.probe.active()
        idle = self.probe.idle_seconds()
        clicks, keys = self.inputs.take()
        category = categorize(app, title, cfg)
        label = make_label(app, title) if (app or title) else "Desktop"
        ignored = [x.lower() for x in cfg.get("ignored", [])]
        if ignored and (label.lower() in ignored or
                        any(" + " not in x and len(x) > 2 and x in f"{app} | {title}".lower()
                            for x in ignored)):
            with self.lock:
                self.now = {"app": "", "label": "Not tracked", "title": "",
                            "category": "Other"}
            self.current = None
            return
        low = f"{app} {title}".lower()
        if (idle >= float(cfg.get("idle_minutes", 2)) * 60 and not clicks and not keys
                and not any(k in low for k in cfg.get("no_idle_when_title_has", []))):
            category, label = "Idle", "Away (no keyboard/mouse)"

        with self.lock:
            task = self.timer_task if self.timer_running else ""
            if self.timer_running:
                self.t_elapsed += dt
                self.t_clicks += clicks
                self.t_keys += keys
                if category == "Idle":
                    self.t_away += dt
                elif category == "Productive":
                    self.t_focus += dt
                else:
                    self.t_distract += dt
                if category in DISTRACTING:
                    self.distract_streak += dt
                    limit = float(cfg.get("distraction_alert_minutes", 5)) * 60
                    if limit > 0 and self.distract_streak >= limit and not self.alerted:
                        self.alerted = True
                        self.pending_alert = (label, task)
                else:
                    self.distract_streak, self.alerted = 0.0, False
            self.now = {"app": app, "label": label, "title": title,
                        "category": category}

        day = date.today().isoformat()
        key = (day, app, label, title, category, task)
        cur = self.current
        if cur and cur["key"] == key:
            conn.execute("UPDATE segments SET end=?, clicks=clicks+?, keys=keys+? "
                         "WHERE id=?", (now, clicks, keys, cur["id"]))
        else:
            start = now - dt if dt else now
            cid = conn.execute(
                "INSERT INTO segments(device,day,start,end,app,label,title,category,"
                "task,clicks,keys) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (self.settings.device, day, start, now, app, label, title,
                 category, task, clicks, keys)).lastrowid
            self.current = {"key": key, "id": cid}
        conn.commit()


# --------------------------------------------------------------------------
# Periods
# --------------------------------------------------------------------------
def period_range(kind, anchor):
    if kind == "Day":
        return anchor, anchor
    if kind == "Week":                        # Monday to Sunday
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=6)
    start = anchor.replace(day=1)
    nxt = (start + timedelta(days=32)).replace(day=1)
    return start, nxt - timedelta(days=1)


def shift_anchor(kind, anchor, step):
    if kind == "Day":
        return anchor + timedelta(days=step)
    if kind == "Week":
        return anchor + timedelta(days=7 * step)
    m = anchor.month - 1 + step
    return date(anchor.year + m // 12, m % 12 + 1, 1)


# --------------------------------------------------------------------------
# Single instance (so auto-start + double-click never double-count)
# --------------------------------------------------------------------------
def claim_single_instance():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if SYSTEM == "Windows":
            s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", -5), 1)
        else:      # allow re-binding right after a quit (TIME_WAIT); a live owner still blocks
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", INSTANCE_PORT))
        s.listen(2)
        return s
    except OSError:
        try:
            c = socket.create_connection(("127.0.0.1", INSTANCE_PORT), timeout=1)
            c.sendall(b"show")
            c.close()
        except OSError:
            pass
        return None


# --------------------------------------------------------------------------
# UI
# --------------------------------------------------------------------------
class App:
    def __init__(self, root, server_sock=None):
        self.root = root
        self.settings = Settings()
        first_run = not self.settings.config_exists()
        self.store = Store(self.settings)
        self.tracker = Tracker(self.settings)
        self.tracker.start()
        self.period_kind = tk.StringVar(value="Week")
        self.anchor = date.today()
        self._tick = 0
        self.show_requested = False
        self.cmd_queue = []
        self._snap_cache = {}
        if server_sock is not None:
            threading.Thread(target=self._listen, args=(server_sock,),
                             daemon=True).start()

        root.title(APP_NAME)
        root.geometry("1100x760")
        root.minsize(940, 640)
        try:
            icon = os.path.join(HERE, "icon.png")
            if os.path.exists(icon):
                self._icon = tk.PhotoImage(file=icon)
                root.iconphoto(True, self._icon)
        except Exception:
            pass
        self.F = "Segoe UI" if SYSTEM == "Windows" else (
            "Helvetica Neue" if SYSTEM == "Darwin" else "DejaVu Sans")
        self.theme = self.settings.data.get("theme", "light")
        self.T = THEMES[self.theme]
        self._themed_tk = []                 # plain tk widgets to recolour
        self.has_svttk = False
        try:
            import sv_ttk
            sv_ttk.set_theme(self.theme)
            self.has_svttk = True
        except Exception:
            style = ttk.Style()
            if "clam" in style.theme_names():
                style.theme_use("clam")
            style.configure("Accent.TButton", foreground="white",
                            background=self.T["accent"])
            style.map("Accent.TButton", background=[("active", "#258a4e")])
        style = ttk.Style()
        style.configure("Treeview", rowheight=28, font=(self.F, 10))
        style.configure("Treeview.Heading", font=(self.F, 10, "bold"))
        style.configure("TNotebook.Tab", padding=(14, 6), font=(self.F, 10))
        style.configure("Card.TLabelframe.Label", font=(self.F, 10, "bold"))
        root.configure(bg=self.T["bg"])
        self._build_header()

        self.nb = ttk.Notebook(root)
        self.nb.pack(fill="both", expand=True, padx=12, pady=(8, 12))
        self._build_today()
        self._build_reports()
        self._build_sessions()
        self._build_settings()
        self._build_todos()
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.refresh_slow())
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        if first_run:
            self.settings.save_config(self.tracker.cfg)
            root.after(400, self.first_run_setup)
        if "autostart_done" not in self.settings.data and SYSTEM in ("Windows", "Darwin"):
            self.settings.data["autostart_done"] = True
            self.settings.save()
            self.auto_var.set(True)
            self.toggle_autostart()
        self.mini = MiniTimer(self)
        if not self.settings.data.get("mini_timer", SYSTEM != "Darwin"):
            self.mini.win.withdraw()
        self._build_menu()
        try:
            self.purge_deleted()
        except Exception as e:
            log_error(f"purge: {e!r}")
        self.statusbar = StatusBar(self)
        self._drain_loop()
        self.refresh_fast()
        self.refresh_slow()

    def _drain_loop(self):
        self.statusbar.drain()
        while self.cmd_queue:
            cmd = self.cmd_queue.pop(0)
            try:
                self._run_command(cmd)
                snap = self.status_snapshot()
                snap["mini_visible"] = bool(self.mini.win.winfo_viewable())
                self._snap_cache = snap
            except Exception as e:
                log_error(f"command {cmd!r}: {e!r}")
        self.root.after(150, self._drain_loop)

    def show_main(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def toggle_mini(self):
        if self.mini_var.get():
            self.mini.show()
        else:
            self.mini.hide()

    def _listen(self, sock):
        """Local commands: from a second launch ('show') and from the Mac menu-bar helper."""
        while True:
            try:
                c, _ = sock.accept()
            except OSError:
                return
            try:
                c.settimeout(1.5)
                data = b""
                while not data.endswith(b"\n") and len(data) < 4096:
                    chunk = c.recv(1024)
                    if not chunk:
                        break
                    data += chunk
                cmd = data.decode("utf-8", "ignore").strip()
                if cmd == "status":
                    c.sendall(json.dumps(self._snap_cache).encode("utf-8"))
                elif cmd in ("", "show"):
                    self.show_requested = True
                else:
                    self.cmd_queue.append(cmd)
            except Exception as e:
                log_error(f"listen: {e!r}")
            finally:
                try:
                    c.close()
                except OSError:
                    pass

    def _run_command(self, cmd):
        parts = cmd.split()
        name, args = parts[0], parts[1:]
        if name == "toggle":
            self.mini.toggle()
        elif name == "stop":
            self.mini.stop()
        elif name == "mini":
            if len(args) == 2:
                self.mini.toggle_popup(float(args[0]), float(args[1]))
            else:
                self.mini.toggle_popup()
        elif name == "main":
            self.show_main()
        elif name == "tab" and args:
            self.goto_tab(int(args[0]))
        elif name == "todo" and args:
            self.toggle_todo_today(int(args[0]))
        elif name == "addtodo":
            self.goto_tab(4)
        elif name == "quit":
            self.quit_app()

    # ---------------- shared widgets ----------------
    def _tree(self, parent, cols, height=10):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(frame, columns=[c[0] for c in cols], show="headings",
                            height=height)
        for cid, text, w in cols:
            tree.heading(cid, text=text)
            tree.column(cid, width=w, anchor="w" if w > 120 else "center")
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for c, col in COLORS.items():
            tree.tag_configure(c, foreground=col if c != "Idle" else "#888")
        return tree

    def _bg(self):
        try:
            return ttk.Style().lookup("TFrame", "background") or "#f0f0f0"
        except Exception:
            return "#f0f0f0"

    def _context_menu(self, tree):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="✅ Count as PRODUCTIVE",
                         command=lambda: self.mark_selected(tree, "productive"))
        menu.add_separator()
        menu.add_command(label="Mark as Entertainment",
                         command=lambda: self.mark_selected(tree, "entertainment"))
        menu.add_command(label="Mark as Surfing",
                         command=lambda: self.mark_selected(tree, "surfing"))
        menu.add_command(label="Remove from my lists (not counted)",
                         command=lambda: self.mark_selected(tree, None))
        menu.add_separator()
        menu.add_command(label="🗑 Delete this site's history…",
                         command=lambda: self.delete_selected_history(tree))

        def popup(event):
            iid = tree.identify_row(event.y)
            if iid:
                tree.selection_set(iid)
                menu.tk_popup(event.x_root, event.y_root)
        tree.bind("<Button-3>", popup)
        if SYSTEM == "Darwin":
            tree.bind("<Button-2>", popup)
            tree.bind("<Control-Button-1>", popup)

    # ---------------- Header bar ----------------
    def _build_header(self):
        T, F = self.T, self.F
        h = self.header = tk.Frame(self.root, bg=T["header"], height=72)
        h.pack(fill="x")
        h.pack_propagate(False)
        left = tk.Frame(h, bg=T["header"])
        left.pack(side="left", padx=18)
        try:
            self._hdr_icon = tk.PhotoImage(file=os.path.join(HERE, "icon.png")).subsample(6, 6)
            tk.Label(left, image=self._hdr_icon, bg=T["header"]).pack(side="left", padx=(0, 10))
        except Exception:
            pass
        tbox = tk.Frame(left, bg=T["header"])
        tbox.pack(side="left")
        tk.Label(tbox, text="Focus Time Tracker", fg="white", bg=T["header"],
                 font=(F, 15, "bold")).pack(anchor="w")
        self.h_date = tk.Label(tbox, text="", fg="#94a3b8", bg=T["header"], font=(F, 9))
        self.h_date.pack(anchor="w")

        right = tk.Frame(h, bg=T["header"])
        right.pack(side="right", padx=18)
        self.h_btn = flat_button(right, "▶  Start focus", lambda: self.mini.toggle(),
                                 bg=T["accent"], hover="#258a4e", font=(F, 11, "bold"),
                                 padx=16, pady=8)
        self.h_btn.pack(side="right", padx=(12, 0))
        self.h_chips = {}
        for key, label in (("todo", "To-do"), ("timer", "Timer"), ("prod", "Productive today")):
            chip = tk.Frame(right, bg=T["header2"], padx=14, pady=6)
            chip.pack(side="right", padx=5)
            tk.Label(chip, text=label.upper(), fg="#94a3b8", bg=T["header2"],
                     font=(F, 7, "bold")).pack(anchor="w")
            val = tk.Label(chip, text="—", fg="white", bg=T["header2"], font=(F, 13, "bold"))
            val.pack(anchor="w")
            self.h_chips[key] = val
        self.h_chips["todo"].master.bind("<Button-1>", lambda e: self.goto_tab(4))
        self.h_chips["todo"].bind("<Button-1>", lambda e: self.goto_tab(4))

    def update_header(self):
        st = self.tracker.timer_state()
        self.h_date.config(text=datetime.now().strftime("%A, %d %B %Y  ·  %H:%M"))
        self.h_chips["prod"].config(text=fmt_hm(getattr(self, "_today_prod", 0)),
                                    fg="#86efac")
        if st["active"]:
            self.h_chips["timer"].config(text=fmt_hms(st["elapsed"]),
                                         fg="white" if st["running"] else "#94a3b8")
        else:
            self.h_chips["timer"].config(text="Off", fg="#94a3b8")
        items = self.todos.get(date.today().isoformat(), [])
        done = sum(1 for it in items if it.get("done"))
        self.h_chips["todo"].config(text=f"{done}/{len(items)}" if items else "Add")
        if st["running"]:
            self.h_btn.config(text="❚❚  Pause")
            self.h_btn.set_colors("#f59e0b", "#d97706")
        elif st["active"]:
            self.h_btn.config(text="▶  Resume")
            self.h_btn.set_colors(self.T["accent"], "#258a4e")
        else:
            self.h_btn.config(text="▶  Start focus")
            self.h_btn.set_colors(self.T["accent"], "#258a4e")

    def set_theme(self, theme):
        self.theme = theme
        self.T = THEMES[theme]
        self.settings.data["theme"] = theme
        self.settings.save()
        if self.has_svttk:
            import sv_ttk
            sv_ttk.set_theme(theme)
            style = ttk.Style()
            style.configure("Treeview", rowheight=28, font=(self.F, 10))
            style.configure("Treeview.Heading", font=(self.F, 10, "bold"))
            style.configure("TNotebook.Tab", padding=(14, 6), font=(self.F, 10))
            for tree in (self.todo_tree,):
                tree.tag_configure("done", font=(self.F, 11, "overstrike"))
        self.root.configure(bg=self.T["bg"])
        self._recolor_tk()
        self.refresh_slow()
        self.refresh_today()

    def _recolor_tk(self):
        T = self.T
        for w, kind in self._themed_tk:
            try:
                if kind == "canvas":
                    w.configure(bg=T["card"])
                elif kind == "listbox":
                    w.configure(bg=T["card"], fg=T["fg"], selectbackground=T["accent"],
                                selectforeground="white", highlightthickness=1,
                                highlightbackground=T["grid"], relief="flat", bd=0)
                elif kind == "label":
                    w.configure(bg=T["bg"])
            except tk.TclError:
                pass

    # ---------------- Today ----------------
    def _build_today(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  Today  ")
        F = self.F

        top = ttk.Frame(f)
        top.pack(fill="x")
        left = ttk.Frame(top)
        left.pack(side="left", fill="x", expand=True)
        ttk.Label(left, text="Productive time today (your list only, all computers)",
                  font=(F, 10)).pack(anchor="w")
        self.lbl_work = ttk.Label(left, text="0m", font=(F, 30, "bold"),
                                  foreground=COLORS["Productive"])
        self.lbl_work.pack(anchor="w")
        self.goal_bar = ttk.Progressbar(left, length=380, maximum=100)
        self.goal_bar.pack(anchor="w", pady=(2, 0))
        self.lbl_goal = ttk.Label(left, text="", font=(F, 9))
        self.lbl_goal.pack(anchor="w")
        self.lbl_todo_sum = ttk.Label(left, text="", font=(F, 9, "bold"),
                                      foreground="#2b3a67", cursor="hand2")
        self.lbl_todo_sum.pack(anchor="w", pady=(2, 0))
        self.lbl_todo_sum.bind("<Button-1>", lambda e: self.nb.select(4))

        stats = ttk.Frame(top)
        stats.pack(side="left", padx=20, anchor="n")
        ttk.Label(stats, text="🖱 Mouse clicks today", font=(F, 10)).grid(row=0, column=0, sticky="w")
        self.lbl_clicks = ttk.Label(stats, text="0", font=(F, 20, "bold"))
        self.lbl_clicks.grid(row=1, column=0, sticky="w", padx=(0, 24))
        ttk.Label(stats, text="⌨ Keystrokes today", font=(F, 10)).grid(row=0, column=1, sticky="w")
        self.lbl_keys = ttk.Label(stats, text="0", font=(F, 20, "bold"))
        self.lbl_keys.grid(row=1, column=1, sticky="w")
        self.lbl_input_note = ttk.Label(stats, text="", font=(F, 8), foreground="#777",
                                        wraplength=300)
        self.lbl_input_note.grid(row=2, column=0, columnspan=2, sticky="w")

        right = ttk.Frame(top)
        right.pack(side="right", anchor="n")
        ttk.Label(right, text="Right now", font=(F, 10)).pack(anchor="e")
        self.lbl_now = tk.Label(right, text="…", font=(F, 13, "bold"), fg="white",
                                bg=COLORS["Other"], padx=10, pady=4)
        self.lbl_now.pack(anchor="e")
        self.lbl_now_cat = ttk.Label(right, text="", font=(F, 9))
        self.lbl_now_cat.pack(anchor="e")
        self.btn_now_prod = ttk.Button(right, text="✅ Count this as productive",
                                       command=self.mark_current_productive,
                                       style="Accent.TButton")
        self.btn_now_prod.pack(anchor="e", pady=(3, 0))
        self.lbl_sync = ttk.Label(right, text="", font=(F, 8), foreground="#777")
        self.lbl_sync.pack(anchor="e", pady=(3, 0))

        tf = ttk.LabelFrame(style="Card.TLabelframe", master=f, text=" Focus timer ", padding=10)
        tf.pack(fill="x", pady=10)
        row = ttk.Frame(tf)
        row.pack(fill="x")
        ttk.Label(row, text="What are you working on?").pack(side="left")
        self.task_var = tk.StringVar()
        self.task_box = ttk.Combobox(row, textvariable=self.task_var, width=42)
        self.task_box.pack(side="left", padx=8)
        self.task_box.bind("<Return>", lambda e: self.on_start())
        ttk.Button(row, text="▶ Start", command=self.on_start, style="Accent.TButton").pack(side="left", padx=2)
        self.btn_pause = ttk.Button(row, text="⏸ Pause", command=self.on_pause)
        self.btn_pause.pack(side="left", padx=2)
        ttk.Button(row, text="⏹ Stop & save", command=self.on_stop).pack(side="left", padx=2)
        self.mini_var = tk.BooleanVar(value=self.settings.data.get("mini_timer",
                                                                    SYSTEM != "Darwin"))
        ttk.Checkbutton(row, text="Floating timer", variable=self.mini_var,
                        command=self.toggle_mini).pack(side="left", padx=(12, 0))
        row2 = ttk.Frame(tf)
        row2.pack(fill="x", pady=(6, 0))
        self.lbl_timer = ttk.Label(row2, text="00:00:00", font=(F, 26, "bold"))
        self.lbl_timer.pack(side="left")
        self.lbl_timer_info = ttk.Label(row2, text="", font=(F, 10))
        self.lbl_timer_info.pack(side="left", padx=16)

        mid = ttk.Frame(f)
        mid.pack(fill="both", expand=True)
        cf = ttk.LabelFrame(style="Card.TLabelframe", master=mid, text=" Time by category ", padding=8)
        cf.pack(side="left", fill="y")
        self.cat_canvas = tk.Canvas(cf, width=340, height=210, highlightthickness=0,
                                    bg=self.T["card"])
        self._themed_tk.append((self.cat_canvas, "canvas"))
        self.cat_canvas.pack()
        lf = ttk.LabelFrame(style="Card.TLabelframe", master=mid, text=" Websites & apps today — right-click to "
                            "add to your productive list ", padding=6)
        lf.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.top_tree = self._tree(lf, [("name", "Website / app", 230),
                                        ("cat", "Category", 125),
                                        ("time", "Time", 70), ("clicks", "Clicks", 60),
                                        ("keys", "Keys", 60)])
        self._context_menu(self.top_tree)

    def _draw_cat_bars(self, canvas, totals, width=340):
        canvas.delete("all")
        mx = max([totals.get(c, 0) for c in CATEGORIES] + [1])
        y = 8
        for c in CATEGORIES:
            v = totals.get(c, 0)
            canvas.create_text(4, y + 12, text=CAT_LABEL[c], anchor="w",
                               font=(self.F, 9), fill=self.T["fg"])
            bw = int((width - 210) * v / mx)
            canvas.create_rectangle(140, y + 3, width - 70, y + 21,
                                    fill=self.T["grid"], outline="")
            canvas.create_rectangle(140, y + 3, 140 + max(bw, 2), y + 21,
                                    fill=COLORS[c], outline="")
            canvas.create_text(width - 4, y + 12, text=fmt_hm(v), anchor="e",
                               font=(self.F, 10, "bold"), fill=self.T["fg"])
            y += 38

    # ---- list editing ----
    def set_list_membership(self, keyword, target):
        keyword = keyword.strip().lower()
        if not keyword:
            return
        cfg = self.settings.load_config()
        for lst in ("productive", "entertainment", "surfing", "ignored"):
            cfg[lst] = [e for e in cfg.get(lst, []) if e.lower() != keyword]
        if target:
            cfg.setdefault(target, []).insert(0, keyword)
        self.settings.save_config(cfg)
        self.tracker.cfg = cfg
        self.reapply_rules()
        self._fill_lists()
        self.refresh_slow()

    # ---- deleting history ----
    def delete_selected_history(self, tree):
        sel = tree.selection()
        if not sel:
            return
        label = tree.item(sel[0], "values")[0]
        if tree is self.top_tree:
            start = end = date.today()
            period_text = "Today only"
        else:
            start, end = period_range(self.period_kind.get(), self.anchor)
            period_text = (f"Only {start.strftime('%d %b %Y')}" if start == end else
                           f"Only {start.strftime('%d %b')} – {end.strftime('%d %b %Y')}")
        win = tk.Toplevel(self.root)
        win.title("Delete history")
        win.transient(self.root)
        win.resizable(False, False)
        win.grab_set()
        F = self.F
        ttk.Label(win, padding=(18, 16, 18, 4), font=(F, 12, "bold"),
                  text=f"Delete “{label}” from your history?").pack(anchor="w")
        ttk.Label(win, padding=(18, 0, 18, 8), wraplength=420, justify="left",
                  text="The time, clicks and keystrokes recorded for it will be removed "
                       "from reports on all your computers.").pack(anchor="w")
        scope = tk.StringVar(value="period")
        box = ttk.Frame(win, padding=(18, 0))
        box.pack(fill="x")
        ttk.Radiobutton(box, text=period_text, value="period", variable=scope).pack(anchor="w")
        ttk.Radiobutton(box, text="All time", value="all", variable=scope).pack(anchor="w")
        never = tk.BooleanVar(value=False)
        ttk.Checkbutton(box, text="Also never track this site again", variable=never
                        ).pack(anchor="w", pady=(8, 0))
        btns = ttk.Frame(win, padding=18)
        btns.pack(fill="x")

        def go():
            if scope.get() == "all":
                a, b = "0000-01-01", "9999-12-31"
            else:
                a, b = start.isoformat(), end.isoformat()
            win.destroy()
            n = self.delete_history(label, a, b, never.get())
            self.lbl_sync.config(text=f"Deleted “{label}” ({n} records on this computer)")
        ttk.Button(btns, text="Cancel", command=win.destroy).pack(side="right")
        ttk.Button(btns, text="🗑 Delete", command=go, style="Accent.TButton"
                   ).pack(side="right", padx=6)

    def delete_history(self, label, day_from, day_to, never=False):
        cfg = self.settings.load_config()
        cfg.setdefault("deleted", []).append({"label": label, "from": day_from,
                                              "to": day_to})
        if never and label.lower() not in [x.lower() for x in cfg.get("ignored", [])]:
            cfg.setdefault("ignored", []).append(label.lower())
            for lst in ("productive", "entertainment", "surfing"):
                cfg[lst] = [e for e in cfg[lst] if e.lower() != label.lower()]
        self.settings.save_config(cfg)
        self.tracker.cfg = cfg
        n = self.purge_deleted()
        self._fill_lists()
        self.refresh_slow()
        return n

    def purge_deleted(self):
        """Physically remove deleted history from this computer's own database."""
        entries = self.tracker.cfg.get("deleted", [])
        if not entries:
            return 0
        conn = db_connect()
        n = 0
        for d in entries:
            cur = conn.execute("DELETE FROM segments WHERE lower(label)=lower(?) AND "
                               "day BETWEEN ? AND ?", (d.get("label", ""),
                                                       d.get("from", "0000-01-01"),
                                                       d.get("to", "9999-12-31")))
            n += cur.rowcount
        conn.commit()
        conn.close()
        self.tracker.current = None
        threading.Thread(target=self.tracker.snapshot, daemon=True).start()
        return n

    def mark_selected(self, tree, target):
        sel = tree.selection()
        if sel:
            self.set_list_membership(tree.item(sel[0], "values")[0], target)

    def mark_current_productive(self):
        label = self.tracker.now.get("label", "")
        if label and not label.startswith("Away") and label != "Desktop":
            self.set_list_membership(label, "productive")

    def reapply_rules(self):
        cfg = self.tracker.cfg
        conn = db_connect()
        changes = []
        for sid, app, title, cat in conn.execute(
                "SELECT id, app, title, category FROM segments WHERE category!='Idle'"):
            new = categorize(app or "", title or "", cfg)
            if new != cat:
                changes.append((new, sid))
        conn.executemany("UPDATE segments SET category=? WHERE id=?", changes)
        conn.commit()
        conn.close()
        self.tracker.current = None
        threading.Thread(target=self.tracker.snapshot, daemon=True).start()
        return len(changes)

    # ---------------- Reports ----------------
    def _build_reports(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  Reports (day / week / month)  ")
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        for k in ["Day", "Week", "Month"]:
            ttk.Radiobutton(bar, text=k, value=k, variable=self.period_kind,
                            command=self.refresh_slow).pack(side="left", padx=4)
        ttk.Button(bar, text="◀", width=3,
                   command=lambda: self.move_period(-1)).pack(side="left", padx=(16, 2))
        ttk.Button(bar, text="Today", command=self.go_today).pack(side="left")
        ttk.Button(bar, text="▶", width=3,
                   command=lambda: self.move_period(1)).pack(side="left", padx=2)
        self.lbl_period = ttk.Label(bar, text="", font=(self.F, 13, "bold"))
        self.lbl_period.pack(side="left", padx=14)
        ttk.Button(bar, text="Export CSV", command=self.export_csv).pack(side="right")
        self.lbl_summary = ttk.Label(f, text="", font=(self.F, 10), justify="left")
        self.lbl_summary.pack(anchor="w", pady=(8, 4))
        self.chart = tk.Canvas(f, height=240, highlightthickness=0, bg=self.T["card"])
        self._themed_tk.append((self.chart, "canvas"))
        self.chart.pack(fill="x")
        self.chart.bind("<Configure>", lambda e: self.nb.index("current") == 1
                        and self.refresh_reports())
        low = ttk.Frame(f)
        low.pack(fill="both", expand=True, pady=(8, 0))
        a = ttk.LabelFrame(style="Card.TLabelframe", master=low, text=" Websites & apps (right-click to re-categorise) ",
                           padding=6)
        a.pack(side="left", fill="both", expand=True)
        self.rep_top = self._tree(a, [("name", "Website / app", 200),
                                      ("cat", "Category", 120), ("time", "Time", 70),
                                      ("clicks", "Clicks", 60), ("keys", "Keys", 60)],
                                  height=8)
        self._context_menu(self.rep_top)
        b = ttk.LabelFrame(style="Card.TLabelframe", master=low, text=" By computer & task ", padding=6)
        b.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.rep_dev = self._tree(b, [("name", "Computer / task", 180),
                                      ("prod", "Productive", 80),
                                      ("total", "Active", 70),
                                      ("clicks", "Clicks", 60), ("keys", "Keys", 60)],
                                  height=8)

    def move_period(self, step):
        self.anchor = shift_anchor(self.period_kind.get(), self.anchor, step)
        self.refresh_slow()

    def go_today(self):
        self.anchor = date.today()
        self.refresh_slow()

    def _draw_chart(self, kind, start, end, per_bucket, activity):
        c = self.chart
        c.delete("all")
        W = max(c.winfo_width(), 600)
        H = int(c["height"])
        if kind == "Day":
            buckets = [(f"{h:02d}", h) for h in range(24)]
        else:
            buckets = []
            for i in range((end - start).days + 1):
                d = start + timedelta(days=i)
                buckets.append((d.strftime("%a %d") if kind == "Week" else str(d.day),
                                d.isoformat()))
        stack = ["Productive", "Entertainment", "Surfing", "Other"]
        totals = [sum(per_bucket.get(k, {}).get(s, 0) for s in stack)
                  for _, k in buckets]
        mx = 3600 if kind == "Day" else max(totals + [4 * 3600])
        left, right, bottom, top = 46, 56, H - 26, 20
        plot_h = bottom - top
        bw = (W - left - right) / len(buckets)
        for i in range(5):
            yv = mx * i / 4
            y = bottom - plot_h * i / 4
            c.create_line(left, y, W - right, y, fill=self.T["grid"])
            c.create_text(left - 6, y, anchor="e", fill=self.T["muted"], font=(self.F, 8),
                          text=f"{int(yv / 60)}m" if kind == "Day" else f"{yv / 3600:.0f}h")
        pts = []
        amx = max([activity.get(k, 0) for _, k in buckets] + [1])
        for i, (lab, k) in enumerate(buckets):
            x0 = left + i * bw + bw * 0.15
            x1 = left + (i + 1) * bw - bw * 0.15
            y = bottom
            for s in stack:
                v = per_bucket.get(k, {}).get(s, 0)
                if v > 0:
                    h = plot_h * v / mx
                    c.create_rectangle(x0, y - h, x1, y, fill=COLORS[s], outline="")
                    y -= h
            if kind == "Day" or k <= date.today().isoformat():
                pts.append(((x0 + x1) / 2, bottom - plot_h * activity.get(k, 0) / amx))
            if len(buckets) <= 14 or i % 2 == 0:
                c.create_text((x0 + x1) / 2, bottom + 12, text=lab, fill=self.T["muted"],
                              font=(self.F, 8))
        if amx > 1 and len(pts) > 1:
            c.create_line(*[v for p in pts for v in p], fill=self.T["line"], width=2)
            c.create_text(W - right + 6, top, anchor="nw", fill=self.T["line"],
                          font=(self.F, 8), text=f"{fmt_n(amx)}\nclicks+\nkeys")
        lx = left
        for s in stack:
            c.create_rectangle(lx, 4, lx + 10, 14, fill=COLORS[s], outline="")
            c.create_text(lx + 14, 9, text=CAT_LABEL[s], anchor="w", font=(self.F, 8), fill=self.T["fg"])
            lx += 130
        c.create_line(lx, 9, lx + 14, 9, fill=self.T["line"], width=2)
        c.create_text(lx + 18, 9, text="Clicks + keystrokes", anchor="w",
                      font=(self.F, 8), fill=self.T["fg"])

    def refresh_reports(self):
        kind = self.period_kind.get()
        start, end = period_range(kind, self.anchor)
        s, e = start.isoformat(), end.isoformat()
        self.lbl_period.config(text=start.strftime("%A, %d %B %Y") if kind == "Day"
                               else f"{start.strftime('%d %b')} – {end.strftime('%d %b %Y')}"
                               if kind == "Week" else start.strftime("%B %Y"))
        cfg = self.tracker.cfg
        rows = self.store.rows(s, e, cfg)
        totals, per_day, act_day = {}, {}, {}
        clicks = keys = pclicks = pkeys = 0
        for dev, day, task, label, cat, sec, cl, ky in rows:
            totals[cat] = totals.get(cat, 0) + sec
            d = per_day.setdefault(day, {})
            d[cat] = d.get(cat, 0) + sec
            act_day[day] = act_day.get(day, 0) + cl + ky
            clicks += cl
            keys += ky
            if cat == "Productive":
                pclicks += cl
                pkeys += ky
        if kind == "Day":
            per_bucket, activity = {}, {}
            for st, en, cat, cl, ky in self.store.day_segments(s, cfg):
                hr0 = datetime.fromtimestamp(st).hour
                activity[hr0] = activity.get(hr0, 0) + cl + ky
                t = st
                while t < en:
                    dt = datetime.fromtimestamp(t)
                    nxt = (dt.replace(minute=0, second=0, microsecond=0)
                           + timedelta(hours=1)).timestamp()
                    chunk = min(en, nxt) - t
                    b = per_bucket.setdefault(dt.hour, {})
                    b[cat] = b.get(cat, 0) + chunk
                    t += chunk
        else:
            per_bucket, activity = per_day, act_day
        self._draw_chart(kind, start, end, per_bucket, activity)

        active = sum(v for k, v in totals.items() if k != "Idle")
        prod = totals.get("Productive", 0)
        goal = float(cfg.get("daily_goal_hours", 6)) * 3600
        lines = [f"Productive: {fmt_hm(prod)}   ·   Entertainment: "
                 f"{fmt_hm(totals.get('Entertainment', 0))}   ·   Surfing: "
                 f"{fmt_hm(totals.get('Surfing', 0))}   ·   Other (not counted): "
                 f"{fmt_hm(totals.get('Other', 0))}   ·   Away: "
                 f"{fmt_hm(totals.get('Idle', 0))}",
                 f"Productivity: {100 * prod / active if active else 0:.0f}% of active "
                 f"computer time was on your productive list"]
        if kind != "Day":
            active_days = [d for d in per_day.values()
                           if sum(v for k, v in d.items() if k != "Idle") > 300]
            if active_days:
                hit = sum(1 for d in active_days if d.get("Productive", 0) >= goal)
                best = max(per_day.items(), key=lambda x: x[1].get("Productive", 0))
                lines.append(f"Average productive time per active day: "
                             f"{fmt_hm(prod / len(active_days))}   ·   Days that hit "
                             f"your {goal / 3600:g}h goal: {hit}/{len(active_days)}   ·   "
                             f"Best day: {date.fromisoformat(best[0]).strftime('%a %d %b')}"
                             f" ({fmt_hm(best[1].get('Productive', 0))})")
        pace = (pkeys / (prod / 60)) if prod > 60 else 0
        lines.append(f"Mouse clicks: {fmt_n(clicks)} ({fmt_n(pclicks)} while productive)"
                     f"   ·   Keystrokes: {fmt_n(keys)} ({fmt_n(pkeys)} while productive)"
                     f"   ·   Typing pace in productive time: {pace:.0f} keys/min")
        ses = self.store.query("SELECT COUNT(*), SUM(elapsed), SUM(focused) FROM sessions "
                               "WHERE day BETWEEN ? AND ?", (s, e))
        n = sum(r[0] or 0 for r in ses)
        if n:
            el = sum(r[1] or 0 for r in ses)
            fo = sum(r[2] or 0 for r in ses)
            lines.append(f"Focus sessions: {n}  ·  {fmt_hm(el)} on the timer  ·  "
                         f"{100 * fo / el if el else 0:.0f}% of it on productive apps")
        self.lbl_summary.config(text="\n".join(lines))

        self._fill_top(self.rep_top, [(r[3], r[4], r[5], r[6], r[7]) for r in rows
                                      if r[4] != "Idle"], 60)
        t = self.rep_dev
        t.delete(*t.get_children())
        for idx, prefix in ((0, "💻 "), (2, "   ⏱ ")):
            agg = {}
            for r in rows:
                if r[4] == "Idle" or (idx == 2 and not r[2]):
                    continue
                a = agg.setdefault(r[idx], [0, 0, 0, 0])
                a[1] += r[5]
                a[2] += r[6]
                a[3] += r[7]
                if r[4] == "Productive":
                    a[0] += r[5]
            for name, (p, tot, cl, ky) in sorted(agg.items(), key=lambda x: -x[1][1])[:30]:
                t.insert("", "end", values=(prefix + name, fmt_hm(p), fmt_hm(tot),
                                            fmt_n(cl), fmt_n(ky)))

    def _fill_top(self, tree, rows, limit):
        agg = {}
        for label, cat, sec, cl, ky in rows:
            a = agg.setdefault((label, cat), [0, 0, 0])
            a[0] += sec
            a[1] += cl or 0
            a[2] += ky or 0
        tree.delete(*tree.get_children())
        for (label, cat), (sec, cl, ky) in sorted(agg.items(), key=lambda x: -x[1][0])[:limit]:
            if sec >= 30:
                tree.insert("", "end", values=(label, CAT_LABEL[cat], fmt_hm(sec),
                                               fmt_n(cl), fmt_n(ky)), tags=(cat,))

    # ---------------- Sessions ----------------
    def _build_sessions(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  Focus sessions  ")
        ttk.Label(f, text="Every task you timed (last 60 days, all computers)",
                  font=(self.F, 11, "bold")).pack(anchor="w", pady=(0, 6))
        self.ses_tree = self._tree(f, [("day", "Date", 90), ("task", "Task", 260),
                                       ("start", "Started", 65), ("dur", "Duration", 75),
                                       ("focus", "Productive", 80),
                                       ("dis", "Elsewhere", 80), ("pct", "Focus %", 65),
                                       ("clicks", "Clicks", 60), ("keys", "Keys", 60),
                                       ("dev", "Computer", 110)], height=20)

    def refresh_sessions(self):
        since = (date.today() - timedelta(days=60)).isoformat()
        rows = self.store.query("SELECT day, task, start, elapsed, focused, distracted, "
                                "device, clicks, keys FROM sessions WHERE day>=?", (since,))
        rows.sort(key=lambda r: -r[2])
        t = self.ses_tree
        t.delete(*t.get_children())
        names = []
        for day, task, st, el, fo, di, dev, cl, ky in rows:
            if task not in names:
                names.append(task)
            r = fo / el if el else 0
            tag = "Productive" if r >= 0.75 else ("Surfing" if r >= 0.5 else "Entertainment")
            t.insert("", "end", tags=(tag,), values=(
                day, task, datetime.fromtimestamp(st).strftime("%H:%M"), fmt_hm(el),
                fmt_hm(fo), fmt_hm(di), f"{100 * r:.0f}%", fmt_n(cl), fmt_n(ky), dev))
        self.task_box["values"] = names[:40]


    # ---------------- To-do ----------------
    def _load_todos(self):
        data = load_json(self.settings.todos_path, {})
        return data if isinstance(data, dict) else {}

    def _save_todos(self):
        clean = {d: items for d, items in self.todos.items() if items}
        save_json(self.settings.todos_path, clean)

    def _build_todos(self):
        self.todos = self._load_todos()
        self.todo_day = date.today()
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  ✅ To-do  ")
        F = self.F
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        ttk.Button(bar, text="◀", width=3,
                   command=lambda: self.move_todo_day(-1)).pack(side="left")
        ttk.Button(bar, text="Today", command=lambda: self.move_todo_day(0)
                   ).pack(side="left", padx=2)
        ttk.Button(bar, text="▶ Next day", command=lambda: self.move_todo_day(1)
                   ).pack(side="left")
        self.lbl_todo_day = ttk.Label(bar, text="", font=(F, 14, "bold"))
        self.lbl_todo_day.pack(side="left", padx=14)
        self.lbl_todo_prog = ttk.Label(bar, text="", font=(F, 10))
        self.lbl_todo_prog.pack(side="right")

        add = ttk.Frame(f)
        add.pack(fill="x", pady=(10, 6))
        self.todo_var = tk.StringVar()
        ent = ttk.Entry(add, textvariable=self.todo_var, font=(F, 11))
        ent.pack(side="left", fill="x", expand=True)
        ent.bind("<Return>", lambda e: self.add_todo())
        ttk.Button(add, text="＋ Add task", command=self.add_todo, style="Accent.TButton").pack(side="left", padx=4)

        frame = ttk.Frame(f)
        frame.pack(fill="both", expand=True)
        self.todo_tree = ttk.Treeview(frame, columns=("chk", "task", "when"),
                                      show="headings", height=14)
        self.todo_tree.heading("chk", text="Done")
        self.todo_tree.heading("task", text="Task  (click ☐ to tick off · double-click "
                                            "to start the timer on it)")
        self.todo_tree.heading("when", text="Finished at")
        self.todo_tree.column("chk", width=60, anchor="center", stretch=False)
        self.todo_tree.column("task", width=700, anchor="w")
        self.todo_tree.column("when", width=110, anchor="center", stretch=False)
        sb = ttk.Scrollbar(frame, orient="vertical", command=self.todo_tree.yview)
        self.todo_tree.configure(yscrollcommand=sb.set)
        self.todo_tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.todo_tree.tag_configure("done", foreground="#9aa0a6",
                                     font=(F, 11, "overstrike"))
        self.todo_tree.tag_configure("open", font=(F, 11))
        ttk.Style().configure("Treeview", rowheight=26)
        self.todo_tree.bind("<Button-1>", self._todo_click)
        self.todo_tree.bind("<Double-Button-1>", lambda e: self.todo_start_timer())
        self.todo_tree.bind("<space>", lambda e: self.toggle_todo())
        self.todo_tree.bind("<Delete>", lambda e: self.delete_todo())
        self.todo_tree.bind("<BackSpace>", lambda e: self.delete_todo())

        btns = ttk.Frame(f)
        btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="✓ Done / undo", command=self.toggle_todo).pack(side="left")
        ttk.Button(btns, text="⏱ Start timer on this task",
                   command=self.todo_start_timer).pack(side="left", padx=4)
        ttk.Button(btns, text="↑", width=3, command=lambda: self.move_todo(-1)
                   ).pack(side="left")
        ttk.Button(btns, text="↓", width=3, command=lambda: self.move_todo(1)
                   ).pack(side="left", padx=(2, 4))
        ttk.Button(btns, text="🗑 Delete", command=self.delete_todo).pack(side="left")
        ttk.Button(btns, text="Move unfinished to next day →",
                   command=self.carry_over).pack(side="right")
        self.refresh_todos()

    def _todo_items(self, d=None):
        return self.todos.setdefault((d or self.todo_day).isoformat(), [])

    def move_todo_day(self, step):
        self.todo_day = date.today() if step == 0 else self.todo_day + timedelta(days=step)
        self.refresh_todos(reload=True)

    def refresh_todos(self, reload=False):
        if reload:
            self.todos = self._load_todos()
        d = self.todo_day
        rel = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get((d - date.today()).days, "")
        self.lbl_todo_day.config(text=d.strftime("%A, %d %B %Y") + (f"  ·  {rel}" if rel else ""))
        t = self.todo_tree
        sel = t.selection()
        t.delete(*t.get_children())
        items = self._todo_items()
        for i, it in enumerate(items):
            when = (datetime.fromtimestamp(it["done_at"]).strftime("%H:%M")
                    if it.get("done") and it.get("done_at") else "")
            t.insert("", "end", iid=str(i), tags=("done" if it.get("done") else "open",),
                     values=("☑" if it.get("done") else "☐", it["text"], when))
        if sel and sel[0] in t.get_children():
            t.selection_set(sel[0])
        n = len(items)
        done = sum(1 for it in items if it.get("done"))
        self.lbl_todo_prog.config(text=f"{done} of {n} done" + (" 🎉" if n and done == n else ""))
        self.update_todo_summary()

    def update_todo_summary(self):
        items = self.todos.get(date.today().isoformat(), [])
        if items:
            done = sum(1 for it in items if it.get("done"))
            nxt = next((it["text"] for it in items if not it.get("done")), None)
            txt = f"✅ To-do today: {done}/{len(items)} done"
            if nxt:
                txt += f"  ·  Next: {nxt[:50]}"
        else:
            txt = "✅ No to-dos for today yet — click to add"
        self.lbl_todo_sum.config(text=txt)

    def add_todo(self):
        text = self.todo_var.get().strip()
        if not text:
            return
        self.todos = self._load_todos()          # pick up the other laptop's edits
        self._todo_items().append({"text": text, "done": False,
                                   "created": time.time()})
        self._save_todos()
        self.todo_var.set("")
        self.refresh_todos()

    def _selected_todo(self):
        sel = self.todo_tree.selection()
        return int(sel[0]) if sel else None

    def _todo_click(self, event):
        row = self.todo_tree.identify_row(event.y)
        col = self.todo_tree.identify_column(event.x)
        if row and col == "#1":
            self.todo_tree.selection_set(row)
            self.toggle_todo()
            return "break"

    def toggle_todo(self):
        i = self._selected_todo()
        items = self._todo_items()
        if i is None or i >= len(items):
            return
        it = items[i]
        it["done"] = not it.get("done")
        it["done_at"] = time.time() if it["done"] else None
        self._save_todos()
        self.refresh_todos()

    def delete_todo(self):
        i = self._selected_todo()
        items = self._todo_items()
        if i is None or i >= len(items):
            return
        items.pop(i)
        self._save_todos()
        self.refresh_todos()

    def move_todo(self, step):
        i = self._selected_todo()
        items = self._todo_items()
        if i is None:
            return
        j = i + step
        if 0 <= j < len(items):
            items[i], items[j] = items[j], items[i]
            self._save_todos()
            self.refresh_todos()
            self.todo_tree.selection_set(str(j))

    def carry_over(self):
        items = self._todo_items()
        left = [it for it in items if not it.get("done")]
        if not left:
            messagebox.showinfo(APP_NAME, "Nothing unfinished — well done!")
            return
        nxt = self.todo_day + timedelta(days=1)
        target = self._todo_items(nxt)
        existing = {it["text"] for it in target}
        for it in left:
            if it["text"] not in existing:
                target.append({"text": it["text"], "done": False, "created": time.time(),
                               "carried_from": self.todo_day.isoformat()})
        self.todos[self.todo_day.isoformat()] = [it for it in items if it.get("done")]
        self._save_todos()
        self.todo_day = nxt
        self.refresh_todos()

    def todo_start_timer(self):
        i = self._selected_todo()
        items = self._todo_items()
        if i is None or i >= len(items):
            return
        task = items[i]["text"]
        st = self.tracker.timer_state()
        if st["active"] and st["task"] != task:
            if not messagebox.askyesno(APP_NAME, f"Stop and save “{st['task']}” and "
                                                 f"start “{task}”?"):
                return
            self.tracker.stop_timer()
        self.task_var.set(task)
        self.tracker.start_timer(task)
        if getattr(self, "mini", None) is not None:
            self.mini.show()
            self.mini.update()

    # ---------------- Settings ----------------
    def _build_settings(self):
        outer = ttk.Frame(self.nb, padding=10)
        self.nb.add(outer, text="  My lists & settings  ")
        F = self.F

        lf = ttk.LabelFrame(style="Card.TLabelframe", master=outer, text=" What counts as productive — ONLY these ",
                            padding=10)
        lf.pack(fill="both", expand=True)
        ttk.Label(lf, wraplength=1000, justify="left", font=(F, 9), text=(
            "A word matches if it appears in the app name or the page/window title "
            "(e.g. 'overleaf', 'gmail', 'winword'). Use '+' when both words must appear: "
            "'youtube + lecture' counts only YouTube videos with 'lecture' in the title. "
            "Easiest way: right-click any row on the Today or Reports tab.")).pack(anchor="w")
        cols = ttk.Frame(lf)
        cols.pack(fill="both", expand=True, pady=(6, 0))
        self.list_boxes = {}
        for key, title, color in (("productive", "✅ Productive (counted)", COLORS["Productive"]),
                                  ("entertainment", "Entertainment", COLORS["Entertainment"]),
                                  ("surfing", "Surfing", COLORS["Surfing"]),
                                  ("ignored", "🚫 Not tracked", "#6b7280")):
            col = ttk.Frame(cols)
            col.pack(side="left", fill="both", expand=True, padx=4)
            hl = tk.Label(col, text=title, fg=color, font=(F, 10, "bold"), bg=self.T["bg"])
            hl.pack(anchor="w")
            self._themed_tk.append((hl, "label"))
            box = tk.Listbox(col, height=9, activestyle="none", exportselection=False,
                             font=(F, 10))
            self._themed_tk.append((box, "listbox"))
            box.pack(fill="both", expand=True)
            r = ttk.Frame(col)
            r.pack(fill="x", pady=(4, 0))
            var = tk.StringVar()
            ent = ttk.Entry(r, textvariable=var)
            ent.pack(side="left", fill="x", expand=True)
            add = (lambda k=key, v=var: (self.set_list_membership(v.get(), k), v.set("")))
            ent.bind("<Return>", lambda e, a=add: a())
            ttk.Button(r, text="Add", width=5, command=add).pack(side="left", padx=2)
            ttk.Button(r, text="Remove", width=7,
                       command=lambda b=box: self._remove_from(b)).pack(side="left")
            self.list_boxes[key] = box
        ttk.Label(lf, font=(F, 9), foreground="#666", text=(
            "Anything not on these lists = 'Other (not counted)'. Browser pages not on a "
            "list = Surfing.")).pack(anchor="w", pady=(4, 0))

        bottom = ttk.Frame(outer)
        bottom.pack(fill="x", pady=(8, 0))
        sf = ttk.LabelFrame(style="Card.TLabelframe", master=bottom, text=" Combine your computers ", padding=10)
        sf.pack(side="left", fill="both")
        ttk.Label(sf, wraplength=480, justify="left", font=(F, 9), text=(
            "Choose the SAME Google Drive / OneDrive / Dropbox folder on your Windows "
            "laptop and your Mac. Each saves its data there and reports add them up. "
            "Your productive list is shared too.")).pack(anchor="w")
        r = ttk.Frame(sf)
        r.pack(fill="x", pady=(6, 0))
        self.sync_var = tk.StringVar(value=self.settings.data.get("sync_folder", ""))
        ttk.Entry(r, textvariable=self.sync_var, width=46).pack(side="left")
        ttk.Button(r, text="Choose…", command=self.choose_sync).pack(side="left", padx=4)
        ttk.Button(r, text="Sync now", command=self.sync_now).pack(side="left")
        r2 = ttk.Frame(sf)
        r2.pack(fill="x", pady=(6, 0))
        ttk.Label(r2, text="This computer:").pack(side="left")
        self.dev_var = tk.StringVar(value=self.settings.device)
        ttk.Entry(r2, textvariable=self.dev_var, width=20).pack(side="left", padx=4)
        ttk.Button(r2, text="Rename", command=self.save_device).pack(side="left")
        self.lbl_devices = ttk.Label(sf, text="", foreground="#555", font=(F, 9))
        self.lbl_devices.pack(anchor="w", pady=(4, 0))

        gf = ttk.LabelFrame(style="Card.TLabelframe", master=bottom, text=" Goals & behaviour ", padding=10)
        gf.pack(side="left", fill="both", expand=True, padx=(10, 0))
        cfg = self.tracker.cfg
        self.goal_var = tk.DoubleVar(value=cfg.get("daily_goal_hours", 6))
        self.idle_var = tk.DoubleVar(value=cfg.get("idle_minutes", 2))
        self.alert_var = tk.DoubleVar(value=cfg.get("distraction_alert_minutes", 5))
        for i, (text, var, lo, hi) in enumerate([
                ("Daily goal (hours)", self.goal_var, 1, 14),
                ("Away after idle (min)", self.idle_var, 1, 30),
                ("Distraction nudge (min, 0 = off)", self.alert_var, 0, 60)]):
            ttk.Label(gf, text=text).grid(row=i, column=0, sticky="w", pady=2)
            ttk.Spinbox(gf, from_=lo, to=hi, increment=0.5, textvariable=var,
                        width=6).grid(row=i, column=1, padx=6)
        ttk.Button(gf, text="Save", command=self.save_goals).grid(row=3, column=0,
                                                                  sticky="w", pady=4)
        self.auto_var = tk.BooleanVar(value=self._autostart_exists())
        if SYSTEM in ("Windows", "Darwin"):
            ttk.Checkbutton(gf, text="Start automatically when I log in",
                            variable=self.auto_var,
                            command=self.toggle_autostart).grid(row=4, column=0,
                                                                columnspan=2, sticky="w")
        b = ttk.Frame(gf)
        b.grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Button(b, text="Export CSV", command=self.export_csv).pack(side="left")
        ttk.Button(b, text="Data folder", command=lambda: open_path(
            self.settings.sync_folder or LOCAL_DIR)).pack(side="left", padx=4)
        ttk.Label(gf, text=f"Version {VERSION}", foreground="#999",
                  font=(F, 8)).grid(row=6, column=0, sticky="w", pady=(6, 0))
        self._fill_lists()

    def _remove_from(self, box):
        sel = box.curselection()
        if sel:
            self.set_list_membership(box.get(sel[0]), None)

    def _fill_lists(self):
        cfg = self.tracker.cfg
        for key, box in self.list_boxes.items():
            box.delete(0, "end")
            for e in cfg.get(key, []):
                box.insert("end", e)
        self.lbl_devices.config(text="Computers in reports: " +
                                ", ".join(self.store.devices()))

    def first_run_setup(self):
        win = tk.Toplevel(self.root)
        win.title("Welcome — choose what counts as productive")
        win.transient(self.root)
        win.grab_set()
        F = self.F
        ttk.Label(win, padding=(16, 14, 16, 4), font=(F, 13, "bold"),
                  text="Which apps and websites are productive for you?").pack(anchor="w")
        ttk.Label(win, padding=(16, 0, 16, 8), wraplength=640, justify="left", text=(
            "Only what you choose here (or add later) will count as productive time. "
            "Everything else is tracked but NOT counted. Nothing is ticked for you.")
                  ).pack(anchor="w")
        grid = ttk.Frame(win, padding=(16, 0))
        grid.pack(fill="x")
        vars_ = []
        for i, (label, kws) in enumerate(SUGGESTIONS):
            v = tk.BooleanVar(value=False)
            ttk.Checkbutton(grid, text=label, variable=v).grid(
                row=i // 3, column=i % 3, sticky="w", padx=6, pady=1)
            vars_.append((v, kws))
        ttk.Label(win, padding=(16, 10, 16, 2),
                  text="Add your own (comma separated), e.g.  canvas, kmf, my-uni-portal:"
                  ).pack(anchor="w")
        own = tk.StringVar()
        ttk.Entry(win, textvariable=own, width=80).pack(anchor="w", padx=16)
        sync = tk.StringVar()
        sr = ttk.Frame(win, padding=(16, 12, 16, 0))
        sr.pack(fill="x")
        ttk.Label(sr, text="Optional — sync folder in Google Drive (same on both laptops):"
                  ).pack(anchor="w")
        se = ttk.Frame(sr)
        se.pack(fill="x")
        ttk.Entry(se, textvariable=sync, width=64).pack(side="left")
        ttk.Button(se, text="Choose…", command=lambda: sync.set(
            filedialog.askdirectory(parent=win) or sync.get())).pack(side="left", padx=4)

        def done():
            folder = sync.get().strip()
            if folder and os.path.isdir(folder):
                self.sync_var.set(folder)
                self.sync_now(keep_remote_config=True)
            cfg = self.settings.load_config()
            chosen = [k for v, kws in vars_ if v.get() for k in kws]
            chosen += [x.strip().lower() for x in own.get().split(",") if x.strip()]
            for k in chosen:
                if k not in cfg["productive"]:
                    cfg["productive"].append(k)
                for other in ("entertainment", "surfing"):
                    cfg[other] = [e for e in cfg[other] if e != k]
            self.settings.save_config(cfg)
            self.tracker.cfg = cfg
            self.reapply_rules()
            self._fill_lists()
            self.refresh_slow()
            win.destroy()
            if SYSTEM == "Darwin":
                messagebox.showinfo(APP_NAME, MAC_PERMISSION_TEXT)
        ttk.Button(win, text="Save & start tracking", command=done, style="Accent.TButton").pack(pady=14)

    def choose_sync(self):
        d = filedialog.askdirectory(title="Choose a folder in Google Drive / OneDrive / Dropbox")
        if d:
            self.sync_var.set(d)
            self.sync_now(keep_remote_config=True)

    def sync_now(self, keep_remote_config=True):
        folder = self.sync_var.get().strip()
        if folder and not os.path.isdir(folder):
            messagebox.showerror(APP_NAME, "That folder doesn't exist.")
            return
        mine = self.tracker.cfg
        self.settings.data["sync_folder"] = folder
        self.settings.save()
        if folder:
            if self.settings.config_exists() and keep_remote_config:
                remote = self.settings.load_config()   # merge lists from both laptops
                for k in ("productive", "entertainment", "surfing", "ignored", "deleted"):
                    for e in mine.get(k, []):
                        if e not in remote.setdefault(k, []):
                            remote[k].append(e)
                self.settings.save_config(remote)
            else:
                self.settings.save_config(mine)
        self.tracker.cfg = self.settings.load_config()
        self.reapply_rules()
        self.tracker.snapshot()
        self._fill_lists()
        self.refresh_slow()
        self.lbl_sync.config(text=self.tracker.sync_status)

    def save_device(self):
        name = re.sub(r"[^A-Za-z0-9_-]", "_", self.dev_var.get().strip())
        if not name:
            return
        old = self.settings.device
        self.settings.data["device"] = name
        self.settings.save()
        conn = db_connect()
        conn.execute("UPDATE segments SET device=?", (name,))
        conn.execute("UPDATE sessions SET device=?", (name,))
        conn.commit()
        conn.close()
        if self.settings.sync_folder:
            stale = os.path.join(self.settings.sync_folder, f"device_{old}.db")
            if old != name and os.path.exists(stale):
                try:
                    os.remove(stale)
                except OSError:
                    pass
        self.dev_var.set(name)
        self.tracker.snapshot()
        self._fill_lists()

    def save_goals(self):
        cfg = self.settings.load_config()
        cfg["daily_goal_hours"] = float(self.goal_var.get())
        cfg["idle_minutes"] = float(self.idle_var.get())
        cfg["distraction_alert_minutes"] = float(self.alert_var.get())
        self.settings.save_config(cfg)
        self.tracker.cfg = cfg
        self.refresh_slow()

    # ---- auto-start ----
    def _autostart_target(self):
        if SYSTEM == "Windows":
            return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows",
                                "Start Menu", "Programs", "Startup",
                                "FocusTimeTracker.vbs")
        return os.path.expanduser("~/Library/LaunchAgents/com.focustimetracker.plist")

    def _autostart_exists(self):
        return SYSTEM in ("Windows", "Darwin") and os.path.exists(self._autostart_target())

    def _launch_cmd(self):
        bundle = os.environ.get("FTT_APP_BUNDLE")
        if SYSTEM == "Darwin" and getattr(sys, "frozen", False) and \
                ".app/Contents/MacOS" in sys.executable:
            bundle = sys.executable.split(".app/Contents/MacOS")[0] + ".app"
        if SYSTEM == "Darwin" and bundle and os.path.isdir(bundle):
            return ["/usr/bin/open", "-a", bundle]
        if getattr(sys, "frozen", False):
            return [sys.executable]
        exe = sys.executable
        if SYSTEM == "Windows":
            w = os.path.join(os.path.dirname(exe), "pythonw.exe")
            exe = w if os.path.exists(w) else exe
        return [exe, os.path.abspath(__file__)]

    def toggle_autostart(self):
        target = self._autostart_target()
        try:
            if not self.auto_var.get():
                if os.path.exists(target):
                    os.remove(target)
                return
            cmd = self._launch_cmd()
            os.makedirs(os.path.dirname(target), exist_ok=True)
            if SYSTEM == "Windows":
                line = " ".join(f'""{c}""' for c in cmd)
                with open(target, "w", encoding="utf-8") as f:
                    f.write(f'CreateObject("WScript.Shell").Run "{line}", 0, False\n')
            else:
                args = "".join(f"<string>{c}</string>" for c in cmd)
                with open(target, "w", encoding="utf-8") as f:
                    f.write('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist '
                            'PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/'
                            'DTDs/PropertyList-1.0.dtd">\n<plist version="1.0"><dict>'
                            '<key>Label</key><string>com.focustimetracker</string>'
                            f'<key>ProgramArguments</key><array>{args}</array>'
                            '<key>RunAtLoad</key><true/></dict></plist>\n')
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Could not change auto-start:\n{e}")

    # ---------------- Timer ----------------
    def on_start(self):
        task = self.task_var.get().strip()
        if not task:
            messagebox.showinfo(APP_NAME, "Type what you're working on first.")
            return
        self.tracker.start_timer(task)
        self.refresh_fast(reschedule=False)

    def on_pause(self):
        st = self.tracker.timer_state()
        if st["running"]:
            self.tracker.pause_timer()
        elif st["active"]:
            self.tracker.start_timer(st["task"])
        self.refresh_fast(reschedule=False)

    def on_stop(self):
        row = self.tracker.stop_timer()
        if row:
            el, fo = row[5], row[6]
            messagebox.showinfo(APP_NAME, (
                f"Saved “{row[2]}”\n\nTime: {fmt_hm(el)}\nOn productive apps: {fmt_hm(fo)}"
                f" ({100 * fo / el if el else 0:.0f}%)\nElsewhere: {fmt_hm(row[7])}\n"
                f"Clicks: {fmt_n(row[9])}   Keystrokes: {fmt_n(row[10])}"))
            threading.Thread(target=self.tracker.snapshot, daemon=True).start()
        self.refresh_fast(reschedule=False)
        self.refresh_slow()

    def show_alert(self, label, task):
        win = tk.Toplevel(self.root)
        win.title("Back to focus?")
        win.attributes("-topmost", True)
        win.resizable(False, False)
        ttk.Label(win, padding=16, font=(self.F, 11), wraplength=360,
                  text=f"You've been on {label} for a while during your focus timer "
                       f"for “{task}”.").pack()
        b = ttk.Frame(win, padding=(16, 0, 16, 16))
        b.pack()
        ttk.Button(b, text="Back to work 💪", command=win.destroy).pack(side="left", padx=4)
        ttk.Button(b, text="Pause timer", command=lambda: (
            self.tracker.pause_timer(), win.destroy())).pack(side="left", padx=4)
        self.root.bell()
        win.after(60000, lambda: win.winfo_exists() and win.destroy())

    # ---------------- Refresh ----------------
    def refresh_fast(self, reschedule=True):
        try:
            tr = self.tracker
            now = tr.now
            self.lbl_now.config(text=now["label"][:40],
                                bg=COLORS.get(now["category"], COLORS["Other"]))
            hint = CAT_LABEL.get(now["category"], now["category"])
            if tr.probe.error and not now["app"]:
                hint = "Can't see windows — " + (
                    "allow Accessibility for Focus Time Tracker in System Settings"
                    if SYSTEM == "Darwin" else tr.probe.error[:60])
            self.lbl_now_cat.config(text=hint)
            if now["category"] in ("Productive", "Idle") or now["label"] == "Desktop":
                self.btn_now_prod.state(["disabled"])
            else:
                self.btn_now_prod.state(["!disabled"])
            st = tr.timer_state()
            self.lbl_timer.config(text=fmt_hms(st["elapsed"]),
                                  foreground=COLORS["Productive"] if st["running"] else "#888")
            if st["active"]:
                self.lbl_timer_info.config(text=(
                    f"“{st['task']}” ({'running' if st['running'] else 'paused'})\n"
                    f"Productive {fmt_hm(st['focused'])} · Elsewhere "
                    f"{fmt_hm(st['distracted'])} · Away {fmt_hm(st['away'])} · "
                    f"🖱 {fmt_n(st['clicks'])} · ⌨ {fmt_n(st['keys'])}"))
                self.btn_pause.config(text="⏸ Pause" if st["running"] else "▶ Resume")
            else:
                self.lbl_timer_info.config(text="Optional. Productive time is counted "
                                                "automatically even without the timer.")
                self.btn_pause.config(text="⏸ Pause")
            if tr.pending_alert:
                label, task = tr.pending_alert
                tr.pending_alert = None
                self.show_alert(label, task)
            if getattr(self, "mini", None) is not None:
                self.mini.update()
            if getattr(self, "statusbar", None) is not None:
                self.statusbar.update()
            try:
                snap = self.status_snapshot()
                snap["mini_visible"] = bool(self.mini.win.winfo_viewable())
                self._snap_cache = snap
            except Exception:
                pass
            self.update_header()
            if self.show_requested:
                self.show_requested = False
                self.root.deiconify()
                self.root.lift()
                self.root.focus_force()
            self._tick += 1
            if self._tick % 5 == 1:
                self.refresh_today()
            if self._tick % 30 == 0:
                self.todos = self._load_todos()
                self.update_todo_summary()
                if self.nb.index("current") == 4:
                    self.refresh_todos()
            if self._tick % 60 == 0 and self.nb.index("current") in (1, 2):
                self.refresh_slow()
        except tk.TclError:
            return
        if reschedule:
            self.root.after(1000, self.refresh_fast)

    def refresh_today(self):
        today = date.today().isoformat()
        totals = {}
        clicks = keys = 0
        rows = self.store.rows(today, today, self.tracker.cfg)
        for r in rows:
            totals[r[4]] = totals.get(r[4], 0) + r[5]
            clicks += r[6]
            keys += r[7]
        prod = totals.get("Productive", 0)
        self._today_prod = prod
        goal = float(self.tracker.cfg.get("daily_goal_hours", 6)) * 3600
        active = sum(v for k, v in totals.items() if k != "Idle")
        self.lbl_work.config(text=fmt_hm(prod))
        self.goal_bar["value"] = min(100, 100 * prod / goal) if goal else 0
        self.lbl_goal.config(text=f"{100 * prod / goal if goal else 0:.0f}% of your "
                                  f"{goal / 3600:g}h goal  ·  "
                                  f"{100 * prod / active if active else 0:.0f}% of active "
                                  f"time was productive")
        self.lbl_clicks.config(text=fmt_n(clicks))
        self.lbl_keys.config(text=fmt_n(keys))
        inp = self.tracker.inputs
        note = "Counts only — which keys you press is never recorded."
        if inp.note:
            note = inp.note
        elif SYSTEM == "Darwin" and keys == 0 and active > 300:
            note = ("Keystrokes stay 0? Allow Input Monitoring for Focus Time Tracker "
                    "in System Settings › Privacy & Security.")
        self.lbl_input_note.config(text=note)
        self._draw_cat_bars(self.cat_canvas, totals)
        self._fill_top(self.top_tree, [(r[3], r[4], r[5], r[6], r[7]) for r in rows
                                       if r[4] != "Idle"], 60)
        if not self.tracker.cfg.get("productive"):
            self.lbl_goal.config(text="Your productive list is empty — right-click a row "
                                      "below or use ‘Count this as productive’.")
        self.lbl_sync.config(text=self.tracker.sync_status)

    def refresh_slow(self):
        try:
            idx = self.nb.index("current")
        except tk.TclError:
            return
        if idx == 0:
            self.refresh_today()
        elif idx == 1:
            self.refresh_reports()
        elif idx == 2:
            self.refresh_sessions()
        elif idx == 3:
            self._fill_lists()
        else:
            self.refresh_todos(reload=True)

    def export_csv(self):
        start, end = period_range(self.period_kind.get(), self.anchor)
        path = filedialog.asksaveasfilename(defaultextension=".csv",
                                            initialfile=f"time_{start}_{end}.csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        rows = self.store.query(
            "SELECT device, day, start, end, category, label, app, title, task, clicks, "
            "keys FROM segments WHERE day BETWEEN ? AND ?",
            (start.isoformat(), end.isoformat()))
        dele = deleted_index(self.tracker.cfg)
        rows = [r for r in rows if not is_deleted(dele, r[5], r[1])]
        rows.sort(key=lambda r: r[2])
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["computer", "date", "start", "end", "minutes", "category",
                        "site_or_app", "app", "window_title", "task", "clicks",
                        "keystrokes"])
            for dev, day, st, en, cat, lab, app, title, task, cl, ky in rows:
                w.writerow([dev, day, datetime.fromtimestamp(st).strftime("%H:%M:%S"),
                            datetime.fromtimestamp(en).strftime("%H:%M:%S"),
                            round((en - st) / 60, 2), CAT_LABEL.get(cat, cat), lab, app,
                            title, task, cl, ky])
        messagebox.showinfo(APP_NAME, f"Exported {len(rows)} rows.")

    def on_close(self):
        if self.statusbar.ok:
            self.root.withdraw()            # keeps running in the menu bar / tray
            if not self.settings.data.get("told_tray"):
                self.settings.data["told_tray"] = True
                self.settings.save()
                where = "menu bar (top of the screen)" if SYSTEM == "Darwin" \
                    else "system tray (bottom-right, near the clock)"
                messagebox.showinfo(APP_NAME, f"Still tracking! Open it again from the "
                                              f"icon in your {where}.\nUse Quit there "
                                              f"to stop tracking completely.")
            return
        ans = messagebox.askyesnocancel(APP_NAME, "Keep tracking in the background?\n\n"
                                        "Yes = minimise and keep counting\n"
                                        "No = quit (stops tracking)")
        if ans is None:
            return
        if ans:
            self.root.iconify()
            return
        self.quit_app()

    def quit_app(self):
        self.settings.save()
        if self.tracker.timer_state()["active"]:
            self.tracker.stop_timer()
        self.tracker.stop_event.set()
        self.tracker.join(timeout=3)
        try:
            self.tracker.snapshot()
        except Exception:
            pass
        self.statusbar.stop()
        self.root.destroy()

    # ---- app menu (top menu bar on Mac, window menu on Windows) ----
    def _build_menu(self):
        m = tk.Menu(self.root)
        timer = tk.Menu(m, tearoff=0)
        timer.add_command(label="Start / Pause timer", command=lambda: self.mini.toggle(),
                          accelerator="Ctrl+T" if SYSTEM != "Darwin" else "Cmd+T")
        timer.add_command(label="Stop & save session", command=lambda: self.mini.stop())
        timer.add_separator()
        timer.add_checkbutton(label="Floating timer on top", variable=self.mini_var,
                              command=self.toggle_mini)
        m.add_cascade(label="Timer", menu=timer)
        todo = tk.Menu(m, tearoff=0)
        todo.add_command(label="Open to-do list", command=lambda: self.goto_tab(4))
        todo.add_command(label="Add to-do for today…", command=self.quick_add_todo)
        m.add_cascade(label="To-do", menu=todo)
        view = tk.Menu(m, tearoff=0)
        for i, name in enumerate(["Today", "Reports", "Focus sessions",
                                  "My lists & settings", "To-do"]):
            view.add_command(label=name, command=lambda i=i: self.goto_tab(i))
        view.add_separator()
        self.dark_var = tk.BooleanVar(value=self.theme == "dark")
        view.add_checkbutton(label="Dark mode", variable=self.dark_var,
                             command=lambda: self.set_theme(
                                 "dark" if self.dark_var.get() else "light"))
        m.add_cascade(label="View", menu=view)
        self.root.config(menu=m)
        mod = "Command" if SYSTEM == "Darwin" else "Control"
        self.root.bind_all(f"<{mod}-t>", lambda e: self.mini.toggle())

    def goto_tab(self, i):
        self.show_main()
        self.nb.select(i)

    def quick_add_todo(self):
        from tkinter import simpledialog
        parent = self.mini.win if self.mini.win.winfo_viewable() else self.root
        t = simpledialog.askstring("To-do", "Add a task for today:", parent=parent)
        if t and t.strip():
            self.todos = self._load_todos()
            self.todos.setdefault(date.today().isoformat(), []).append(
                {"text": t.strip(), "done": False, "created": time.time()})
            self._save_todos()
            if self.todo_day == date.today():
                self.refresh_todos()
            self.update_todo_summary()

    def toggle_todo_today(self, index):
        self.todos = self._load_todos()
        items = self.todos.get(date.today().isoformat(), [])
        if 0 <= index < len(items):
            it = items[index]
            it["done"] = not it.get("done")
            it["done_at"] = time.time() if it["done"] else None
            self._save_todos()
            self.refresh_todos()

    def status_snapshot(self):
        """Plain data for the menu bar / tray (read from other threads)."""
        st = self.tracker.timer_state()
        today_prod = getattr(self, "_today_prod", 0)
        items = self.todos.get(date.today().isoformat(), [])
        if st["running"]:
            title = f"⏱ {fmt_hms(st['elapsed'])}"
        elif st["active"]:
            title = f"⏸ {fmt_hms(st['elapsed'])}"
        else:
            title = f"● {fmt_hm(today_prod)}"
        return {
            "title": title,
            "header": f"Productive today: {fmt_hm(today_prod)}",
            "task": st["task"] if st["active"] else "",
            "running": st["running"], "active": st["active"],
            "toggle_label": ("Pause timer" if st["running"] else
                             "Resume timer" if st["active"] else "Start timer…"),
            "todos": [(it["text"], bool(it.get("done"))) for it in items],
            "mini": bool(self.mini_var.get()),
        }


class MiniTimer:
    """Small always-on-top timer bar at the top of the screen."""

    def __init__(self, app):
        self.app = app
        self.flash_text = ""
        self.flash_until = 0.0
        self._drag = (0, 0)
        w = self.win = tk.Toplevel(app.root)
        w.title("Focus timer")
        w.resizable(False, False)
        w.attributes("-topmost", True)
        w.withdraw()
        w.overrideredirect(True)                # clean bar without a title bar
        w.deiconify()
        self.bg = "#1f2937"
        w.configure(bg=self.bg, padx=6, pady=4)
        F = app.F
        self.dot = tk.Label(w, text="●", fg="#9ca3af", bg=self.bg, font=(F, 13))
        self.task = tk.Label(w, text="Click to name your task", fg="#e5e7eb",
                             bg=self.bg, font=(F, 10), width=24, anchor="w",
                             cursor="hand2")
        self.time = tk.Label(w, text="00:00:00", fg="white", bg=self.bg,
                             font=(F, 16, "bold"), width=8)
        bstyle = dict(bg="#374151", hover="#4b5563", font=(F, 12, "bold"),
                      padx=8, pady=3, width=2)
        self.b_play = flat_button(w, "▶", self.toggle, **bstyle)
        self.b_stop = flat_button(w, "■", self.stop, **bstyle)
        self.b_open = flat_button(w, "⤢", app.show_main, **bstyle)
        self.b_hide = flat_button(w, "✕", self.hide, **bstyle)
        for wid, pad in ((self.dot, 2), (self.task, 4), (self.time, 6),
                         (self.b_play, 2), (self.b_stop, 2), (self.b_open, 2),
                         (self.b_hide, 2)):
            wid.pack(side="left", padx=pad)
        for wid in (self.dot, self.time, w):
            wid.bind("<ButtonPress-1>", self._start_drag)
            wid.bind("<B1-Motion>", self._do_drag)
        self.task.bind("<Button-1>", lambda e: self.rename())
        tip = ("Start/pause ▶  ·  Stop & save ■  ·  open main window ⤢  ·  hide ✕\n"
               "Drag the dot or time to move the bar.")
        self.task.bind("<Enter>", lambda e: self._set_hint(tip))
        w.update_idletasks()
        pos = app.settings.data.get("mini_pos")
        if pos:
            x, y = pos
        else:
            x = (w.winfo_screenwidth() - w.winfo_reqwidth()) // 2
            y = 30 if SYSTEM == "Darwin" else 6
        w.geometry(f"+{int(x)}+{int(y)}")

    def _set_hint(self, text):
        pass

    def _start_drag(self, e):
        self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _do_drag(self, e):
        x, y = e.x_root - self._drag[0], e.y_root - self._drag[1]
        self.win.geometry(f"+{x}+{y}")
        self.app.settings.data["mini_pos"] = [x, y]

    def ask_task(self):
        from tkinter import simpledialog
        t = simpledialog.askstring("Focus timer", "What are you working on?",
                                   parent=self.win,
                                   initialvalue=self.app.task_var.get())
        return (t or "").strip()

    def rename(self):
        t = self.ask_task()
        if not t:
            return
        self.app.task_var.set(t)
        if self.app.tracker.timer_state()["active"]:
            st = self.app.tracker.timer_state()
            self.app.tracker.start_timer(t)
            if not st["running"]:
                self.app.tracker.pause_timer()
        self.update()

    def toggle(self):
        tr = self.app.tracker
        st = tr.timer_state()
        if st["running"]:
            tr.pause_timer()
        elif st["active"]:
            tr.start_timer(st["task"])
        else:
            task = self.app.task_var.get().strip() or self.ask_task()
            if not task:
                return
            self.app.task_var.set(task)
            tr.start_timer(task)
        self.update()

    def stop(self):
        row = self.app.tracker.stop_timer()
        if row:
            el, fo = row[5], row[6]
            pct = 100 * fo / el if el else 0
            self.flash_text = f"Saved ✓ {fmt_hm(el)} · {pct:.0f}% productive"
            self.flash_until = time.time() + 4
            threading.Thread(target=self.app.tracker.snapshot, daemon=True).start()
            self.app.refresh_sessions()
        self.update()

    def toggle_popup(self, cx=None, y=None):
        """Mac menu-bar click: show the bar just under the clock item, or hide it."""
        w = self.win
        if w.winfo_viewable():
            w.withdraw()
            return
        w.update_idletasks()
        if cx is not None and y is not None:
            width = w.winfo_reqwidth()
            x = max(4, min(int(cx - width / 2), w.winfo_screenwidth() - width - 4))
            w.geometry(f"+{x}+{int(y)}")
        w.deiconify()
        w.attributes("-topmost", True)
        w.lift()
        self.update()

    def hide(self):
        self.win.withdraw()
        self.app.settings.data["mini_timer"] = False
        self.app.settings.save()
        self.app.mini_var.set(False)

    def show(self):
        self.win.deiconify()
        self.win.attributes("-topmost", True)
        self.win.lift()
        self.app.settings.data["mini_timer"] = True
        self.app.settings.save()
        self.app.mini_var.set(True)

    def update(self):
        st = self.app.tracker.timer_state()
        cat = self.app.tracker.now.get("category", "Other")
        self.time.config(text=fmt_hms(st["elapsed"]))
        if st["running"]:
            self.dot.config(fg=COLORS.get(cat, "#9ca3af"))
            self.time.config(fg="white")
            self.b_play.config(text="❚❚")
        else:
            self.dot.config(fg="#6b7280")
            self.time.config(fg="#9ca3af" if st["active"] else "#d1d5db")
            self.b_play.config(text="▶")
        if time.time() < self.flash_until:
            self.task.config(text=self.flash_text, fg="#86efac")
        elif st["active"]:
            self.task.config(text=st["task"][:30] + ("" if st["running"] else "  (paused)"),
                             fg="#e5e7eb")
        else:
            self.task.config(text="Click to name your task", fg="#9ca3af")
        # keep it above other windows (some apps steal topmost)
        try:
            self.win.attributes("-topmost", True)
        except tk.TclError:
            pass


class StatusBar:
    """Mac: item in the top menu bar.  Windows: icon in the system tray."""

    def __init__(self, app):
        self.app = app
        self.ok = False
        self.lock = threading.Lock()
        self.pending = []
        self.snap = app.status_snapshot()
        try:
            if SYSTEM == "Darwin":
                self._mac_start_helper()
            elif SYSTEM == "Windows":
                self._win_setup()
        except Exception as e:           # library missing -> app works without it
            self.ok = False
            self.error = str(e)

    def post(self, fn):
        with self.lock:
            self.pending.append(fn)

    def drain(self):
        with self.lock:
            todo, self.pending = self.pending, []
        for fn in todo:
            try:
                fn()
            except Exception:
                pass

    # actions (run on the Tk thread)
    def _toggle(self):
        self.app.mini.toggle()

    def _stop(self):
        self.app.mini.stop()

    def _mini(self):
        self.app.mini_var.set(not self.app.mini_var.get())
        self.app.toggle_mini()

    # ---------- macOS: separate helper process owns the menu-bar item ----------
    def _mac_start_helper(self):
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--menubar"]
        else:
            cmd = [sys.executable, os.path.abspath(__file__), "--menubar"]
        self.helper = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL,
                                       stderr=open(os.path.join(LOCAL_DIR, "menubar.log"), "a"))
        self.mac_helper = True
        self.ok = True

    # (old in-process version, no longer used)
    def _mac_setup(self):
        import objc  # noqa: F401
        from AppKit import NSMenuItem, NSStatusBar, NSVariableStatusItemLength
        from Foundation import NSObject
        bar = self

        class FTTMenuTarget(NSObject):
            def act_(self, sender):
                try:
                    fn = bar._actions.get(int(sender.tag()))
                    if fn:
                        bar.app.root.after(30, fn)
                except Exception as e:
                    log_error(f"menu action: {e!r}")

            def clicked_(self, sender):
                try:
                    from AppKit import NSApp
                    ev = NSApp.currentEvent()
                    right = False
                    if ev is not None:
                        right = ev.type() in (3, 4) or bool(ev.modifierFlags() & (1 << 18))
                    if right:
                        bar._mac_show_menu()
                    else:
                        bar.app.root.after(10, bar._mac_toggle_mini)
                except Exception as e:
                    log_error(f"status click: {e!r}")

        self._NSMenuItem = NSMenuItem
        self._actions = {}
        self._target = FTTMenuTarget.alloc().init()
        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(
            NSVariableStatusItemLength)
        btn = self.item.button()
        btn.setTarget_(self._target)
        btn.setAction_("clicked:")
        btn.sendActionOn_((1 << 2) | (1 << 4))        # left-up and right-up
        btn.setToolTip_("Click: show/hide timer  ·  Right-click: menu")
        self._mac_set_title("● …")
        self.ok = True

    def _mac_toggle_mini(self):
        cx = y = None
        try:
            from AppKit import NSScreen
            frame = self.item.button().window().frame()
            screen_h = NSScreen.screens()[0].frame().size.height
            cx = frame.origin.x + frame.size.width / 2
            y = screen_h - frame.origin.y + 6
        except Exception as e:
            log_error(f"status position: {e!r}")
        self.app.mini.toggle_popup(cx, y)

    def _mac_show_menu(self):
        try:
            from AppKit import NSMenu
            menu = NSMenu.alloc().init()
            menu.setAutoenablesItems_(False)
            self._mac_rebuild(menu)
            self.item.setMenu_(menu)
            self.item.button().performClick_(None)    # shows the menu until closed
        except Exception as e:
            log_error(f"show menu: {e!r}")
        finally:
            try:
                self.item.setMenu_(None)
            except Exception:
                pass

    def _mac_set_title(self, text):
        btn = self.item.button() if hasattr(self.item, "button") else None
        if btn is not None:
            btn.setTitle_(text)
        else:
            self.item.setTitle_(text)

    def _mac_add(self, menu, title, fn=None, state=None, enabled=True):
        it = self._NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            title, "act:" if fn else None, "")
        if fn:
            tag = len(self._actions) + 1
            self._actions[tag] = fn
            it.setTag_(tag)
            it.setTarget_(self._target)
        it.setEnabled_(bool(enabled and fn))
        if state is not None:
            it.setState_(1 if state else 0)
        menu.addItem_(it)
        return it

    def _mac_rebuild(self, menu):
        from AppKit import NSMenu, NSMenuItem
        s = self.snap
        menu.removeAllItems()
        self._actions = {}
        self._mac_add(menu, s["header"], enabled=False)
        if s["task"]:
            self._mac_add(menu, ("⏱ " if s["running"] else "⏸ ") + s["task"][:45],
                          enabled=False)
        menu.addItem_(NSMenuItem.separatorItem())
        self._mac_add(menu, s["toggle_label"], self._toggle)
        self._mac_add(menu, "Stop & save session", self._stop if s["active"] else None)
        menu.addItem_(NSMenuItem.separatorItem())
        todos = s["todos"]
        done = sum(1 for _, d in todos if d)
        sub_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            f"To-do today ({done}/{len(todos)})", None, "")
        sub = NSMenu.alloc().init()
        sub.setAutoenablesItems_(False)
        if todos:
            for i, (text, d) in enumerate(todos):
                self._mac_add(sub, text[:60], lambda i=i: self.app.toggle_todo_today(i),
                              state=d)
        else:
            self._mac_add(sub, "No tasks yet", enabled=False)
        sub.addItem_(NSMenuItem.separatorItem())
        self._mac_add(sub, "Open to-do list…", lambda: self.app.goto_tab(4))
        sub_item.setSubmenu_(sub)
        menu.addItem_(sub_item)
        self._mac_add(menu, "Add to-do…", self.app.quick_add_todo)
        menu.addItem_(NSMenuItem.separatorItem())
        self._mac_add(menu, "Show timer bar", lambda: self._mac_toggle_mini(),
                      state=self.app.mini.win.winfo_viewable())
        self._mac_add(menu, "Open Focus Time Tracker", self.app.show_main)
        self._mac_add(menu, "Reports", lambda: self.app.goto_tab(1))
        menu.addItem_(NSMenuItem.separatorItem())
        self._mac_add(menu, "Quit (stop tracking)", self.app.quit_app)

    # ---------- Windows ----------
    def _win_setup(self):
        import pystray
        from PIL import Image
        img = Image.open(os.path.join(HERE, "icon.png"))
        M, I = pystray.Menu, pystray.MenuItem
        snap = lambda: self.snap

        def todo_items():
            items = []
            def make_action(i):
                return lambda: self.post(lambda: self.app.toggle_todo_today(i))

            def make_checked(d):
                return lambda item: d
            for i, (text, d) in enumerate(snap()["todos"]):
                items.append(I(text[:60], make_action(i), checked=make_checked(d)))
            if not items:
                items.append(I("No tasks yet", None, enabled=False))
            items.append(M.SEPARATOR)
            items.append(I("Open to-do list…", lambda: self.post(
                lambda: self.app.goto_tab(4))))
            return items

        menu = M(
            I(lambda item: snap()["header"], None, enabled=False),
            I(lambda item: ("⏱ " if snap()["running"] else "⏸ ") + snap()["task"][:45],
              None, enabled=False, visible=lambda item: bool(snap()["task"])),
            M.SEPARATOR,
            I(lambda item: snap()["toggle_label"], lambda: self.post(self._toggle)),
            I("Stop & save session", lambda: self.post(self._stop),
              enabled=lambda item: snap()["active"]),
            M.SEPARATOR,
            I(lambda item: "To-do today ({}/{})".format(
                sum(1 for _, d in snap()["todos"] if d), len(snap()["todos"])),
              M(todo_items)),
            I("Add to-do…", lambda: self.post(self.app.quick_add_todo)),
            M.SEPARATOR,
            I("Floating timer on top", lambda: self.post(self._mini),
              checked=lambda item: snap()["mini"]),
            I("Open Focus Time Tracker", lambda: self.post(self.app.show_main),
              default=True),
            I("Reports", lambda: self.post(lambda: self.app.goto_tab(1))),
            M.SEPARATOR,
            I("Quit (stop tracking)", lambda: self.post(self.app.quit_app)),
        )
        self.icon = pystray.Icon("FocusTimeTracker", img, APP_NAME, menu)
        threading.Thread(target=self.icon.run, daemon=True).start()
        self._last_menu = None
        self.ok = True

    # ---------- shared ----------
    def update(self):
        if not self.ok:
            return
        self.snap = self.app.status_snapshot()
        try:
            if SYSTEM == "Darwin":
                if self.helper.poll() is not None and not getattr(self, "_quitting", False):
                    self._restarts = getattr(self, "_restarts", 0) + 1
                    if self._restarts <= 3:
                        self._mac_start_helper()      # restart helper if it died
                    elif self._restarts == 4:
                        log_error("menu-bar helper keeps stopping; see menubar.log")
            elif SYSTEM == "Windows":
                tip = self.snap["title"] + (f" — {self.snap['task']}" if self.snap["task"] else "")
                self.icon.title = f"{APP_NAME}\n{tip}"[:127]
                key = (self.snap["toggle_label"], self.snap["task"], self.snap["active"],
                       tuple(self.snap["todos"]), self.snap["mini"], self.snap["header"])
                if key != self._last_menu:
                    self._last_menu = key
                    self.icon.update_menu()
        except Exception:
            pass

    def stop(self):
        try:
            if SYSTEM == "Windows" and self.ok:
                self.icon.stop()
            elif SYSTEM == "Darwin" and self.ok:
                self._quitting = True
                self.helper.terminate()
        except Exception:
            pass


# --------------------------------------------------------------------------
# macOS menu-bar helper (runs as its own small process: "--menubar")
# --------------------------------------------------------------------------
def _send(cmd, want_reply=False):
    try:
        c = socket.create_connection(("127.0.0.1", INSTANCE_PORT), timeout=1.5)
        c.sendall((cmd + "\n").encode("utf-8"))
        data = b""
        if want_reply:
            while True:
                chunk = c.recv(65536)
                if not chunk:
                    break
                data += chunk
        c.close()
        return json.loads(data.decode("utf-8")) if want_reply and data else True
    except Exception:
        return None


def run_menubar_helper():
    import objc  # noqa: F401
    from AppKit import (NSApplication, NSMenu, NSMenuItem, NSScreen, NSStatusBar,
                        NSVariableStatusItemLength)
    from Foundation import NSObject, NSTimer

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(1)                 # accessory: no Dock icon

    class Helper(NSObject):
        def init(self):
            self = objc.super(Helper, self).init()
            self.snap = {}
            self.misses = 0
            self.cmds = {}
            self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(
                NSVariableStatusItemLength)
            btn = self.item.button()
            btn.setTitle_("● …")
            btn.setTarget_(self)
            btn.setAction_("clicked:")
            btn.sendActionOn_((1 << 2) | (1 << 4))     # left-up, right-up
            btn.setToolTip_("Click: show/hide timer  ·  Right-click: menu")
            return self

        def tick_(self, timer):
            snap = _send("status", want_reply=True)
            if snap is None:
                self.misses += 1
                if self.misses > 8:                   # main app is gone
                    NSApplication.sharedApplication().terminate_(None)
                return
            self.misses = 0
            if snap:
                self.snap = snap
                self.item.button().setTitle_(snap.get("title", "●"))

        def clicked_(self, sender):
            try:
                ev = NSApplication.sharedApplication().currentEvent()
                right = ev is not None and (ev.type() in (3, 4) or
                                            bool(ev.modifierFlags() & (1 << 18)))
                if right:
                    self.showMenu()
                else:
                    frame = self.item.button().window().frame()
                    screen_h = NSScreen.screens()[0].frame().size.height
                    cx = frame.origin.x + frame.size.width / 2
                    y = screen_h - frame.origin.y + 6
                    _send(f"mini {cx:.0f} {y:.0f}")
            except Exception as e:
                log_error(f"helper click: {e!r}")

        def act_(self, sender):
            cmd = self.cmds.get(int(sender.tag()))
            if cmd:
                _send(cmd)

        @objc.python_method
        def add(self, menu, title, cmd=None, state=None):
            it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                title, "act:" if cmd else None, "")
            if cmd:
                tag = len(self.cmds) + 1
                self.cmds[tag] = cmd
                it.setTag_(tag)
                it.setTarget_(self)
            it.setEnabled_(bool(cmd))
            if state is not None:
                it.setState_(1 if state else 0)
            menu.addItem_(it)

        @objc.python_method
        def showMenu(self):
            s = self.snap or {}
            self.cmds = {}
            menu = NSMenu.alloc().init()
            menu.setAutoenablesItems_(False)
            self.add(menu, s.get("header", "Focus Time Tracker"))
            if s.get("task"):
                self.add(menu, ("⏱ " if s.get("running") else "⏸ ") + s["task"][:45])
            menu.addItem_(NSMenuItem.separatorItem())
            self.add(menu, s.get("toggle_label", "Start timer…"), "toggle")
            self.add(menu, "Stop & save session", "stop" if s.get("active") else None)
            self.add(menu, "Show timer bar", "mini", state=s.get("mini_visible", False))
            menu.addItem_(NSMenuItem.separatorItem())
            todos = s.get("todos", [])
            done = sum(1 for _, d in todos if d)
            sub_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                f"To-do today ({done}/{len(todos)})", None, "")
            sub = NSMenu.alloc().init()
            sub.setAutoenablesItems_(False)
            for i, (text, d) in enumerate(todos):
                self.add(sub, text[:60], f"todo {i}", state=d)
            if not todos:
                self.add(sub, "No tasks yet")
            sub.addItem_(NSMenuItem.separatorItem())
            self.add(sub, "Open / add to-dos…", "addtodo")
            sub_item.setSubmenu_(sub)
            menu.addItem_(sub_item)
            menu.addItem_(NSMenuItem.separatorItem())
            self.add(menu, "Open Focus Time Tracker", "main")
            self.add(menu, "Reports", "tab 1")
            menu.addItem_(NSMenuItem.separatorItem())
            self.add(menu, "Quit (stop tracking)", "quit")
            self.item.setMenu_(menu)
            self.item.button().performClick_(None)
            self.item.setMenu_(None)

    helper = Helper.alloc().init()
    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        1.0, helper, "tick:", None, True)
    helper.tick_(None)
    app.run()


MAC_PERMISSION_TEXT = (
    "One-time Mac permissions\n\n"
    "macOS will ask to let Focus Time Tracker control “System Events” and your "
    "browser — click OK.\n\n"
    "Then open System Settings › Privacy & Security and switch Focus Time Tracker "
    "(or Python) ON in:\n  • Accessibility  (to see which window is in front)\n"
    "  • Input Monitoring  (to count keystrokes)\n\n"
    "Restart the app after changing these.")


def main():
    os.makedirs(LOCAL_DIR, exist_ok=True)
    if "--menubar" in sys.argv:
        try:
            run_menubar_helper()
        except Exception:
            log_error("menubar helper:\n" + __import__("traceback").format_exc())
        return
    try:
        import faulthandler
        faulthandler.enable(open(os.path.join(LOCAL_DIR, "crash.log"), "a"))
    except Exception:
        pass
    sys.excepthook = lambda t, v, tb: log_error("".join(
        __import__("traceback").format_exception(t, v, tb)))
    sock = claim_single_instance()
    if sock is None:
        return                       # already running; it was brought to front
    if SYSTEM == "Windows":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "FocusTimeTracker.App")
        except Exception:
            pass
    root = tk.Tk()
    root.report_callback_exception = lambda t, v, tb: log_error("".join(
        __import__("traceback").format_exception(t, v, tb)))
    App(root, sock)
    root.mainloop()


if __name__ == "__main__":
    main()
