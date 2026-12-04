"""
ButterflyDesk v2 - real-image butterflies flying over your whole desktop,
over every window and File Explorer. Click-through, tray menu, live customization.

Use your own butterfly pictures: tray icon -> "Import butterfly images..."
Best format: PNG/WebP with transparent background, top view, wings open, head pointing UP.
(Opaque images with a plain/white background are auto-cut, but transparent PNGs look best.)

Run:    python butterfly_desk.py
Build:  build.bat   (PyInstaller -> dist\\ButterflyDesk.exe)
"""
import sys, os, math, json, random, time, shutil
from pathlib import Path

from PyQt5.QtCore import Qt, QPointF, QRect, QTimer, QUrl
from PyQt5.QtGui import (QColor, QPainter, QPainterPath, QPen, QBrush, QRadialGradient,
                         QPixmap, QCursor, QIcon, QImage, QDesktopServices,
                         qAlpha, qRed, qGreen, qBlue, qRgba)
from PyQt5.QtWidgets import (QApplication, QWidget, QDialog, QFormLayout, QSlider, QComboBox,
                             QCheckBox, QPushButton, QSystemTrayIcon, QMenu, QAction,
                             QActionGroup, QHBoxLayout, QLabel, QFileDialog)

APP_NAME = "ButterflyDesk"
CONFIG_DIR = Path(os.getenv("APPDATA", str(Path.home()))) / APP_NAME
CONFIG_PATH = CONFIG_DIR / "settings.json"
USER_IMG_DIR = CONFIG_DIR / "butterflies"
EXTS = {".png", ".webp", ".gif", ".jpg", ".jpeg", ".bmp"}
AUTO = "Auto (from image)"


def app_dir():
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


DEFAULTS = dict(count=4, size=110, speed=1.0, glow=0.9, opacity=1.0, flap=0.8,
                theme=AUTO, mode="Wander", sprites="auto", trail=True,
                click_burst=True, fps=60, autostart=False)
MODES = ["Wander", "Follow Mouse", "Perch on Active Window"]

# main, edge, glow  (main/edge only used to render the built-in butterflies)
THEMES = {
    "Monarch":     ("#ff8c1a", "#2b1200", "#ffd24d"),
    "Blue Morpho": ("#1e7bff", "#04123a", "#7fe3ff"),
    "Neon Cyber":  ("#ff2bd6", "#12002b", "#00f0ff"),
    "Sakura":      ("#ff9ec7", "#6b1237", "#ffe0ee"),
    "Emerald":     ("#18e08a", "#02281a", "#c8ff7a"),
    "Galaxy":      ("#9b5cff", "#0a0630", "#5cf0ff"),
    "Rainbow":     None,
}


# ------------------------------------------------------------------ settings
def load_cfg():
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads(CONFIG_PATH.read_text()))
    except Exception:
        pass
    return cfg


def save_cfg(cfg):
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2))
    except Exception:
        pass


def set_autostart(enabled):
    if sys.platform != "win32":
        return
    import winreg
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                         0, winreg.KEY_SET_VALUE)
    try:
        if enabled:
            if getattr(sys, "frozen", False):
                cmd = f'"{sys.executable}"'
            else:
                cmd = f'"{sys.executable.replace("python.exe", "pythonw.exe")}" "{os.path.abspath(__file__)}"'
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
    finally:
        winreg.CloseKey(key)


# ------------------------------------------------------------ windows helpers
def active_window_rect():
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    h = u.GetForegroundWindow()
    if not h or u.IsIconic(h) or not u.IsWindowVisible(h):
        return None
    buf = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(h, buf, 64)
    if buf.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return None
    r = wintypes.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    from PyQt5.QtCore import QRectF
    return QRectF(r.left, r.top, r.right - r.left, r.bottom - r.top)


def left_button_down():
    if sys.platform != "win32":
        return False
    import ctypes
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)


