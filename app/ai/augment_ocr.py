"""Read visible game cards with Windows OCR; do not capture other applications."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def compact(value):
    return re.sub(r"[^\w\u4e00-\u9fff]", "", str(value)).casefold()


def extract_offers(lines, width, height, augments, pool="KIWI"):
    if not width or not height:
        return []
    names = {compact(a["name"]): a["id"] for a in augments.values()
             if pool in a["pools"] and not a.get("retiredPatch")}
    hits = []
    for line in lines:
        text = compact(line.get("text", ""))
        key = names.get(text)
        if not key and len(text) >= 4:
            # Windows OCR occasionally substitutes a single similar Chinese glyph.
            # Accept only a unique, same-length one-character match, then require
            # a full aligned card row and temporal confirmation in the caller.
            nearby = [value for name, value in names.items() if len(name) == len(text)
                      and sum(left != right for left, right in zip(name, text)) == 1]
            if len(nearby) == 1:
                key = nearby[0]
        if not key:
            continue
        rect = line.get("rect", {})
        x = float(rect.get("x", 0)) + float(rect.get("width", 0)) / 2
        y = float(rect.get("y", 0)) + float(rect.get("height", 0)) / 2
        if .08 * height < y < .82 * height and .05 * width < x < .95 * width:
            hits.append((key, x, y))
    rows = []
    for anchor in hits:
        row = sorted([hit for hit in hits if abs(hit[2] - anchor[2]) <= .035 * height], key=lambda hit: hit[1])
        unique = {hit[0] for hit in row}
        if len(row) in (3, 4) and len(unique) == len(row) and row[-1][1] - row[0][1] >= .28 * width:
            rows.append(row)
    if not rows:
        return []
    best = max(rows, key=lambda row: (len(row), row[-1][1] - row[0][1]))
    return [hit[0] for hit in best]


class OfferStabilizer:
    def __init__(self):
        self.pending = []
        self.confirmed = []
        self.streak = 0
        self.misses = 0

    def feed(self, offers):
        if not offers:
            self.misses += 1
            self.pending = []
            self.streak = 0
            if self.misses >= 3:
                self.confirmed = []
            return list(self.confirmed)
        self.misses = 0
        self.streak = self.streak + 1 if offers == self.pending else 1
        self.pending = list(offers)
        if self.streak >= 2:
            self.confirmed = list(offers)
        return list(self.confirmed)


def capture_game_png():
    if os.name != "nt":
        return None
    import psutil
    import win32gui
    import win32process
    from PyQt5.QtCore import QBuffer, QIODevice, QPoint
    from PyQt5.QtWidgets import QApplication
    windows = []
    def inspect(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            # The executable check prevents reading the launcher, chat, desktop or this helper.
            if psutil.Process(pid).name().casefold() == "league of legends.exe":
                left, top, right, bottom = win32gui.GetClientRect(hwnd)
                if right - left >= 640 and bottom - top >= 400:
                    windows.append(hwnd)
        except (psutil.Error, OSError):
            pass
    win32gui.EnumWindows(inspect, None)
    if len(windows) != 1:
        return None
    hwnd = windows[0]
    if win32gui.GetForegroundWindow() != hwnd:
        return None
    x, y = win32gui.ClientToScreen(hwnd, (0, 0))
    _, _, width, height = win32gui.GetClientRect(hwnd)
    # On some graphics drivers a window grab returns the visible desktop pixels.
    # Do not read a game region covered by another application or overlay window.
    for rx, ry in ((.2, .3), (.5, .3), (.8, .3), (.2, .6), (.5, .6), (.8, .6)):
        top_window = win32gui.WindowFromPoint((x + int(width * rx), y + int(height * ry)))
        if top_window != hwnd and win32gui.GetAncestor(top_window, 2) != hwnd:
            return None
    screen = QApplication.screenAt(QPoint(x + 20, y + 20))
    if screen is None:
        return None
    pixmap = screen.grabWindow(hwnd)
    if pixmap.isNull() or win32gui.GetForegroundWindow() != hwnd:
        return None
    if pixmap.width() > 1800:
        from PyQt5.QtCore import Qt
        pixmap = pixmap.scaledToWidth(1800, Qt.SmoothTransformation)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    pixmap.save(buffer, "PNG")
    return bytes(buffer.data())


def read_game_cards(png):
    if not png:
        return None
    script = Path(__file__).resolve().parents[1] / "resource" / "scripts" / "ocr_game.ps1"
    powershell = Path(os.environ.get("WINDIR", "C:/Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    with tempfile.TemporaryDirectory(prefix="seraphine-card-") as folder:
        path = Path(folder) / "cards.png"
        path.write_bytes(png)
        result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                 "-File", str(script), "-ImagePath", str(path)], capture_output=True,
                                text=True, encoding="utf-8-sig", timeout=12,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError("Windows 中文文字识别暂不可用")
    return json.loads(result.stdout)
