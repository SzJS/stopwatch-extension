#!/usr/bin/env python3
"""Terminal stopwatch with pomodoro/break modes using curses."""

import curses
import json
import os
import subprocess
import tempfile
import time
import unicodedata

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MAX_HISTORY = 3
SAVE_INTERVAL_S = 5
POMODORO_MIN_DEFAULT = 25
BREAK_MIN_DEFAULT = 5
POMODORO_MIN_RANGE = (1, 120)
BREAK_MIN_RANGE = (1, 60)

MODE_NORMAL = "normal"
MODE_POMODORO = "pomodoro"
MODE_BREAK = "break"

ICON_NORMAL = "\u23f1"    # ⏱
ICON_POMODORO = "\u26a1"  # ⚡
ICON_BREAK = "\u2600"     # ☀

# 5-row bitmap font for large timer digits (each char is 5 wide)
_BIG_DIGITS = {
    "0": ["  ██  ", " █  █ ", " █  █ ", " █  █ ", "  ██  "],
    "1": ["  █   ", " ██   ", "  █   ", "  █   ", " ███  "],
    "2": ["  ██  ", " █  █ ", "   █  ", "  █   ", " ████ "],
    "3": ["  ██  ", " █  █ ", "   █  ", " █  █ ", "  ██  "],
    "4": ["  █ █ ", " █  █ ", " ████ ", "    █ ", "    █ "],
    "5": [" ████ ", " █    ", " ███  ", "    █ ", " ███  "],
    "6": ["  ██  ", " █    ", " ███  ", " █  █ ", "  ██  "],
    "7": [" ████ ", "    █ ", "   █  ", "  █   ", "  █   "],
    "8": ["  ██  ", " █  █ ", "  ██  ", " █  █ ", "  ██  "],
    "9": ["  ██  ", " █  █ ", "  ███ ", "    █ ", "  ██  "],
    ":": ["      ", "  ██  ", "      ", "  ██  ", "      "],
}
BIG_FONT_HEIGHT = 5

# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class State:
    def __init__(self):
        self.elapsed = 0          # ms accumulated while paused
        self.running = False
        self.start_time = 0       # ms epoch when last started
        self.mode = MODE_NORMAL
        self.notified = False
        self.pomodoro_minutes = POMODORO_MIN_DEFAULT
        self.break_minutes = BREAK_MIN_DEFAULT
        self.history = []         # list of dicts, max 3
        self.session_start_time = None

        # UI-only (not persisted)
        self.editing = False
        self.edit_buffer = ""
        self.settings_field = None  # None | "pomodoro" | "break"
        self.settings_input = ""   # numeric input buffer for settings
        self.show_history = False

# ---------------------------------------------------------------------------
# Config path helpers
# ---------------------------------------------------------------------------

def _config_dir():
    base = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return os.path.join(base, "stopwatch")


def _config_path():
    return os.path.join(_config_dir(), "state.json")

# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

_PERSIST_KEYS = [
    "elapsed", "running", "start_time", "mode", "notified",
    "pomodoro_minutes", "break_minutes", "history", "session_start_time",
]


def load_state():
    st = State()
    path = _config_path()
    try:
        with open(path, "r") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return st

    for key in _PERSIST_KEYS:
        if key in data:
            setattr(st, key, data[key])

    # Resume running timer using wall-clock delta
    if st.running and st.start_time:
        pass  # start_time is already the original epoch; current_elapsed_ms handles it
    elif st.running:
        # Broken state — treat as paused
        st.running = False

    return st


def save_state(st):
    d = _config_dir()
    os.makedirs(d, exist_ok=True)
    data = {k: getattr(st, k) for k in _PERSIST_KEYS}
    path = _config_path()
    try:
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except OSError:
        pass

# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def current_elapsed_ms(st):
    if st.running:
        return int(time.time() * 1000) - st.start_time + st.elapsed
    return st.elapsed


def format_time_ms(ms):
    total_s = max(0, int(ms)) // 1000
    mins = total_s // 60
    secs = total_s % 60
    return f"{mins:02d}:{secs:02d}"