# -------------------------------------------------- built-in drawn butterflies
FORE = QPainterPath()
FORE.moveTo(2, -4); FORE.cubicTo(25, -78, 92, -86, 86, -34); FORE.cubicTo(84, -8, 40, 2, 2, 6); FORE.closeSubpath()
HIND = QPainterPath()
HIND.moveTo(2, 2); HIND.cubicTo(44, -4, 78, 18, 62, 52); HIND.cubicTo(50, 84, 12, 74, 2, 18); HIND.closeSubpath()
VEINS = [(2, -2, 80, -58), (2, -2, 86, -34), (2, -2, 72, -10), (2, -2, 50, -2),
         (2, 8, 62, 46), (2, 8, 42, 64), (2, 8, 22, 58), (2, 6, 66, 24)]
SPOTS = [(70, -36, 4.5), (60, -54, 3.2), (49, -64, 2.5), (46, 40, 4.2), (30, 56, 3)]


def draw_drawn_butterfly(p, main, edge, accent):
    for side in (1, -1):
        p.save()
        p.scale(side, 1)
        grad = QRadialGradient(QPointF(0, 0), 95)
        light = QColor(accent); light.setAlpha(245)
        mid = QColor(main); mid.setAlpha(240)
        dark = QColor(edge); dark.setAlpha(235)
        grad.setColorAt(0.0, light); grad.setColorAt(0.45, mid); grad.setColorAt(1.0, dark)
        pen = QPen(edge, 2.4); pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen); p.setBrush(QBrush(grad))
        p.drawPath(HIND); p.drawPath(FORE)
        vc = QColor(edge); vc.setAlpha(120)
        p.setPen(QPen(vc, 1.2))
        for x1, y1, x2, y2 in VEINS:
            p.drawLine(int(x1), int(y1), int(x2), int(y2))
        p.setPen(Qt.NoPen); p.setBrush(QColor(255, 255, 255, 225))
        for x, y, r in SPOTS:
            p.drawEllipse(QPointF(x, y), r, r)
        p.restore()
    p.setPen(Qt.NoPen)
    body = QColor(edge).darker(150)
    p.setBrush(body)
    p.drawEllipse(QPointF(0, 0), 3.6, 23)
    p.drawEllipse(QPointF(0, -25), 4.6, 4.6)
    pen = QPen(body, 1.6); pen.setCapStyle(Qt.RoundCap)
    p.setBrush(Qt.NoBrush)
    for s in (1, -1):
        path = QPainterPath(QPointF(s * 2, -28))
        path.quadTo(QPointF(s * 8, -44), QPointF(s * 14, -50))
        p.setPen(pen); p.drawPath(path)
        p.setPen(Qt.NoPen); p.setBrush(QColor(accent))
        p.drawEllipse(QPointF(s * 14, -50), 2, 2)
        p.setBrush(Qt.NoBrush)