def format_timestamp(epoch_ms):
    t = time.localtime(epoch_ms / 1000)
    return time.strftime("%m/%d/%Y %I:%M %p", t)


def _threshold_ms(st):
    if st.mode == MODE_POMODORO:
        return st.pomodoro_minutes * 60 * 1000
    if st.mode == MODE_BREAK:
        return st.break_minutes * 60 * 1000
    return None

# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------

def send_notification(title, message):
    try:
        subprocess.Popen(
            ["notify-send", title, message],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        pass


def check_and_notify(st):
    if not st.running or st.notified:
        return
    threshold = _threshold_ms(st)
    if threshold is None:
        return
    if current_elapsed_ms(st) >= threshold:
        st.notified = True
        if st.mode == MODE_POMODORO:
            send_notification("Pomodoro Complete!", "Time for a break!")
        elif st.mode == MODE_BREAK:
            send_notification("Break Over!", "Time to get back to work!")
        save_state(st)

# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

def add_to_history(st):
    elapsed = current_elapsed_ms(st)
    if elapsed <= 0:
        return
    threshold = _threshold_ms(st)
    if threshold is not None:
        completed = elapsed >= threshold and st.notified
    else:
        completed = True  # normal mode always "completed"
    entry = {
        "mode": st.mode,
        "duration": elapsed,
        "completed": completed,
        "timestamp": int(time.time() * 1000),
    }
    st.history.insert(0, entry)
    st.history = st.history[:MAX_HISTORY]

# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

def toggle_start_pause(st):
    if st.running:
        # Pause
        st.elapsed += int(time.time() * 1000) - st.start_time
        st.running = False
        if st.elapsed > 0:
            add_to_history(st)
    else:
        # Start
        st.start_time = int(time.time() * 1000)
        st.running = True
        if st.elapsed == 0:
            st.notified = False
            st.session_start_time = int(time.time() * 1000)
    save_state(st)


def reset_timer(st):
    st.elapsed = 0
    st.running = False
    st.mode = MODE_NORMAL
    st.notified = False
    st.session_start_time = None
    save_state(st)


def toggle_pomodoro(st):
    st.mode = MODE_NORMAL if st.mode == MODE_POMODORO else MODE_POMODORO
    st.notified = False
    save_state(st)


def toggle_break(st):
    st.mode = MODE_NORMAL if st.mode == MODE_BREAK else MODE_BREAK
    st.notified = False
    save_state(st)

# ---------------------------------------------------------------------------
# Edit mode
# ---------------------------------------------------------------------------

def enter_edit_mode(st):
    if st.running:
        st.elapsed += int(time.time() * 1000) - st.start_time
        st.running = False
    st.editing = True
    st.edit_buffer = format_time_ms(st.elapsed)
    st.edit_fresh = True  # first keystroke clears buffer (like select-all)
    save_state(st)


def handle_edit_input(st, ch):
    if ch == 27:  # Escape
        st.editing = False
        return
    if ch in (curses.KEY_ENTER, 10, 13):  # Enter
        save_time_edit(st)
        return
    if ch in (curses.KEY_BACKSPACE, 127, 8):
        st.edit_fresh = False
        st.edit_buffer = st.edit_buffer[:-1]
        return
    if ch < 256:
        c = chr(ch)
        if st.edit_fresh and (c.isdigit() or c == ":"):
            st.edit_buffer = ""
            st.edit_fresh = False
        if c.isdigit() and len(st.edit_buffer) < 5:
            st.edit_buffer += c
        elif c == ":" and ":" not in st.edit_buffer and len(st.edit_buffer) < 5:
            st.edit_buffer += c


def save_time_edit(st):
    parts = st.edit_buffer.split(":")
    minutes = seconds = 0
    if len(parts) == 2:
        minutes = int(parts[0] or "0")
        seconds = int(parts[1] or "0")
    elif len(parts) == 1:
        minutes = int(parts[0] or "0")
    seconds = min(seconds, 59)
    st.elapsed = (minutes * 60 + seconds) * 1000

    threshold = _threshold_ms(st)
    if threshold is not None and st.elapsed < threshold:
        st.notified = False

    st.editing = False
    save_state(st)

# ---------------------------------------------------------------------------
# Settings mode
# ---------------------------------------------------------------------------

def cycle_settings(st):
    _apply_settings_input(st)
    if st.settings_field is None:
        st.settings_field = "pomodoro"
    elif st.settings_field == "pomodoro":
        st.settings_field = "break"
    else:
        st.settings_field = None
    st.settings_input = ""


def _apply_settings_input(st):
    """Apply pending numeric input to the selected settings field."""
    if not st.settings_input or st.settings_field is None:
        return
    val = int(st.settings_input)
    if st.settings_field == "pomodoro":
        lo, hi = POMODORO_MIN_RANGE
        st.pomodoro_minutes = max(lo, min(hi, val))
    elif st.settings_field == "break":
        lo, hi = BREAK_MIN_RANGE
        st.break_minutes = max(lo, min(hi, val))
    st.settings_input = ""
    save_state(st)


def handle_settings_adjust(st, delta):
    _apply_settings_input(st)
    st.settings_input = ""
    if st.settings_field == "pomodoro":
        lo, hi = POMODORO_MIN_RANGE
        st.pomodoro_minutes = max(lo, min(hi, st.pomodoro_minutes + delta))
    elif st.settings_field == "break":
        lo, hi = BREAK_MIN_RANGE
        st.break_minutes = max(lo, min(hi, st.break_minutes + delta))
    else:
        return
    save_state(st)


def handle_settings_digit(st, digit):
    if st.settings_field is None:
        return False
    # Max 3 digits (120 is the largest valid value)
    if len(st.settings_input) < 3:
        st.settings_input += digit
    return True

# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------

def _mode_icon(mode):
    if mode == MODE_POMODORO:
        return ICON_POMODORO
    if mode == MODE_BREAK:
        return ICON_BREAK
    return ICON_NORMAL


def _mode_label(mode):
    if mode == MODE_POMODORO:
        return "Pomodoro"
    if mode == MODE_BREAK:
        return "Break"
    return "Normal"


def _display_width(s):
    """Return the number of terminal columns a string occupies."""
    w = 0
    for ch in s:
        eaw = unicodedata.east_asian_width(ch)
        w += 2 if eaw in ("W", "F") else 1
    return w


def _safe_addstr(scr, y, x, text, attr=0):
    """Write text, silently ignoring curses errors (e.g. too small)."""
    try:
        scr.addnstr(y, x, text, max(0, scr.getmaxyx()[1] - x), attr)
    except curses.error:
        pass


def _center_x(w, text):
    """Return x position to horizontally center text, using display width."""
    return max(0, w // 2 - _display_width(text) // 2)


def _threshold_reached(st):
    """True if current elapsed has met or exceeded the mode threshold."""
    threshold = _threshold_ms(st)
    if threshold is None:
        return False
    return current_elapsed_ms(st) >= threshold


def _draw_big_time(scr, row, w, time_str, attr):
    """Render time_str using the 5-row block font, centered on screen."""
    # Build each of the 5 rows by concatenating per-char bitmaps
    rows = [""] * BIG_FONT_HEIGHT
    for ch in time_str:
        glyph = _BIG_DIGITS.get(ch)
        if glyph is None:
            # Unknown char (e.g. underscore cursor) — render as-is in a column
            for i in range(BIG_FONT_HEIGHT):
                rows[i] += f"  {ch}   "
        else:
            for i in range(BIG_FONT_HEIGHT):
                rows[i] += glyph[i]
    for i, line in enumerate(rows):
        x = max(0, w // 2 - len(line) // 2)
        _safe_addstr(scr, row + i, x, line, attr)
    return row + BIG_FONT_HEIGHT


def draw_screen(scr, st, colors):
    scr.erase()
    h, w = scr.getmaxyx()

    # -- Time display --
    elapsed = current_elapsed_ms(st)
    if st.editing:
        time_str = st.edit_buffer + "_"
    else:
        time_str = format_time_ms(elapsed)

    # Estimate total content height to vertically center
    content_h = BIG_FONT_HEIGHT + 6  # big time + status + mode + help + settings + gaps
    if st.show_history:
        hist_lines = min(len(st.history), MAX_HISTORY)
        if elapsed > 0 or st.running:
            hist_lines += 1
        content_h += 2 + max(1, hist_lines)  # header + entries
    row = max(1, (h - content_h) // 2)

    # Status indicator above time
    if st.editing:
        status_str = "[EDITING]"
        _safe_addstr(scr, row, _center_x(w, status_str), status_str, colors["edit"])
    elif _threshold_reached(st):
        status_str = "DONE"
        _safe_addstr(scr, row, _center_x(w, status_str), status_str,
                     colors["done"] | curses.A_BOLD)
    elif st.running:
        status_str = "\u25b6 Running"  # ▶ Running
        _safe_addstr(scr, row, _center_x(w, status_str), status_str, colors["running"])
    elif elapsed > 0:
        status_str = "\u23f8 Paused"   # ⏸ Paused
        _safe_addstr(scr, row, _center_x(w, status_str), status_str, colors["dim"])
    row += 1

    # Big time
    time_attr = colors["edit"] if st.editing else colors["time"]
    if _threshold_reached(st) and not st.editing:
        time_attr = colors["done"] | curses.A_BOLD
    row = _draw_big_time(scr, row, w, time_str, time_attr)

    # -- Mode indicator --
    if st.mode != MODE_NORMAL:
        icon = _mode_icon(st.mode)
        label = _mode_label(st.mode)
        mode_str = f"{icon} {label}"
        mode_color = colors["pomodoro"] if st.mode == MODE_POMODORO else colors["break"]
        _safe_addstr(scr, row, _center_x(w, mode_str), mode_str,
                     mode_color | curses.A_BOLD)
    row += 1

    # -- Help line --
    row += 1
    help_text = "SPC=start/pause r=reset p=pomodoro b=break e=edit s=settings h=history q=quit"
    _safe_addstr(scr, row, _center_x(w, help_text), help_text, colors["dim"])

    # -- History (toggled with H) --
    if st.show_history:
        row += 2
        header = "--- History ---"
        _safe_addstr(scr, row, _center_x(w, header), header, colors["dim"])
        row += 1

        # Current session
        if elapsed > 0 or st.running:
            icon = _mode_icon(st.mode)
            label = _mode_label(st.mode)
            dur = format_time_ms(elapsed)
            status = "In progress" if st.running else "Paused"
            line = f"> {icon} {label} - {dur} ({status})"
            color = colors["pomodoro"] if st.mode == MODE_POMODORO else (
                colors["break"] if st.mode == MODE_BREAK else colors["dim"])
            _safe_addstr(scr, row, _center_x(w, line), line, color)
            row += 1

        for entry in st.history[:MAX_HISTORY]:
            icon = _mode_icon(entry["mode"])
            label = _mode_label(entry["mode"])
            dur = format_time_ms(entry["duration"])
            ts = format_timestamp(entry["timestamp"])
            suffix = "" if entry.get("completed") else " (stopped)"
            line = f"  {icon} {label} - {dur} - {ts}{suffix}"
            _safe_addstr(scr, row, _center_x(w, line), line, colors["dim"])
            row += 1

        if not st.history and not (elapsed > 0 or st.running):
            msg = "No history yet"
            _safe_addstr(scr, row, _center_x(w, msg), msg, colors["dim"])
            row += 1

    # -- Settings --
    row += 1
    pomo_marker = "[" if st.settings_field == "pomodoro" else " "
    pomo_end = "]" if st.settings_field == "pomodoro" else " "
    brk_marker = "[" if st.settings_field == "break" else " "
    brk_end = "]" if st.settings_field == "break" else " "
    pomo_val = (st.settings_input + "_") if st.settings_field == "pomodoro" and st.settings_input else f"{st.pomodoro_minutes}"
    brk_val = (st.settings_input + "_") if st.settings_field == "break" and st.settings_input else f"{st.break_minutes}"
    settings_str = (
        f"{pomo_marker}Pomodoro: {pomo_val}min{pomo_end} | "
        f"{brk_marker}Break: {brk_val}min{brk_end}"
    )
    _safe_addstr(scr, row, _center_x(w, settings_str), settings_str, colors["dim"])

    scr.noutrefresh()
    curses.doupdate()

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def _init_colors():
    """Return a dict of color attrs, gracefully degrading to plain attrs."""
    colors = {
        "time": curses.A_BOLD,
        "pomodoro": curses.A_BOLD,
        "break": curses.A_BOLD,
        "dim": curses.A_DIM,
        "edit": curses.A_BOLD | curses.A_UNDERLINE,
        "running": curses.A_BOLD,
        "done": curses.A_BOLD | curses.A_BLINK,
    }
    if not curses.has_colors():
        return colors
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_YELLOW, -1)
    curses.init_pair(2, curses.COLOR_CYAN, -1)
    curses.init_pair(3, curses.COLOR_GREEN, -1)
    curses.init_pair(4, curses.COLOR_RED, -1)
    curses.init_pair(5, curses.COLOR_MAGENTA, -1)
    colors["pomodoro"] = curses.color_pair(1) | curses.A_BOLD
    colors["break"] = curses.color_pair(2) | curses.A_BOLD
    colors["edit"] = curses.color_pair(5) | curses.A_BOLD | curses.A_UNDERLINE
    colors["running"] = curses.color_pair(3)
    colors["done"] = curses.color_pair(4) | curses.A_BOLD
    return colors


def main(stdscr):
    curses.set_escdelay(25)
    curses.curs_set(0)
    stdscr.timeout(100)  # 10 Hz
    colors = _init_colors()

    st = load_state()
    last_save = time.monotonic()
    last_notify_check = time.monotonic()

    while True:
        draw_screen(stdscr, st, colors)
        ch = stdscr.getch()

        # -- Edit mode input --
        if st.editing:
            if ch != -1:
                handle_edit_input(st, ch)
            continue

        # -- Normal input --
        if ch == ord("q"):
            save_state(st)
            break
        elif ch == ord(" "):
            toggle_start_pause(st)
        elif ch == ord("r"):
            reset_timer(st)
        elif ch == ord("p"):
            toggle_pomodoro(st)
        elif ch == ord("b"):
            toggle_break(st)
        elif ch == ord("e"):
            enter_edit_mode(st)
        elif ch == ord("s"):
            cycle_settings(st)
        elif ch in (ord("+"), ord("=")):
            handle_settings_adjust(st, 1)
        elif ch == ord("-"):
            handle_settings_adjust(st, -1)
        elif ch == ord("h"):
            st.show_history = not st.show_history
        elif ch in (curses.KEY_ENTER, 10, 13) and st.settings_field is not None:
            _apply_settings_input(st)
        elif ch == 27 and st.settings_field is not None:  # Escape
            st.settings_input = ""
            st.settings_field = None
        elif ch in (curses.KEY_BACKSPACE, 127, 8) and st.settings_input:
            st.settings_input = st.settings_input[:-1]
        elif ch != -1 and ch < 256 and chr(ch).isdigit():
            handle_settings_digit(st, chr(ch))
        elif ch == curses.KEY_RESIZE:
            stdscr.clear()

        # -- Periodic notification check (every ~1s) --
        now = time.monotonic()
        if now - last_notify_check >= 1.0:
            check_and_notify(st)
            last_notify_check = now

        # -- Periodic save (every 5s while running) --
        if st.running and now - last_save >= SAVE_INTERVAL_S:
            save_state(st)
            last_save = now


if __name__ == "__main__":
    curses.wrapper(main)