def render_builtin(main, edge, accent):
    img = QImage(460, 460, QImage.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(230, 240); p.scale(2.4, 2.4)
    draw_drawn_butterfly(p, QColor(main), QColor(edge), QColor(accent))
    p.end()
    return img


# ------------------------------------------------------------ image handling
def has_transparency(img):
    w, h = img.width(), img.height()
    for yi in range(0, 20):
        for xi in range(0, 20):
            if qAlpha(img.pixel(min(w - 1, xi * w // 20), min(h - 1, yi * h // 20))) < 250:
                return True
    return False


def remove_background(img):
    """Cut out a plain background (colour of top-left pixel)."""
    bgc = img.pixel(0, 0)
    r0, g0, b0 = qRed(bgc), qGreen(bgc), qBlue(bgc)
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixel(x, y)
            d = max(abs(qRed(c) - r0), abs(qGreen(c) - g0), abs(qBlue(c) - b0))
            if d < 40:
                img.setPixel(x, y, 0)
            elif d < 90:
                img.setPixel(x, y, qRgba(qRed(c), qGreen(c), qBlue(c), int((d - 40) * 255 / 50)))
    return img


def crop_to_content(img):
    sm = img.scaled(128, 128, Qt.KeepAspectRatio, Qt.FastTransformation)
    sx, sy = img.width() / sm.width(), img.height() / sm.height()
    x0, y0, x1, y1 = sm.width(), sm.height(), -1, -1
    for y in range(sm.height()):
        for x in range(sm.width()):
            if qAlpha(sm.pixel(x, y)) > 24:
                x0, x1 = min(x0, x), max(x1, x)
                y0, y1 = min(y0, y), max(y1, y)
    if x1 < 0:
        return img
    rect = QRect(int(x0 * sx), int(y0 * sy), int((x1 - x0 + 1) * sx) + 1, int((y1 - y0 + 1) * sy) + 1)
    return img.copy(rect.intersected(img.rect()))


def prepare_image(img):
    img = img.convertToFormat(QImage.Format_ARGB32)
    if max(img.width(), img.height()) > 512:
        img = img.scaled(512, 512, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    if not has_transparency(img):
        img = remove_background(img)
    return crop_to_content(img)


class Sprite:
    def __init__(self, name, img):
        self.name = name
        flat = img.convertToFormat(QImage.Format_ARGB32)
        self.img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
        self.avg = self._average(flat)
        self.cache = {}

    @staticmethod
    def _average(flat):
        sm = flat.scaled(16, 16, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        r = g = b = wsum = 0
        for y in range(16):
            for x in range(16):
                c = sm.pixel(x, y)
                a = qAlpha(c)
                r += qRed(c) * a; g += qGreen(c) * a; b += qBlue(c) * a; wsum += a
        if wsum == 0:
            return QColor(255, 220, 120)
        col = QColor(int(r / wsum), int(g / wsum), int(b / wsum))
        h, s, v, _ = col.getHsvF()
        return QColor.fromHsvF(max(h, 0.0), s if s < 0.12 else max(s, 0.55), 1.0)

    def variant(self, tw):
        v = self.cache.get(tw)
        if v is None:
            if len(self.cache) > 10:
                self.cache.clear()
            th = max(8, int(self.img.height() * tw / max(1, self.img.width())))
            im = self.img.scaled(tw, th, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            half = tw // 2
            v = dict(w=tw, h=th, full=im, glow={},
                     left=QPixmap.fromImage(im.copy(0, 0, half, th)),
                     right=QPixmap.fromImage(im.copy(half, 0, tw - half, th)))
            self.cache[tw] = v
        return v


def glow_for(v, color):
    key = (color.red() >> 5, color.green() >> 5, color.blue() >> 5)
    g = v["glow"].get(key)
    if g is None:
        if len(v["glow"]) > 40:
            v["glow"].clear()
        w, h = v["w"], v["h"]
        pad = int(max(w, h) * 0.3)
        W, H = w + 2 * pad, h + 2 * pad
        img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        p.drawImage(pad, pad, v["full"])
        p.setCompositionMode(QPainter.CompositionMode_SourceIn)
        p.fillRect(img.rect(), color)
        p.end()
        for div in (10, 5):  # cheap two-pass blur
            small = img.scaled(max(4, W // div), max(4, H // div), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            img = small.scaled(W, H, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        g = QPixmap.fromImage(img)
        v["glow"][key] = g
    return g


def draw_sprite(p, v, open_, glow, gcol, op):
    p.save()
    p.scale(max(open_, 0.04), 0.9 + 0.1 * open_)  # wing flap = squash both halves toward the body
    if glow > 0:
        gpm = glow_for(v, gcol)
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        for sc, a in ((1.0, 0.7), (1.0, 0.5), (1.35, 0.5)):
            p.setOpacity(min(1.0, op * glow * a))
            gw, gh = gpm.width() * sc, gpm.height() * sc
            p.drawPixmap(int(-gw / 2), int(-gh / 2), int(gw), int(gh), gpm)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
    p.setOpacity(op)
    p.drawPixmap(QPointF(-v["left"].width(), -v["h"] / 2), v["left"])
    p.drawPixmap(QPointF(0, -v["h"] / 2), v["right"])
    p.restore()


class Library:
    def __init__(self):
        self.mine, self.builtin = [], []
        for name, t in THEMES.items():
            if t:
                self.builtin.append(Sprite(name, crop_to_content(render_builtin(*t))))
        self.reload()

    def reload(self):
        self.mine = []
        USER_IMG_DIR.mkdir(parents=True, exist_ok=True)
        readme = USER_IMG_DIR / "README.txt"
        if not readme.exists():
            readme.write_text("Put butterfly images here (PNG/WebP, transparent background, "
                              "top view, wings open, head pointing UP).\n", encoding="utf-8")
        for d in (USER_IMG_DIR, app_dir() / "butterflies"):
            if d.is_dir():
                for f in sorted(d.iterdir()):
                    if f.suffix.lower() in EXTS:
                        img = QImage(str(f))
                        if not img.isNull():
                            try:
                                self.mine.append(Sprite(f.name, prepare_image(img)))
                            except Exception:
                                pass

    def pool(self, choice):
        if choice.startswith("file:"):
            for s in self.mine:
                if s.name == choice[5:]:
                    return [s]
        if choice == "builtin":
            return self.builtin
        if choice in ("auto", "mine") and self.mine:
            return self.mine
        return self.builtin


def glow_color(cfg, b, t):
    th = cfg["theme"]
    if th == "Rainbow":
        return QColor.fromHsvF((b.hue + t * 0.05) % 1.0, 0.7, 1.0)
    if th in THEMES:
        return QColor(THEMES[th][2])
    return b.sprite.avg


# --------------------------------------------------------------- butterfly AI
class Butterfly:
    def __init__(self, W, H):
        self.pos = QPointF(random.uniform(0, W), random.uniform(0, H))
        self.vel = QPointF(random.uniform(-80, 80), random.uniform(-80, 80))
        self.phase = random.random() * 6.28
        self.flap = random.random() * 6.28
        self.wa = random.random() * 6.28
        self.angle = 0.0
        self.hue = random.random()
        self.perched = False
        self.open = 1.0
        self.sprite = None

    def update(self, dt, t, idx, n, o):
        cfg = o.cfg
        spd, size = cfg["speed"], cfg["size"]
        W, H = o.width(), o.height()
        mode = cfg["mode"]
        target, perch = None, False

        if mode == "Follow Mouse":
            c = o.cursor
            a = t * 0.9 + idx * 6.283 / n
            r = size * 0.9
            target = QPointF(c.x() + math.cos(a) * r, c.y() + math.sin(a * 1.3) * r * 0.6)
        elif mode == "Perch on Active Window" and o.perch_rect is not None:
            rc = o.perch_rect
            x = rc.left() + rc.width() * (0.15 + 0.7 * (idx + 0.5) / n)
            y = max(rc.top() - size * 0.12, size * 0.35)
            target, perch = QPointF(x, y), True

        desired = QPointF(0, 0)
        self.perched = False
        if target is not None:
            d = target - self.pos
            dist = math.hypot(d.x(), d.y())
            if dist > 1:
                s = min(spd * 280, dist * 2.2)
                desired = QPointF(d.x() / dist * s, d.y() / dist * s)
            if perch and dist < 7:
                self.perched = True
                desired = QPointF(0, 0)
        else:
            self.wa += random.uniform(-1, 1) * dt * 4
            base = spd * 110
            desired = QPointF(math.cos(self.wa) * base, math.sin(self.wa) * base)
            m = size
            if self.pos.x() < m: desired.setX(abs(desired.x()))
            if self.pos.x() > W - m: desired.setX(-abs(desired.x()))
            if self.pos.y() < m: desired.setY(abs(desired.y()))
            if self.pos.y() > H - m: desired.setY(-abs(desired.y()))
            self.wa = math.atan2(desired.y(), desired.x())

        k = min(1.0, dt * (7 if self.perched else 2.5))
        self.vel += (desired - self.vel) * k
        bob = 0 if self.perched else math.sin(t * 7 + self.phase) * 35
        self.pos += QPointF(self.vel.x() * dt, (self.vel.y() + bob) * dt)

        sp = math.hypot(self.vel.x(), self.vel.y())
        if self.perched:
            want = 0.0
        elif sp > 20:
            want = math.degrees(math.atan2(self.vel.y(), self.vel.x())) + 90
        else:
            want = self.angle
        diff = (want - self.angle + 180) % 360 - 180
        self.angle += diff * min(1.0, dt * 5)

        freq = 0.7 if self.perched else 4.5 + min(sp, 300) / 50
        self.flap += dt * 2 * math.pi * freq
        base_open = max(0.35, 1 - cfg["flap"]) if self.perched else max(0.04, 1 - cfg["flap"])
        self.open = base_open + (1 - base_open) * (0.5 + 0.5 * math.cos(self.flap))

        if cfg["trail"] and sp > 25 and random.random() < 0.9 and self.sprite:
            o.emit(self.pos, glow_color(cfg, self, t), 2)


# -------------------------------------------------------------------- overlay
def virtual_geometry():
    rect = QRect()
    for s in QApplication.screens():
        rect = rect.united(s.geometry())
    return rect


class Overlay(QWidget):
    def __init__(self, cfg, lib):
        super().__init__()
        self.cfg, self.lib = cfg, lib
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool |
                            Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        geo = virtual_geometry()
        self.setGeometry(geo)
        self.origin = geo.topLeft()
        self.cursor = QPointF(0, 0)
        self.perch_rect = None
        self.particles, self.flies = [], []
        self.t = 0.0
        self.last = time.perf_counter()
        self.mouse_was_down = False
        self.sync_count()

        self.timer = QTimer(self, timeout=self.tick); self.timer.start(int(1000 / cfg["fps"]))
        self.perch_timer = QTimer(self, timeout=self.poll_window); self.perch_timer.start(200)
        self.top_timer = QTimer(self, timeout=self.raise_); self.top_timer.start(1500)

    def sync_count(self):
        n = int(self.cfg["count"])
        while len(self.flies) < n:
            self.flies.append(Butterfly(self.width(), self.height()))
        del self.flies[n:]
        self.assign_sprites()

    def assign_sprites(self):
        pool = self.lib.pool(self.cfg["sprites"])
        for i, b in enumerate(self.flies):
            b.sprite = pool[i % len(pool)]

    def apply_cfg(self):
        self.timer.setInterval(int(1000 / self.cfg["fps"]))
        self.sync_count()

    def poll_window(self):
        if self.cfg["mode"] != "Perch on Active Window":
            self.perch_rect = None
            return
        r = active_window_rect()
        if r is not None:
            r.translate(-self.origin.x(), -self.origin.y())
        self.perch_rect = r

    def emit(self, pos, color, n):
        for _ in range(n):
            a = random.uniform(0, 6.283)
            s = random.uniform(5, 40)
            life = random.uniform(0.6, 1.3)
            self.particles.append([pos.x() + random.uniform(-6, 6), pos.y() + random.uniform(-6, 6),
                                   math.cos(a) * s, math.sin(a) * s + 10, life, life,
                                   random.uniform(1.5, 4.0), color])
        if len(self.particles) > 900:
            del self.particles[:200]

    def tick(self):
        now = time.perf_counter()
        dt = min(now - self.last, 0.05)
        self.last = now
        self.t += dt
        gp = QCursor.pos() - self.origin
        self.cursor = QPointF(gp.x(), gp.y())

        if self.cfg["click_burst"]:
            down = left_button_down()
            if down and not self.mouse_was_down:
                self.click_burst()
            self.mouse_was_down = down

        n = len(self.flies)
        for i, b in enumerate(self.flies):
            b.update(dt, self.t, i, n, self)

        alive = []
        for pt in self.particles:
            pt[4] -= dt
            if pt[4] > 0:
                pt[0] += pt[2] * dt; pt[1] += pt[3] * dt; pt[3] += 25 * dt
                alive.append(pt)
        self.particles = alive
        self.update()

    def click_burst(self):
        c = self.cursor
        self.emit(c, QColor.fromHsvF(random.random(), 0.6, 1.0), 45)
        for b in self.flies:
            d = b.pos - c
            dist = math.hypot(d.x(), d.y())
            if dist < 320:
                f = (1 - dist / 320) * 700 / max(dist, 1)
                b.vel += QPointF(d.x() * f, d.y() * f)
                b.wa = math.atan2(d.y(), d.x())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        op = self.cfg["opacity"]
        p.setOpacity(op)

        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setPen(Qt.NoPen)
        for x, y, vx, vy, life, mx, sz, col in self.particles:
            f = life / mx
            c = QColor(col); c.setAlpha(int(min(255, 90 * f * self.cfg["glow"] + 40 * f)))
            p.setBrush(c)
            p.drawEllipse(QPointF(x, y), sz * 2.2 * f, sz * 2.2 * f)
            p.setBrush(QColor(255, 255, 255, int(200 * f)))
            p.drawEllipse(QPointF(x, y), sz * 0.6 * f, sz * 0.6 * f)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)

        tw = max(32, int(round(self.cfg["size"] * 1.75 / 8)) * 8)
        for b in self.flies:
            if b.sprite is None:
                continue
            p.save()
            p.translate(b.pos)
            p.rotate(b.angle)
            draw_sprite(p, b.sprite.variant(tw), b.open, self.cfg["glow"],
                        glow_color(self.cfg, b, self.t), op)
            p.restore()
        p.end()


# --------------------------------------------------------------- settings UI
def import_images(parent, lib):
    files, _ = QFileDialog.getOpenFileNames(parent, "Choose butterfly images", "",
                                            "Images (*.png *.webp *.gif *.jpg *.jpeg *.bmp)")
    if not files:
        return False
    USER_IMG_DIR.mkdir(parents=True, exist_ok=True)
    for f in files:
        try:
            shutil.copy2(f, USER_IMG_DIR / Path(f).name)
        except Exception:
            pass
    lib.reload()
    return True


def open_folder():
    USER_IMG_DIR.mkdir(parents=True, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(USER_IMG_DIR)))


class SettingsDialog(QDialog):
    def __init__(self, cfg, lib, on_change):
        super().__init__()
        self.cfg, self.lib, self.on_change = cfg, lib, on_change
        self.setWindowTitle("ButterflyDesk - Customize")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setMinimumWidth(420)
        form = QFormLayout(self)

        self.sprite = QComboBox()
        self.sprite.currentIndexChanged.connect(lambda i: self.set("sprites", self.sprite.itemData(i)))
        form.addRow("Butterfly images", self.sprite)
        row = QHBoxLayout()
        for text, fn in (("Import images...", self.do_import), ("Open folder", open_folder),
                         ("Reload", self.do_reload)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        w = QWidget(); w.setLayout(row); row.setContentsMargins(0, 0, 0, 0)
        form.addRow(w)

        self.mode = QComboBox(); self.mode.addItems(MODES); self.mode.setCurrentText(cfg["mode"])
        self.mode.currentTextChanged.connect(lambda v: self.set("mode", v))
        form.addRow("Behavior", self.mode)

        self.theme = QComboBox(); self.theme.addItems([AUTO] + list(THEMES))
        self.theme.setCurrentText(cfg["theme"])
        self.theme.currentTextChanged.connect(lambda v: self.set("theme", v))
        form.addRow("Glow / trail color", self.theme)

        self.sliders = {}
        for key, label, lo, hi, div in (("count", "Butterflies", 1, 15, 1), ("size", "Size", 40, 280, 1),
                                        ("speed", "Speed", 2, 40, 10), ("glow", "Glow", 0, 100, 100),
                                        ("opacity", "Opacity", 20, 100, 100),
                                        ("flap", "Wing flap depth", 10, 95, 100)):
            form.addRow(label, self.make_slider(key, lo, hi, div))

        self.fps = QComboBox(); self.fps.addItems(["30", "60"]); self.fps.setCurrentText(str(cfg["fps"]))
        self.fps.currentTextChanged.connect(lambda v: self.set("fps", int(v)))
        form.addRow("Frame rate", self.fps)

        for key, label in (("trail", "Sparkle trail"), ("click_burst", "Burst + scatter on mouse click"),
                           ("autostart", "Start with Windows")):
            cb = QCheckBox(label); cb.setChecked(cfg[key])
            cb.toggled.connect(lambda v, k=key: self.set(k, v))
            form.addRow(cb)

        reset = QPushButton("Reset to defaults"); reset.clicked.connect(self.reset)
        form.addRow(reset)
        self.fill_sprites()

    def fill_sprites(self):
        self.sprite.blockSignals(True)
        self.sprite.clear()
        self.sprite.addItem("Auto (my images if any, else built-in)", "auto")
        self.sprite.addItem("Built-in drawn butterflies", "builtin")
        self.sprite.addItem(f"My images - mixed ({len(self.lib.mine)})", "mine")
        for s in self.lib.mine:
            self.sprite.addItem("  " + s.name, "file:" + s.name)
        idx = self.sprite.findData(self.cfg["sprites"])
        self.sprite.setCurrentIndex(idx if idx >= 0 else 0)
        self.sprite.blockSignals(False)

    def do_import(self):
        if import_images(self, self.lib):
            self.cfg["sprites"] = "mine"
            self.fill_sprites(); self.on_change()

    def do_reload(self):
        self.lib.reload(); self.fill_sprites(); self.on_change()

    def make_slider(self, key, lo, hi, div):
        box = QHBoxLayout()
        sl = QSlider(Qt.Horizontal); sl.setRange(lo, hi)
        sl.setValue(int(round(self.cfg[key] * div)))
        lbl = QLabel(f"{self.cfg[key]:g}"); lbl.setMinimumWidth(36)

        def changed(v):
            val = v / div if div != 1 else v
            lbl.setText(f"{val:g}")
            self.set(key, val)
        sl.valueChanged.connect(changed)
        box.addWidget(sl); box.addWidget(lbl); box.setContentsMargins(0, 0, 0, 0)
        w = QWidget(); w.setLayout(box)
        self.sliders[key] = (sl, div)
        return w

    def set(self, key, val):
        self.cfg[key] = val
        if key == "autostart":
            try:
                set_autostart(val)
            except Exception:
                pass
        self.on_change()

    def reset(self):
        self.cfg.update(DEFAULTS)
        self.mode.setCurrentText(self.cfg["mode"]); self.theme.setCurrentText(self.cfg["theme"])
        for k, (sl, div) in self.sliders.items():
            sl.setValue(int(round(self.cfg[k] * div)))
        self.fill_sprites(); self.on_change()


# ----------------------------------------------------------------------- main
def make_icon(lib):
    pm = QPixmap(64, 64); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform)
    sp = lib.pool("auto")[0]
    v = sp.variant(56)
    p.translate(32, 32)
    p.drawPixmap(QPointF(-v["left"].width(), -v["h"] / 2), v["left"])
    p.drawPixmap(QPointF(0, -v["h"] / 2), v["right"])
    p.end()
    return QIcon(pm)


def main():
    QApplication.setAttribute(Qt.AA_DisableHighDpiScaling, True)  # window coords = physical pixels
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    cfg = load_cfg()
    lib = Library()
    overlay = Overlay(cfg, lib)
    overlay.show()

    def changed():
        save_cfg(cfg); overlay.apply_cfg()

    dlg = {"w": None}

    def open_settings():
        if dlg["w"] is None:
            dlg["w"] = SettingsDialog(cfg, lib, changed)
        dlg["w"].fill_sprites()
        dlg["w"].show(); dlg["w"].raise_(); dlg["w"].activateWindow()

    def tray_import():
        if import_images(None, lib):
            cfg["sprites"] = "mine"; changed()
            if dlg["w"]:
                dlg["w"].fill_sprites()

    tray = QSystemTrayIcon(make_icon(lib), app)
    tray.setToolTip("ButterflyDesk")
    menu = QMenu()
    act_toggle = QAction("Show butterflies", menu, checkable=True, checked=True)
    act_toggle.toggled.connect(lambda v: overlay.show() if v else overlay.hide())
    menu.addAction(act_toggle)

    mode_menu = menu.addMenu("Behavior")
    grp = QActionGroup(mode_menu)
    for m in MODES:
        a = QAction(m, mode_menu, checkable=True, checked=(cfg["mode"] == m))
        a.triggered.connect(lambda _, m=m: (cfg.update(mode=m), changed()))
        grp.addAction(a); mode_menu.addAction(a)

    menu.addAction("Import butterfly images...", tray_import)
    menu.addAction("Open butterfly folder", open_folder)
    menu.addAction("Customize...", open_settings)
    menu.addSeparator()
    menu.addAction("Exit", app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda r: open_settings() if r == QSystemTrayIcon.DoubleClick else None)
    tray.show()
    msg = (f"Loaded {len(lib.mine)} of your images." if lib.mine else
           "Using built-in butterflies. Right-click the tray icon -> Import butterfly images.")
    tray.showMessage("ButterflyDesk", msg, QSystemTrayIcon.Information, 4000)
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
