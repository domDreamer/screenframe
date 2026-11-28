# -*- coding: utf-8 -*-
"""
取景框 v3.2 · macOS（Apple Silicon）版
原生菜单栏（左键弹菜单）+ Mac 标准光标 + 失活不隐藏；macOS 无公开防采集 API，设置页明确提示。
"""
import os
import sys
import time
import json
import ctypes
import threading
import traceback
import mac_native
from ctypes import wintypes as w

_BASE = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(_BASE, '_deps'),
           os.path.join(os.path.dirname(os.path.abspath(__file__)), '_deps')):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtCore import Qt, QPoint, QPointF, QRect, QRectF, QSize, Signal, QObject, QTimer
from PySide6.QtGui import (QPainter, QColor, QPen, QBrush, QIcon, QPixmap,
                           QCursor, QFont, QFontMetrics, QIntValidator, QKeySequence)
from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QPushButton,
                               QVBoxLayout, QHBoxLayout, QGridLayout, QFrame,
                               QSpinBox, QSlider, QCheckBox, QComboBox,
                               QLineEdit, QAbstractSpinBox,
                               QSystemTrayIcon,
                               QToolButton, QButtonGroup, QScrollArea,
                               QSizePolicy, QMessageBox)


class KeyCapture(QPushButton):
    """快捷键录制按钮：点击进入录制，按下组合键即写入槽位。"""
    def __init__(self, slot, label, on_capture, parent=None):
        super().__init__(label, parent)
        self.slot = slot          # 'hide' / 'settings'
        self.normal = label
        self.on_capture = on_capture
        self.recording = False
        self.setObjectName('Ghost')
        self.setCheckable(True)
        self.clicked.connect(self._begin)

    def _begin(self, _checked=False):
        self.recording = True
        self.setText('请按组合键…')
        self.setChecked(True)

    def _finish(self, text):
        self.recording = False
        self.setText(text or self.normal)
        self.setChecked(False)

    def keyPressEvent(self, e):
        if not self.recording:
            return super().keyPressEvent(e)
        k = e.key()
        if k in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta,
                 Qt.Key_Unrecognized):
            return  # 只按修饰键不算完成
        if k == Qt.Key_Escape:
            self._finish(self.normal)
            return
        mods = mac_native.qt_mods_to_carbon(int(e.modifiers()))
        kvk = mac_native.qt_key_to_kvk(k)
        if not kvk:
            self._finish(self.normal)
            return
        label = mac_native.key_label(kvk, mods)
        self._finish(label)
        self.on_capture(self.slot, kvk, mods, label)
        e.accept()


def format_hotkey(hotkey):
    return mac_native.key_label(int(hotkey['key']), int(hotkey['mods']))

APPDIR = os.path.expanduser('~/Library/Application Support/ScreenFrame')
CFG_PATH = os.path.join(APPDIR, 'config.json')
LOG_PATH = os.path.join(APPDIR, 'error.log')
QSS_PATH = os.path.join(_BASE, 'styles.qss')
ICON_ICO = os.path.join(_BASE, 'app.ico')
ICON_PATH = os.path.join(_BASE, 'icon.png')

PRODUCT = '取景框'
VERSION = '3.2'
SLOGAN = '只有主播看得见的采集边界'

DEFAULTS = {
    'x': 0, 'y': 0, 'w': 0, 'h': 0,
    'bw': 3, 'locked': False, 'visible': True,
    'color': '#16A34A', 'fill_unlocked': True, 'fill_alpha': 10, 'corner_mark': True,
    'step': 5, 'active_handle': 'rb',
    'autostart': False, 'hotkey_tip': mac_native.HOTKEY_LABEL,
    # 快捷键：用 Qt 原生键码 + 修饰键位掩码保存，支持用户自定义
    'hotkey_hide': {'key': mac_native.DEFAULT_HIDE_HOTKEY['key'],
                    'mods': mac_native.DEFAULT_HIDE_HOTKEY['mods']},
    'hotkey_settings': {'key': mac_native.DEFAULT_SETTINGS_HOTKEY['key'],
                        'mods': mac_native.DEFAULT_SETTINGS_HOTKEY['mods']},
    # 位置记忆：默认开；记录所在屏幕标识 + 该屏内的相对坐标
    'remember_pos': True,
    'screen_id': '', 'screen_rel_x': 0, 'screen_rel_y': 0,
}

HANDLES = ['lt', 't', 'rt', 'l', 'move', 'r', 'lb', 'b', 'rb']
HANDLE_NAMES = {
    'lt': '左上角', 't': '上边', 'rt': '右上角',
    'l': '左边', 'move': '整体', 'r': '右边',
    'lb': '左下角', 'b': '下边', 'rb': '右下角',
}
CURSOR_MAP = {
    'lt': Qt.SizeFDiagCursor, 'rb': Qt.SizeFDiagCursor,
    'rt': Qt.SizeBDiagCursor, 'lb': Qt.SizeBDiagCursor,
    'l': Qt.SizeHorCursor, 'r': Qt.SizeHorCursor,
    't': Qt.SizeVerCursor, 'b': Qt.SizeVerCursor,
    'move': Qt.SizeAllCursor,
}


def log(msg):
    try:
        os.makedirs(APPDIR, exist_ok=True)
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(str(msg) + '\n')
    except Exception:
        pass


class _BitmapHeader(ctypes.Structure):
    _fields_ = [('biSize', w.DWORD), ('biWidth', w.LONG), ('biHeight', w.LONG),
                ('biPlanes', w.WORD), ('biBitCount', w.WORD), ('biCompression', w.DWORD),
                ('biSizeImage', w.DWORD), ('biXPelsPerMeter', w.LONG),
                ('biYPelsPerMeter', w.LONG), ('biClrUsed', w.DWORD),
                ('biClrImportant', w.DWORD)]


class _MSG(ctypes.Structure):
    """Windows MSG，供 nativeEvent 拦截 WM_MOUSEACTIVATE 用。"""
    _fields_ = [('hwnd', w.HWND), ('message', w.UINT), ('wParam', w.WPARAM),
                ('lParam', w.LPARAM), ('time', w.DWORD), ('pt', w.POINT)]


def gdi_green_count(rect, dpr, hexcolor):
    """用系统 GDI 截屏，统计边框带内与目标颜色接近的像素数。

    这是和直播软件最接近的「系统截屏」口径；Qt 的 grabWindow 在高分屏上
    用的是逻辑坐标，会采样到错误区域，不能用来自检。
    """
    u = ctypes.WinDLL('user32', use_last_error=True)
    g = ctypes.WinDLL('gdi32', use_last_error=True)
    u.GetDC.restype = w.HDC
    u.GetDC.argtypes = [w.HWND]
    u.ReleaseDC.argtypes = [w.HWND, w.HDC]
    u.GetSystemMetrics.argtypes = [ctypes.c_int]
    g.CreateCompatibleDC.restype = w.HDC
    g.CreateCompatibleDC.argtypes = [w.HDC]
    g.CreateCompatibleBitmap.restype = w.HBITMAP
    g.CreateCompatibleBitmap.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int]
    g.SelectObject.restype = w.HGDIOBJ
    g.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
    g.BitBlt.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         w.HDC, ctypes.c_int, ctypes.c_int, w.DWORD]
    g.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p,
                            ctypes.c_void_p, w.UINT]
    g.DeleteObject.argtypes = [w.HGDIOBJ]

    sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    dc = u.GetDC(None)
    mdc = g.CreateCompatibleDC(dc)
    bm = g.CreateCompatibleBitmap(dc, sw, sh)
    old = g.SelectObject(mdc, bm)
    g.BitBlt(mdc, 0, 0, sw, sh, dc, 0, 0, 0x00CC0020)
    stride = ((sw * 3 + 3) // 4) * 4
    buf = ctypes.create_string_buffer(stride * sh)
    bih = _BitmapHeader()
    bih.biSize, bih.biWidth, bih.biHeight = 40, sw, sh
    bih.biPlanes, bih.biBitCount, bih.biSizeImage = 1, 24, stride * sh
    g.GetDIBits(mdc, bm, 0, sh, buf, ctypes.byref(bih), 0)
    g.SelectObject(mdc, old)
    g.DeleteObject(bm)
    g.DeleteObject(mdc)
    u.ReleaseDC(None, dc)

    col = QColor(hexcolor)
    tr, tg, tb = col.red(), col.green(), col.blue()
    x0 = max(0, int(rect[0] * dpr) - 4)
    y0 = max(0, int(rect[1] * dpr) - 4)
    x1 = min(sw, int((rect[0] + rect[2]) * dpr) + 4)
    y1 = min(sh, int((rect[1] + rect[3]) * dpr) + 4)
    band = max(8, int(12 * dpr))
    found = 0
    for py in range(y0, y1, 2):
        base = (sh - 1 - py) * stride
        if py < y0 + band or py >= y1 - band:
            xs = range(x0, x1, 2)
        else:
            xs = list(range(x0, min(x0 + band, x1), 2)) + \
                 list(range(max(x1 - band, x0), x1, 2))
        for px in xs:
            off = base + px * 3
            if (abs(buf[off + 2][0] - tr) <= 45 and abs(buf[off + 1][0] - tg) <= 45
                    and abs(buf[off][0] - tb) <= 45):
                found += 1
    return found


def window_affinity(hwnd):
    """macOS 没有可查询的公开防采集属性。"""
    if sys.platform == 'darwin':
        return False, 0
    try:
        u = ctypes.windll.user32
        u.GetWindowDisplayAffinity.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        val = w.DWORD(0)
        ok = u.GetWindowDisplayAffinity(w.HWND(hwnd), ctypes.byref(val))
        return bool(ok), val.value
    except Exception:
        return False, 0


def shade(hexcolor, factor):
    """同色加深/提亮：选中态用同一色系，不引入黄点这种外来颜色。"""
    c = QColor(hexcolor)
    if c.lightness() < 70:
        factor = 1.55           # 黑色系加深看不见，改为提亮
    return QColor(min(255, int(c.red() * factor)),
                  min(255, int(c.green() * factor)),
                  min(255, int(c.blue() * factor)))


def screen_identity(screen):
    """屏幕稳定标识：型号+像素尺寸，同名同尺寸时带序号，避免多屏认错。"""
    if screen is None:
        return ''
    try:
        g = screen.geometry()
        base = '%s|%dx%d' % (screen.name(), g.width(), g.height())
        screens = QApplication.screens()
        same = [s for s in screens if screen_identity_base(s) == base]
        if len(same) > 1:
            idx = same.index(screen)
            return base + '#%d' % idx
        return base
    except Exception:
        return screen.name() if screen else ''


def screen_identity_base(screen):
    g = screen.geometry()
    return '%s|%dx%d' % (screen.name(), g.width(), g.height())


def find_screen(sid):
    """按标识找屏幕；找不到（拔了屏）返回 None，由调用方回退主屏。"""
    if not sid:
        return None
    base = sid.split('#')[0]
    for s in QApplication.screens():
        if screen_identity(s) == sid:
            return s
    for s in QApplication.screens():
        if screen_identity_base(s) == base:
            return s
    return None


def load_cfg():
    c = dict(DEFAULTS)
    try:
        with open(CFG_PATH, 'r', encoding='utf-8') as f:
            c.update(json.load(f))
    except Exception:
        pass
    # 兼容老配置：缺字段补默认；快捷键字段可能被旧版写成字符串
    for key, default in (('hotkey_hide', mac_native.DEFAULT_HIDE_HOTKEY),
                         ('hotkey_settings', mac_native.DEFAULT_SETTINGS_HOTKEY)):
        v = c.get(key)
        if not isinstance(v, dict) or 'key' not in v or 'mods' not in v:
            c[key] = dict(default)
    c['hotkey_tip'] = format_hotkey(c['hotkey_hide'])  # 菜单提示跟随自定义键
    scr = QApplication.primaryScreen()
    if scr:
        g = scr.geometry()
        if not c['w'] or not c['h']:
            c['w'], c['h'] = int(g.width() * 0.30), int(g.height() * 0.42)
            c['x'], c['y'] = g.x() + (g.width() - c['w']) // 2, g.y() + (g.height() - c['h']) // 2
        c['w'] = max(40, min(c['w'], g.width()))
        c['h'] = max(40, min(c['h'], g.height()))
        # 位置记忆：默认开。找到原屏就还原到该屏的相对坐标；
        # 屏幕不在了就用最后记录的坐标回主屏（不居中，按用户口径）。
        if c.get('remember_pos', True) and c.get('screen_id'):
            target = find_screen(c['screen_id'])
            if target:
                tg = target.geometry()
                c['w'] = max(40, min(c['w'], tg.width()))
                c['h'] = max(40, min(c['h'], tg.height()))
                rx = int(c.get('screen_rel_x', 0))
                ry = int(c.get('screen_rel_y', 0))
                c['x'] = tg.x() + max(0, min(rx, tg.width() - c['w']))
                c['y'] = tg.y() + max(0, min(ry, tg.height() - c['h']))
                c['screen_id'] = screen_identity(target)
            else:
                # 原屏缺失：主屏内用最后记录的屏幕坐标，夹到主屏范围
                c['screen_id'] = screen_identity(scr)
                c['x'] = max(g.x(), min(c['x'], g.right() - c['w']))
                c['y'] = max(g.y(), min(c['y'], g.bottom() - c['h']))
                c['screen_rel_x'] = c['x'] - g.x()
                c['screen_rel_y'] = c['y'] - g.y()
        else:
            # 关闭位置记忆：居中主屏
            c['x'] = g.x() + (g.width() - c['w']) // 2
            c['y'] = g.y() + (g.height() - c['h']) // 2
            c['screen_id'] = screen_identity(scr)
    else:
        if not c['w']:
            c.update({'x': 400, 'y': 250, 'w': 900, 'h': 800})
    # 边框永远默认开：无论上次退出前是否关掉，下次启动都强制显示。
    c['visible'] = True
    return c


def save_cfg(c):
    try:
        os.makedirs(APPDIR, exist_ok=True)
        with open(CFG_PATH, 'w', encoding='utf-8') as f:
            json.dump(c, f, ensure_ascii=False, indent=2)
    except Exception:
        log(traceback.format_exc())


def _fallback_icon():
    """icon.png 缺失时的兜底：同样画四角取景框。"""
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(14, 59, 44))
    p.drawRoundedRect(0, 0, 64, 64, 14, 14)
    p.setBrush(QColor(74, 222, 128))
    t, m, a = 6, 11, 18
    for x, y, sx, sy in ((m, m, 1, 1), (64 - m, m, -1, 1),
                         (m, 64 - m, 1, -1), (64 - m, 64 - m, -1, -1)):
        p.drawRect(min(x, x + sx * a), min(y, y + t), a, t)
        p.drawRect(min(x, x + t), min(y, y + sy * a), t, a)
    p.end()
    return QIcon(pm)


def load_icon():
    """macOS 用 PNG（.ico 是 Windows 格式），Qt 会自动按显示尺寸缩放。"""
    for p in (ICON_PATH, ICON_ICO):
        ic = QIcon(p)
        if not ic.isNull():
            return ic
    return _fallback_icon()


def icon_pixmap(size):
    """按逻辑尺寸取 QIcon 帧。

    DPR 陷阱：QIcon.pixmap(QSize(n,n)) 在 DPR=1.5 时返回「物理 72px / 逻辑 48px」
    的图；原先拿 src.width()=72 去算居中偏移，却把图按逻辑 48px 画进 48px 画布，
    结果左上角被裁掉 12px，看起来就是 logo 偏上偏左。这里直接返回图标自身，
    让 QLabel 按逻辑尺寸居中显示，不再手工换算物理像素。
    """
    pm = load_icon().pixmap(QSize(size, size))
    return pm if not pm.isNull() else _fallback_icon().pixmap(QSize(size, size))


def card(title):
    f = QFrame()
    f.setObjectName('Card')
    v = QVBoxLayout(f)
    v.setContentsMargins(14, 12, 14, 14)
    v.setSpacing(9)
    t = QLabel(title)
    t.setObjectName('CardTitle')
    v.addWidget(t)
    return f, v


def row(*widgets):
    h = QHBoxLayout()
    h.setSpacing(8)
    for x in widgets:
        h.addWidget(x) if isinstance(x, QWidget) else h.addLayout(x)
    return h


class Toggle(QWidget):
    """开关控件：左边文字，右边滑块，语义比绿色方框更清楚。"""
    toggled = Signal(bool)

    def __init__(self, text):
        super().__init__()
        self._on = False
        self.setFixedHeight(26)
        self.setCursor(Qt.PointingHandCursor)
        self.lab = QLabel(text)
        self.lab.setObjectName('Field')
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        h.addWidget(self.lab, 1)
        h.addSpacing(46)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def isChecked(self):
        return self._on

    def setChecked(self, value):
        value = bool(value)
        if self._on != value:
            self._on = value
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        # 轨道 36x20，滑块 16x16，两侧各留 2px；滑块中心必须与轨道中心重合。
        # 旧代码把 drawEllipse 的「外接矩形左上角」写成了中心线 y+sh/2，
        # 造成白点整整低 4px；且开关两态左右边距不对称。
        sw, sh, d, gap = 36, 20, 16, 2
        x, y = self.width() - sw, (self.height() - sh) // 2
        p.setBrush(QColor('#16A34A' if self._on else '#D0D5DD'))
        p.drawRoundedRect(x, y, sw, sh, sh / 2.0, sh / 2.0)
        kx = x + (sw - d - gap if self._on else gap)
        ky = y + (sh - d) // 2
        p.setBrush(QColor('#FFFFFF'))
        p.drawEllipse(kx, ky, d, d)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._on = not self._on
            self.update()
            self.toggled.emit(self._on)


# ---------------------------------------------------------------- 边框窗口
class FrameWindow(QWidget):
    MIN = 40
    # v3.0：边/角命中区与用户看到的折角线对齐。旧版 16pt 太窄，
    # 折角线最长 44pt，点折角后半段或手指/触控板略偏就落到「整体」区。
    EDGE = 22
    DRAG_SLOP = 3               # 单击选中时容许的微小抖动，避免误改尺寸

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.cfg = app.cfg
        self.drag_mode = None
        self.drag_origin = QPoint()
        self.drag_geom = QRect()
        self.dragging = False
        self.drag_moved = False
        self.hover_zone = None          # 当前鼠标悬停的边/角/整体
        self.hover_pos = QPoint()       # 悬停位置（窗口内坐标），用于画操作提示
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        if sys.platform == 'darwin':
            # macOS 上 Qt.Tool 窗口默认随 App 失活而隐藏 → 点别的 App 框就消失。
            self.setAttribute(Qt.WA_MacAlwaysShowToolWindow, True)
            mac_native.keep_visible_when_inactive(self)
        self.apply_affinity()

    def nativeEvent(self, eventType, message):
        """别让 Windows 吞掉「激活窗口的那一次点击」。

        无边框置顶工具窗口在失活后第一次按下时，系统发 WM_MOUSEACTIVATE，
        Qt 默认可能返回 MA_ACTIVATEANDEAT：窗口被激活了，但鼠标按下事件被吃掉，
        表现就是「拖完一次后再点一下没反应，点两下才能拖」。
        这里强制返回 MA_ACTIVATE，让这次点击同时完成激活 + 交给 Qt 处理。
        """
        try:
            if bytes(eventType).split(b'\x00')[0] == b'windows_generic_MSG':
                ptr = message if isinstance(message, int) else ctypes.cast(message, ctypes.c_void_p).value
                msg = ctypes.cast(ptr, ctypes.POINTER(_MSG)).contents
                if msg.message == 0x0021:      # WM_MOUSEACTIVATE
                    return True, 1             # MA_ACTIVATE（不吞点击）
        except Exception:
            pass
        return super().nativeEvent(eventType, message)

    # 让屏幕采集抓不到这个窗口
    def apply_affinity(self):
        if os.environ.get('SFRAME_NO_WDA'):
            return
        try:
            if sys.platform == 'darwin':
                ok = mac_native.apply_affinity(self)
                log('mac sharingType set=%s value=%s (public capture exclusion unsupported)' %
                    (ok, mac_native.sharing_type(self)))
                return
            hwnd = int(self.winId())
            ok = ctypes.windll.user32.SetWindowDisplayAffinity(w.HWND(hwnd), 0x11)
            got, val = window_affinity(hwnd)
            log('affinity set=%s ok=%s val=0x%X' % (ok, got, val))
        except Exception:
            log('affinity: ' + traceback.format_exc())

    def set_native_transparent(self, on):
        try:
            if sys.platform == 'darwin':
                mac_native.set_ignores_mouse_events(self, on)
                return
            u = ctypes.windll.user32
            hwnd = int(self.winId())
            ex = u.GetWindowLongW(hwnd, -20)
            ex = (ex | 0x20) if on else (ex & ~0x20)
            u.SetWindowLongW(hwnd, -20, ex)
            # 改 WS_EX_TRANSPARENT 后必须通知窗口系统重建命中测试区域，
            # 否则解锁后仍可能出现「点一下才生效」的穿透残留。
            u.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020)
        except Exception:
            log('transparent: ' + traceback.format_exc())

    def apply_config(self):
        c = self.cfg
        geo = QRect(c['x'], c['y'], c['w'], c['h'])
        self.setAttribute(Qt.WA_TransparentForMouseEvents, c['locked'])
        self.set_native_transparent(c['locked'])
        self.setFocusPolicy(Qt.NoFocus if c['locked'] else Qt.StrongFocus)
        if c['visible']:
            self.show()
        else:
            self.hide()
        self.setGeometry(geo)
        self.apply_affinity()
        self.update()
        log('frame apply want=%s after=%s vis=%s dpr=%.2f' %
            (geo, self.geometry(), self.isVisible(), self.devicePixelRatioF()))

    def bw(self):
        # 解锁态与锁定态用同一粗细，之前额外 +10 导致「调到最细还是很粗」
        return max(1, int(self.cfg['bw']))

    def corner_len(self):
        """与 paintEvent 中折角线的实际长度保持一致（小框再收敛，避免互相盖住）。"""
        W, H = self.width(), self.height()
        return min(max(44, self.bw() * 12), max(20, min(W, H) // 2))

    def hit_zone(self, pos):
        W, H = self.width(), self.height()
        x, y = pos.x(), pos.y()
        if W <= 0 or H <= 0:
            return 'move'
        # 边：22pt 带；角：覆盖整条可见折角线，而不是只有角尖 16pt。
        E = min(self.EDGE, max(10, min(W, H) // 3))
        C = self.corner_len()
        cl, cr = x <= C, x >= W - C
        ct, cb = y <= C, y >= H - C
        if cl and ct: return 'lt'
        if cr and ct: return 'rt'
        if cl and cb: return 'lb'
        if cr and cb: return 'rb'
        l, r = x <= E, x >= W - E
        t, b = y <= E, y >= H - E
        if t: return 't'
        if b: return 'b'
        if l: return 'l'
        if r: return 'r'
        return 'move'

    def handle_point(self, h):
        x, y, ww, hh = self.geometry().getRect()
        if h == 'lt': return x, y
        if h == 'rt': return x + ww, y
        if h == 'lb': return x, y + hh
        if h == 'rb': return x + ww, y + hh
        if h == 't': return x + ww // 2, y
        if h == 'b': return x + ww // 2, y + hh
        if h == 'l': return x, y + hh // 2
        if h == 'r': return x + ww, y + hh // 2
        return x + ww // 2, y + hh // 2

    def paintEvent(self, _):
        c = self.cfg
        W, H = self.width(), self.height()
        bw = self.bw()
        col = QColor(c['color'])
        sel = shade(c['color'], 0.58)
        # 虚线 = 当前可被鼠标/方向键控制；锁定态不显示选中态。
        active = c.get('active_handle', 'rb') if not c['locked'] else None
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        alpha = max(0, min(100, int(c.get('fill_alpha', 10)))) * 255 // 100
        if not c['locked'] and c['fill_unlocked'] and alpha and not self.dragging:
            p.fillRect(QRect(0, 0, W, H), QColor(col.red(), col.green(), col.blue(), alpha))

        # 未选中的边保持实线；选中的那条边空出来，下面用同色虚线重画。
        if active != 't': p.fillRect(QRect(0, 0, W, bw), col)
        if active != 'b': p.fillRect(QRect(0, H - bw, W, bw), col)
        if active != 'l': p.fillRect(QRect(0, 0, bw, H), col)
        if active != 'r': p.fillRect(QRect(W - bw, 0, bw, H), col)

        C, T = max(44, bw * 12), max(4, bw * 2)
        corners = (('lt', True, True), ('rt', False, True),
                   ('lb', True, False), ('rb', False, False))
        if c['corner_mark']:
            for name, left, top in corners:
                if name == active:      # 选中的角留空，下面只画它自己的虚线
                    continue
                xv = 0 if left else W - T
                yv = 0 if top else H - C
                xh = 0 if left else W - C
                yh = 0 if top else H - T
                p.fillRect(QRect(xv, yv, T, C), col)   # 竖向折角
                p.fillRect(QRect(xh, yh, C, T), col)   # 横向折角

        def dashed_pen(width):
            pen = QPen(sel, width, Qt.DashLine)
            pen.setDashPattern((10.0 / width, 6.0 / width))
            pen.setCapStyle(Qt.RoundCap)
            return pen

        if active in ('lt', 'rt', 'lb', 'rb'):
            # 只把选中的那个角变虚线，其余三个角保持实线。
            pw = max(3, bw + 2)
            p.setPen(dashed_pen(pw))
            left = active in ('lt', 'lb')
            top = active in ('lt', 'rt')
            ax = pw / 2.0 if left else W - pw / 2.0
            ay = pw / 2.0 if top else H - pw / 2.0
            sx, sy = (1 if left else -1), (1 if top else -1)
            p.drawLine(QPointF(ax, ay), QPointF(ax + sx * C, ay))
            p.drawLine(QPointF(ax, ay), QPointF(ax, ay + sy * C))
            p.setPen(Qt.NoPen)
        elif active in ('t', 'b', 'l', 'r'):
            pw = max(3, bw + 2)
            p.setPen(dashed_pen(pw))
            o = pw / 2.0
            if active == 't':   p.drawLine(QPointF(0, o), QPointF(W, o))
            elif active == 'b': p.drawLine(QPointF(0, H - o), QPointF(W, H - o))
            elif active == 'l': p.drawLine(QPointF(o, 0), QPointF(o, H))
            else:               p.drawLine(QPointF(W - o, 0), QPointF(W - o, H))
            p.setPen(Qt.NoPen)

        # 非锁定态常驻双行信息：托盘同款白底圆角卡，灰色文字，完整不省略。
        if not c['locked']:
            labels = ('取景坐标', '取景尺寸')
            values = ('X %d   Y %d' % (self.x(), self.y()), '%d × %d' % (W, H))
            if W >= 260 and H >= 100:
                # 用 painter 自己的字体度量，空间不足只缩小字号，绝不用省略号。
                for lsz, vsz in ((13, 14), (12, 13), (11, 12), (10, 11), (9, 10)):
                    fl = QFont(); fl.setPointSize(lsz)
                    fv = QFont(); fv.setPointSize(vsz)
                    p.setFont(fl); ml = p.fontMetrics()
                    p.setFont(fv); mv = p.fontMetrics()
                    lw = max(ml.horizontalAdvance(s) for s in labels)
                    vw = max(mv.horizontalAdvance(s) for s in values)
                    tw, th = lw + vw + 88, 80
                    if tw <= W - 20 and th <= H - 20:
                        break
                tw, th = min(tw, W - 16), min(th, H - 16)
                tx, ty = (W - tw) // 2, (H - th) // 2
                p.setPen(QPen(QColor('#E6EBF2'), 1))
                p.setBrush(QColor(255, 255, 255, 248))
                p.drawRoundedRect(QRectF(tx + 0.5, ty + 0.5, tw - 1, th - 1), 10, 10)
                lx, vx = tx + 24, tx + 24 + lw + 18
                vwid = max(20, tx + tw - 24 - vx)
                for i in (0, 1):
                    ry = ty + 13 + i * 30
                    p.setFont(fl); p.setPen(QColor('#98A2B3'))   # 名称：浅灰
                    p.drawText(QRect(lx, ry, lw + 6, 26), Qt.AlignLeft | Qt.AlignVCenter,
                               labels[i])
                    p.setFont(fv); p.setPen(QColor('#667085'))   # 数值：中灰，不加粗
                    p.drawText(QRect(vx, ry, vwid, 26), Qt.AlignLeft | Qt.AlignVCenter,
                               values[i])
            elif W >= 110 and H >= 56:
                # 很小的框：两行紧凑显示，仍然是白卡灰字、不省略。
                for sz in (11, 10, 9, 8):
                    f = QFont(); f.setPointSize(sz)
                    p.setFont(f); fm = p.fontMetrics()
                    tw = max(fm.horizontalAdvance(s) for s in values) + 26
                    th = 44
                    if tw <= W - 12 and th <= H - 12:
                        break
                tw, th = min(tw, W - 12), min(th, H - 12)
                tx, ty = (W - tw) // 2, (H - th) // 2
                p.setPen(QPen(QColor('#E6EBF2'), 1))
                p.setBrush(QColor(255, 255, 255, 248))
                p.drawRoundedRect(QRectF(tx + 0.5, ty + 0.5, tw - 1, th - 1), 10, 10)
                p.setFont(f); p.setPen(QColor('#667085'))
                for i in (0, 1):
                    p.drawText(QRect(tx + 13, ty + 2 + i * 20, tw - 26, 20),
                               Qt.AlignCenter, values[i])

        # 悬停提示画在防采集窗口内部：托盘同款白底圆角卡 + 绿字标题，无阴影。
        if not c['locked'] and not self.dragging and self.hover_zone and W >= 100 and H >= 70:
            z = self.hover_zone
            if z in ('lt', 'rt', 'lb', 'rb'):
                title = '%s · 拖动缩放' % HANDLE_NAMES[z]
            elif z in ('t', 'b'):
                title = '%s · 拖动调整高度' % HANDLE_NAMES[z]
            elif z in ('l', 'r'):
                title = '%s · 拖动调整宽度' % HANDLE_NAMES[z]
            else:
                title = '框内 · 拖动移动位置'
            tip = ('单击选中后，↑ ↓ ← → 可微调' if z != 'move'
                   else '选中边或角后，↑ ↓ ← → 可微调')
            for lsz, ssz in ((10, 9), (9, 8), (8, 8)):
                ft = QFont(); ft.setPointSize(lsz); ft.setBold(True)
                fs = QFont(); fs.setPointSize(ssz)
                p.setFont(ft); mt = p.fontMetrics()
                p.setFont(fs); ms = p.fontMetrics()
                tw = max(mt.horizontalAdvance(title), ms.horizontalAdvance(tip)) + 36
                th = 56
                if tw <= W - 12 and th <= H - 12:
                    break
            tw, th = min(tw, W - 12), min(th, H - 12)
            hx, hy = self.hover_pos.x() + 16, self.hover_pos.y() + 16
            if hx + tw > W - 6: hx = self.hover_pos.x() - tw - 16
            if hy + th > H - 6: hy = self.hover_pos.y() - th - 16
            hx = max(6, min(hx, W - tw - 6))
            hy = max(6, min(hy, H - th - 6))
            p.setPen(QPen(QColor('#E6EBF2'), 1))
            p.setBrush(QColor(255, 255, 255, 250))
            p.drawRoundedRect(QRectF(hx + 0.5, hy + 0.5, tw - 1, th - 1), 10, 10)
            p.setFont(ft); p.setPen(QColor('#15803D'))
            p.drawText(QRect(hx + 18, hy + 5, tw - 36, 24), Qt.AlignLeft | Qt.AlignVCenter,
                       title)
            p.setFont(fs); p.setPen(QColor('#667085'))
            p.drawText(QRect(hx + 18, hy + 29, tw - 36, 22), Qt.AlignLeft | Qt.AlignVCenter,
                       tip)
        p.end()

    def mousePressEvent(self, e):
        if self.cfg['locked']:
            return
        if e.button() == Qt.RightButton:
            # v3.1：Mac 用系统原生 NSMenu（磨砂/阴影/圆角统一）；
            # 非 Mac 仍用原来的自绘菜单。
            if sys.platform == 'darwin':
                mac_native.pop_native_menu()
            else:
                self.app.menu.show_at(e.globalPosition().toPoint())
            e.accept()
            return
        if e.button() != Qt.LeftButton:
            return
        self.setFocus()
        # 不调用 activateWindow()：它会先把焦点/层级切换吃掉第一次点击，
        # 表现为「必须点两下才能拖动」。整框区域一律直接可拖。
        z = self.hit_zone(e.position().toPoint())
        # v3.2 修复：点中间任意区域（非四边四角）即选中整个框，
        # 方向键改为移动整框。原来只有点边/角才切换目标，点中间仍留在旧线。
        self.cfg['active_handle'] = z
        self.drag_mode = z
        self.dragging = False       # v3.0：先按「单击选中」处理，超过死区才真正拖动
        self.drag_moved = False
        self.hover_zone = None
        # 用鼠标事件自带的全局坐标，不用 QCursor.pos() 快照：
        # 重绘/事件重入时快照可能已经过期，会造成拖动位移突然跳很远。
        self.drag_origin = e.globalPosition().toPoint()
        self.drag_geom = QRect(self.geometry())
        self.grabMouse()                    # 光标移出窗口也能继续拖
        log('drag press zone=%s local=%s at=%s geom=%s' %
            (z, e.position().toPoint(), self.drag_origin, self.drag_geom))
        self.app.refresh_from_frame(save=False)
        self.update()

    def _apply_cursor(self, zone, dragging=False):
        """按平台设置光标：macOS 用 AppKit 系统光标，Windows 用 Qt 光标。"""
        if sys.platform == 'darwin':
            # 设置页开着时不再改全局光标：框用的是系统级 NSCursor.set()，
            # 会让鼠标移到设置页后仍显示框的手型光标，像「焦点还在框里」。
            try:
                if self.app.settings.isVisible() and not dragging:
                    return
            except Exception:
                pass
            mac_native.set_cursor(zone or 'move', dragging=dragging)
        else:
            self.setCursor(CURSOR_MAP.get(zone or 'move', Qt.ArrowCursor))

    def _reset_cursor(self):
        if sys.platform == 'darwin':
            mac_native.reset_cursor()
        else:
            self.unsetCursor()

    def mouseMoveEvent(self, e):
        if self.drag_mode:
            self._apply_cursor(self.drag_mode, dragging=True)
            g = e.globalPosition().toPoint() - self.drag_origin
            # v3.0：单击边/角只选中，不因几像素抖动改尺寸；
            # 超过死区后才进入真正的拖动/缩放。
            if not self.drag_moved:
                if max(abs(g.x()), abs(g.y())) < self.DRAG_SLOP:
                    return
                self.drag_moved = True
                self.dragging = True
            x, y, ww, hh = self.drag_geom.getRect()
            m = self.drag_mode
            if m == 'move':
                x, y = x + g.x(), y + g.y()
            else:
                l, t, r, b = x, y, x + ww, y + hh
                if 'l' in m: l += g.x()
                if 'r' in m: r += g.x()
                if 't' in m: t += g.y()
                if 'b' in m: b += g.y()
                if r - l < self.MIN:
                    if 'l' in m: l = r - self.MIN
                    else: r = l + self.MIN
                if b - t < self.MIN:
                    if 't' in m: t = b - self.MIN
                    else: b = t + self.MIN
                x, y, ww, hh = l, t, r - l, b - t
            self.setGeometry(x, y, ww, hh)
            # 顶层窗口「平移」时系统只搬位图不发 WM_PAINT，文字会停在旧数字；
            # 强制重绘才能让拖动时的坐标也一格一格实时变化。
            self.repaint()
            return
        pos = e.position().toPoint()
        z = self.hit_zone(pos)
        if z != self.hover_zone or pos != self.hover_pos:
            self.hover_zone = z
            self.hover_pos = pos
            self._apply_cursor(z)
            self.update()
        else:
            self._apply_cursor(z)

    def mouseReleaseEvent(self, e):
        if self.drag_mode:
            log('drag release mode=%s moved=%s geom=%s' %
                (self.drag_mode, self.drag_moved, self.geometry()))
            self.drag_mode = None
            self.dragging = False
            self.drag_moved = False
            if self.mouseGrabber() is self:
                self.releaseMouse()
            self.sync_cfg()
            self.app.refresh_from_frame(save=True)
            p = self.mapFromGlobal(QCursor.pos())
            self.hover_pos = p
            self.hover_zone = self.hit_zone(p) if self.geometry().contains(QCursor.pos()) else None
            self.update()

    def contextMenuEvent(self, e):
        # 个别情况下只派发 contextMenuEvent 而没有右键 press，做兜底。
        if not self.cfg['locked']:
            if sys.platform == 'darwin':
                mac_native.pop_native_menu()
            elif not self.app.menu.isVisible():
                self.app.menu.show_at(QCursor.pos())
        e.accept()

    def leaveEvent(self, _):
        if not self.drag_mode:
            self._reset_cursor()
        if self.hover_zone:
            self.hover_zone = None
            self.update()

    def keyPressEvent(self, e):
        if self.cfg['locked']:
            return
        k = e.key()
        if k == Qt.Key_Escape:
            self.clearFocus()
            return
        if k not in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right):
            return
        step = self.cfg['step'] * (10 if (e.modifiers() & Qt.ShiftModifier) else 1)
        self.nudge(k, step)
        e.accept()

    def nudge(self, k, step):
        dx = dy = 0
        if k == Qt.Key_Up: dy = -step
        elif k == Qt.Key_Down: dy = step
        elif k == Qt.Key_Left: dx = -step
        elif k == Qt.Key_Right: dx = step
        h = self.cfg['active_handle']
        x, y, ww, hh = self.geometry().getRect()
        if h == 'move':
            x, y = x + dx, y + dy
        elif h in ('lt', 'rt', 'lb', 'rb'):
            cx = x + (ww if h in ('rt', 'rb') else 0)
            cy = y + (hh if h in ('lb', 'rb') else 0)
            cx, cy = cx + dx, cy + dy
            if h == 'lt':   nx, ny, nw, nh = cx, cy, x + ww - cx, y + hh - cy
            elif h == 'rt': nx, ny, nw, nh = x, cy, cx - x, y + hh - cy
            elif h == 'lb': nx, ny, nw, nh = cx, y, x + ww - cx, cy - y
            else:           nx, ny, nw, nh = x, y, cx - x, cy - y
            if nw < self.MIN or nh < self.MIN:
                return
            x, y, ww, hh = nx, ny, nw, nh
        elif h == 't':
            y, hh = y + dy, hh - dy
        elif h == 'b':
            hh += dy
        elif h == 'l':
            x, ww = x + dx, ww - dx
        elif h == 'r':
            ww += dx
        if ww < self.MIN or hh < self.MIN:
            return
        self.setGeometry(x, y, ww, hh)
        self.sync_cfg()
        self.app.refresh_from_frame(save=True)

    def sync_cfg(self):
        g = self.geometry()
        self.cfg.update({'x': g.x(), 'y': g.y(), 'w': g.width(), 'h': g.height()})
        # 位置记忆：记录所在屏幕标识 + 该屏内相对坐标（多屏时按屏还原）
        scr = self.screenAtCenter()
        if scr:
            sg = scr.geometry()
            self.cfg['screen_id'] = screen_identity(scr)
            self.cfg['screen_rel_x'] = g.x() - sg.x()
            self.cfg['screen_rel_y'] = g.y() - sg.y()

    def screenAtCenter(self):
        """返回窗口中心点所在屏幕；多屏时用中心判定，避免跨屏窗口认错屏。"""
        g = self.geometry()
        p = QPoint(g.x() + g.width() // 2, g.y() + g.height() // 2)
        try:
            return QApplication.screenAt(p) or self.screen() or QApplication.primaryScreen()
        except Exception:
            return QApplication.primaryScreen()

    def focus_for_keys(self):
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFocus()
        self.activateWindow()


# ---------------------------------------------------------------- 托盘菜单
class ModernMenu(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        root = QWidget(self)
        root.setObjectName('MenuRoot')
        root.setAttribute(Qt.WA_StyledBackground, True)
        # 不放大任何阴影：QGraphicsDropShadowEffect 按矩形外接框投影，
        # 在取景框背景上会露出直角深色块；托盘和框内右键保持同一张干净白卡。
        outer = QVBoxLayout(self)
        # 不留透明外边距：否则取景框背景会从菜单四周透出来，
        # 看起来像一圈直角的深色阴影。托盘与框内右键共用这一张卡。
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(9, 11, 9, 9)
        v.setSpacing(2)

        self.title = QLabel(PRODUCT)
        self.title.setObjectName('MenuTitle')
        self.status = QLabel('')
        self.status.setObjectName('MenuStatus')
        v.addWidget(self.title)
        v.addWidget(self.status)
        v.addSpacing(5)
        v.addWidget(self.sep())

        self.btn_visible = self.add_item(v, '显示 / 隐藏', mac_native.HOTKEY_LABEL, '#16A34A',
                                         self.app.toggle_visible)
        self.btn_lock = self.add_item(v, '锁定位置', '', '#F59E0B',
                                      self.app.toggle_lock)
        self.add_item(v, '打开设置', '', '#3B82F6', self.app.open_settings)
        v.addSpacing(3)
        v.addWidget(self.sep())
        hint = QLabel('边框粗细')
        hint.setObjectName('MenuStatus')
        hint.setContentsMargins(10, 4, 0, 2)
        v.addWidget(hint)
        hb = QHBoxLayout()
        hb.setSpacing(5)
        self.bw_buttons = []
        for val, name in ((2, '细'), (3, '中'), (5, '粗')):
            b = QToolButton()
            b.setText(name)
            b.setCheckable(True)
            b.setObjectName('Handle')
            b.setFixedHeight(26)
            b.clicked.connect(lambda _, v=val: self.app.set_bw(v))
            hb.addWidget(b)
            self.bw_buttons.append((val, b))
        hw = QWidget(); hw.setLayout(hb)
        hw.setContentsMargins(7, 0, 7, 4)
        v.addWidget(hw)
        v.addWidget(self.sep())
        tip = QLabel('解锁定后点边框的角，再用方向键微调')
        tip.setObjectName('MenuStatus')
        tip.setContentsMargins(10, 3, 0, 5)
        v.addWidget(tip)
        self.add_item(v, '退出', '', '#EF4444', self.app.quit, danger=True)
        self.setFixedWidth(238)

    def sep(self):
        f = QFrame()
        f.setObjectName('MenuSep')
        f.setFixedHeight(1)
        return f

    def add_item(self, layout, text, key, color, cb, danger=False):
        b = QPushButton()
        b.setObjectName('MenuDanger' if danger else 'MenuItem')
        b.setFixedHeight(36)
        b.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(b)
        h.setContentsMargins(11, 0, 11, 0)
        h.setSpacing(9)
        dot = QLabel()
        dot.setFixedSize(8, 8)
        dot.setStyleSheet('background:%s;border-radius:4px;' % color)
        lab = QLabel(text)
        lab.setStyleSheet('font-size:12px;color:#344054;background:transparent;')
        h.addWidget(dot)
        h.addWidget(lab)
        h.addStretch(1)
        if key:
            k = QLabel(key)
            k.setObjectName('MenuKey')
            k.setStyleSheet('font-size:10px;color:#98A2B3;background:transparent;')
            h.addWidget(k)
        def _on_clicked(_checked=False, _cb=cb):
            try:
                _cb()
            finally:
                # 旧写法 (cb(), self.hide()) 在 cb 抛异常时不会隐藏菜单，
                # 表现为「点退出没反应」。先执行回调，无论成功失败都收菜单。
                self.hide()
        b.clicked.connect(_on_clicked)
        layout.addWidget(b)
        return b, lab

    def refresh(self):
        c = self.app.cfg
        self.btn_visible[1].setText('隐藏边框' if c['visible'] else '显示边框')
        self.btn_lock[1].setText('解除锁定' if c['locked'] else '锁定位置')
        self.status.setText('%d × %d px  ·  %s' %
                            (c['w'], c['h'], '已锁定' if c['locked'] else '可编辑'))
        for val, b in self.bw_buttons:
            b.setChecked(c['bw'] == val)

    def show_at(self, pos, align='left'):
        self.refresh()
        self.adjustSize()
        # 多屏：菜单弹出在鼠标所在屏幕内，不再按主屏边界钳制。
        scr = QApplication.screenAt(pos) or QApplication.primaryScreen()
        g = scr.availableGeometry()
        x = pos.x() if align != 'right' else pos.x() - self.width()
        x = min(max(g.left() + 6, x), g.right() - self.width() - 6)
        y = min(pos.y(), g.bottom() - self.height() - 6)
        self.move(max(g.left() + 6, x), max(g.top() + 6, y))
        self.show()
        self.raise_()
        self.activateWindow()


# ---------------------------------------------------------------- 设置页
class SettingsWindow(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.cfg = app.cfg
        self.loading = True
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle(PRODUCT + ' · 设置')
        self.setWindowIcon(load_icon())
        self.setFixedSize(700, 730)
        # 显式箭头光标：取景框用系统级 NSCursor.set() 改全局光标，
        # 若不在这里兜底，鼠标从框移进设置页会继续显示框的手型/调整光标，
        # 看起来像「焦点还在框里」，必须点一下才恢复。子控件各自的
        # 手型/输入光标会覆盖这里，不受影响。
        self.setCursor(Qt.ArrowCursor)
        self.drag_origin = None
        root = QWidget(self)
        root.setObjectName('Root')
        root.setAttribute(Qt.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.addWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.title_bar())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName('Content')
        cv = QVBoxLayout(content)
        cv.setContentsMargins(20, 4, 20, 12)
        cv.setSpacing(12)
        cv.addWidget(self.card_display())
        cv.addWidget(self.card_geometry())
        cv.addWidget(self.card_nudge())
        cv.addWidget(self.card_behavior())
        cv.addWidget(self.card_capture())
        cv.addStretch(1)
        scroll.setWidget(content)
        v.addWidget(scroll, 1)

        foot = QFrame()
        foot.setObjectName('Foot')
        fh = QHBoxLayout(foot)
        fh.setContentsMargins(18, 11, 18, 11)
        lab = QLabel('所有改动即时生效并自动保存')
        lab.setObjectName('Hint')
        fh.addWidget(lab)
        fh.addStretch(1)
        b_reset = QPushButton('恢复默认')
        b_reset.setObjectName('Ghost')
        b_reset.setMinimumWidth(96)
        b_reset.clicked.connect(self.reset_default)
        fh.addWidget(b_reset)
        b_ok = QPushButton('完成')
        b_ok.setObjectName('Primary')
        b_ok.setMinimumWidth(96)
        b_ok.clicked.connect(self.hide)
        fh.addWidget(b_ok)
        v.addWidget(foot)
        self.refresh()
        self.loading = False

    def title_bar(self):
        bar = QWidget()
        bar.setFixedHeight(56)
        h = QHBoxLayout(bar)
        h.setContentsMargins(20, 8, 12, 8)
        h.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icon_pixmap(32))
        ic.setFixedSize(32, 32)
        ic.setAlignment(Qt.AlignCenter)
        t = QLabel(PRODUCT)
        t.setObjectName('Title')
        s = QLabel('v' + VERSION + '  ·  设置')
        s.setObjectName('SubTitle')
        h.addWidget(ic)
        h.addWidget(t)
        h.addWidget(s)
        h.addStretch(1)
        bmin = QPushButton('—')
        bmin.setObjectName('WinBtn')
        bmin.setFixedSize(30, 30)
        bmin.clicked.connect(self.hide)
        bclose = QPushButton('×')
        bclose.setObjectName('WinBtnClose')
        bclose.setFixedSize(30, 30)
        bclose.clicked.connect(self.hide)
        h.addWidget(bmin)
        h.addWidget(bclose)
        return bar

    def showEvent(self, e):
        # 设置页打开：临时显示 Dock 图标，让用户知道程序在运行。
        super().showEvent(e)
        mac_native.set_dock_icon(True)

    def hideEvent(self, e):
        # 设置页关闭或最小化收起：Dock 图标随之消失，只留菜单栏图标。
        super().hideEvent(e)
        mac_native.set_dock_icon(False)

    def mousePressEvent(self, e):
        if e.position().y() < 60 and e.button() == Qt.LeftButton:
            self.drag_origin = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.SizeAllCursor)

    def mouseMoveEvent(self, e):
        if self.drag_origin:
            self.move(e.globalPosition().toPoint() - self.drag_origin)

    def mouseReleaseEvent(self, _):
        self.drag_origin = None
        self.unsetCursor()

    def keyPressEvent(self, e):
        if e.key() not in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right):
            super().keyPressEvent(e)
            return
        fw = QApplication.focusWidget()
        if isinstance(fw, (QSpinBox, QLineEdit, QComboBox, QSlider)):
            super().keyPressEvent(e)
            return
        step = self.cfg['step'] * (10 if (e.modifiers() & Qt.ShiftModifier) else 1)
        self.app.frame.nudge(e.key(), step)
        e.accept()

    # ---- 显示 ----
    def card_display(self):
        f, v = card('显示')
        self.cb_visible = Toggle('显示彩色边框')
        self.cb_lock = Toggle('锁定位置（鼠标穿透、不可拖动）')
        self.cb_fill = Toggle('未锁定时显示淡色范围填充')
        self.cb_corner = Toggle('显示四角定位折角线')
        for c in (self.cb_visible, self.cb_lock, self.cb_fill, self.cb_corner):
            c.toggled.connect(self.changed)
            v.addWidget(c)

        # 所有数值控件统一：左侧标签 76px / 中间滑块 / 右侧同款输入框式数值盒
        def slider_row(label, lo, hi):
            h = QHBoxLayout()
            h.setSpacing(10)
            lab = QLabel(label)
            lab.setObjectName('Field')
            lab.setFixedWidth(76)
            sld = QSlider(Qt.Horizontal)
            sld.setRange(lo, hi)
            sld.setFixedHeight(34)
            sld.valueChanged.connect(self.changed)
            box = QLabel()
            box.setObjectName('ValueBox')
            box.setFixedSize(64, 34)
            box.setAlignment(Qt.AlignCenter)
            h.addWidget(lab)
            h.addWidget(sld, 1)
            h.addWidget(box)
            v.addLayout(h)
            return sld, box

        self.sld_bw, self.lbl_bw = slider_row('边框粗细', 1, 8)
        self.sld_alpha, self.lbl_alpha = slider_row('填充透明度', 0, 60)

        r2 = QHBoxLayout()
        r2.setSpacing(10)
        lab2 = QLabel('边框颜色')
        lab2.setObjectName('Field')
        lab2.setFixedWidth(76)
        self.color_buttons = []
        for hexv in ('#16A34A', '#0EA5E9', '#F59E0B', '#EF4444', '#8B5CF6', '#111827'):
            pm = QPixmap(18, 18)
            pm.fill(QColor(hexv))
            b = QToolButton()
            b.setObjectName('Swatch')
            b.setIcon(QIcon(pm))
            b.setIconSize(QSize(18, 18))
            b.setFixedSize(34, 34)
            b.setCheckable(True)
            b.setToolTip(hexv)
            b.clicked.connect(lambda _, c=hexv: self.set_color(c))
            r2.addWidget(b)
            self.color_buttons.append((hexv, b))
        r2.addStretch(1)
        v.addLayout(r2)
        return f

    def set_color(self, hexv):
        if self.loading:
            return
        self.cfg['color'] = hexv
        self.refresh()
        self.app.apply_all()

    # ---- 位置尺寸 ----
    def card_geometry(self):
        f, v = card('位置与尺寸')
        g = QHBoxLayout()
        g.setSpacing(22)
        self.spin = {}
        for items in ((('x', 'X 坐标'), ('y', 'Y 坐标')),
                      (('w', '宽度'), ('h', '高度'))):
            sub = QGridLayout()
            sub.setVerticalSpacing(10)
            sub.setHorizontalSpacing(10)
            for row, (key, name) in enumerate(items):
                lab = QLabel(name)
                lab.setObjectName('Field')
                lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                lab.setFixedWidth(58)
                sb = QLineEdit()
                sb.setValidator(QIntValidator(0, 10000, self))
                sb.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                sb.setFixedSize(184, 34)
                sb.textChanged.connect(self.changed)
                sub.addWidget(lab, row, 0)
                sub.addWidget(sb, row, 1)
                self.spin[key] = sb
            g.addLayout(sub)
        g.insertStretch(0, 1)
        g.addStretch(1)
        v.addLayout(g)
        hint = QLabel('数字框可直接输入精确值；也可以直接在屏幕上拖动边框。')
        hint.setObjectName('Hint')
        hint.setMinimumWidth(1)
        hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        v.addWidget(hint)
        return f

    # ---- 键盘微调 ----
    def card_nudge(self):
        f, v = card('键盘微调')
        hint = QLabel('先点边框的某个角或边（或在下面选中），然后按 ↑ ↓ ← → 微调。Shift + 方向键 = 10 倍步长。')
        hint.setObjectName('Hint')
        hint.setWordWrap(True)
        hint.setMinimumWidth(1)
        hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        v.addWidget(hint)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        self.handle_group = QButtonGroup(self)
        self.handle_group.setExclusive(True)
        labels = {'lt': '↖', 't': '↑', 'rt': '↗', 'l': '←', 'move': '✥', 'r': '→',
                  'lb': '↙', 'b': '↓', 'rb': '↘'}
        self.handle_buttons = {}
        for i, h in enumerate(HANDLES):
            b = QToolButton()
            b.setText(labels[h])
            b.setToolTip(HANDLE_NAMES[h])
            b.setCheckable(True)
            b.setObjectName('Segment')
            b.setFixedSize(52, 34)
            b.clicked.connect(lambda _, hh=h: self.set_handle(hh))
            grid.addWidget(b, i // 3, i % 3)
            self.handle_group.addButton(b)
            self.handle_buttons[h] = b
        gw = QWidget(); gw.setLayout(grid)
        gw.setFixedWidth(172)
        v.addWidget(gw, 0, Qt.AlignCenter)
        r = QHBoxLayout()
        r.setSpacing(10)
        lab = QLabel('每次步长')
        lab.setObjectName('Field')
        lab.setFixedWidth(76)
        self.step_buttons = []
        sg = QButtonGroup(self)
        sg.setExclusive(True)
        for val, name in ((1, '1 px'), (2, '2 px'), (5, '5 px'), (10, '10 px')):
            b = QToolButton()
            b.setText(name)
            b.setCheckable(True)
            b.setObjectName('Segment')
            b.setFixedSize(56, 34)
            # 修复原 bug：步长按钮此前没绑定信号，点击只改了按钮外观，
            # 没写进 cfg；选中线时 refresh 又按旧值刷回，表现为跳回 5px。
            b.clicked.connect(lambda _, vv=val: self.set_step(vv))
            sg.addButton(b)
            r.addWidget(b)
            self.step_buttons.append((val, b))
        r.addStretch(1)
        v.addLayout(r)
        return f

    def set_step(self, val):
        if self.loading:
            return
        self.cfg['step'] = val
        self.app.apply_all()

    def set_handle(self, h):
        if self.loading:
            return
        self.cfg['active_handle'] = h
        self.refresh()
        self.app.apply_all()

    # ---- 行为 ----
    def card_behavior(self):
        f, v = card('行为')
        self.cb_autostart = Toggle('开机自动启动')
        self.cb_autostart.toggled.connect(self.changed)
        v.addWidget(self.cb_autostart)

        self.cb_remember = Toggle('记住上次打开位置')
        self.cb_remember.toggled.connect(self.changed)
        v.addWidget(self.cb_remember)
        self.lbl_pos = QLabel('')
        self.lbl_pos.setObjectName('Hint')
        self.lbl_pos.setContentsMargins(8, 0, 0, 0)
        v.addWidget(self.lbl_pos)

        r1 = QHBoxLayout()
        lab1 = QLabel('显示 / 隐藏快捷键')
        lab1.setObjectName('Field')
        self.key_hide = KeyCapture('hide', '', self.on_capture)
        r1.addWidget(lab1); r1.addStretch(1); r1.addWidget(self.key_hide)
        v.addLayout(r1)
        r2 = QHBoxLayout()
        lab2 = QLabel('打开设置快捷键')
        lab2.setObjectName('Field')
        self.key_settings = KeyCapture('settings', '', self.on_capture)
        r2.addWidget(lab2); r2.addStretch(1); r2.addWidget(self.key_settings)
        v.addLayout(r2)
        hint = QLabel('点上面按钮后按组合键即可改键；Esc 取消。托盘图标：左键 = 显示/隐藏，右键 = 常用功能菜单。')
        hint.setObjectName('Hint')
        hint.setWordWrap(True)
        v.addWidget(hint)
        return f

    def on_capture(self, slot, key, mods, label):
        if self.loading:
            return
        self.cfg['hotkey_' + slot] = {'key': key, 'mods': mods}
        self.app.apply_all()
        self.app.reload_hotkeys()

    # ---- 防采集 ----
    def card_capture(self):
        f, v = card('防采集自检')
        if sys.platform == 'darwin':
            hint = QLabel('macOS 没有公开的「禁止窗口被截屏」API；本程序已尽力设置\n'
                          '遗留的 sharingType=none，但不能保证现代截屏/录屏抓不到。\n'
                          '请用直播伴侣预览确认；若能看到，建议改用副屏方案。')
        else:
            hint = QLabel('自检会短暂隐藏边框约 0.2 秒：先读窗口「禁止采集」属性，\n'
                          '再用系统 GDI 对比「显示 / 隐藏」的差值，剔除背景颜色的干扰。\n'
                          '最终仍以直播伴侣预览为准。')
        hint.setObjectName('Hint')
        hint.setWordWrap(True)
        hint.setMinimumWidth(1)
        hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        v.addWidget(hint)
        b = QPushButton('运行自检')
        b.setObjectName('Ghost')
        b.clicked.connect(self.self_check)
        v.addWidget(b)
        self.lbl_check = QLabel('尚未自检')
        self.lbl_check.setObjectName('Hint')
        self.lbl_check.setWordWrap(True)
        self.lbl_check.setMinimumWidth(1)
        self.lbl_check.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        v.addWidget(self.lbl_check)
        return f

    def self_check(self):
        """属性为准 + GDI 差分。

        旧版只数边框带内的绿色像素，背景里任何绿色都会命中；实测属性开启时
        显示/隐藏都是 131 点（背景噪声），旧版阈值 40 就误报「拍到了」。
        现在比较显示与隐藏的差值，背景被抵消，差值≈0 才说明抓不到。
        """
        try:
            c = self.cfg
            fw = self.app.frame
            if sys.platform == 'darwin':
                st = mac_native.sharing_type(fw)
                self.lbl_check.setText(
                    '⚠ 已确认 macOS 系统能力：没有公开 API 让窗口主动禁止被截屏/录屏采集。\n'
                    '不是本程序没设置：sharingType=none（当前值 %d）已尽力设置，但对 ScreenCaptureKit 不保证有效。\n'
                    '唯一可靠确认是直播伴侣预览实测；能看到就把取景框放到未被采集的副屏。' % st)
                self.lbl_check.setStyleSheet('font-size:11px;color:#B54708;')
                return
            if not c['visible']:
                self.lbl_check.setText('边框当前是隐藏状态，请先显示后再自检。')
                self.lbl_check.setStyleSheet('font-size:11px;color:#667085;')
                return
            ok, val = window_affinity(int(fw.winId()))
            excluded = ok and (val & 0x11) == 0x11
            # 多屏：自检取框所在屏幕的缩放比，与主屏不同时才算得准。
            scr = fw.screenAtCenter()
            dpr = scr.devicePixelRatio() if scr else 1.0
            rect = (c['x'], c['y'], c['w'], c['h'])

            def settle(ms=90):
                end = time.monotonic() + ms / 1000.0
                while time.monotonic() < end:
                    QApplication.processEvents()
                    time.sleep(0.01)

            on = gdi_green_count(rect, dpr, c['color'])
            fw.hide()
            settle()
            off = gdi_green_count(rect, dpr, c['color'])
            fw.show()
            fw.apply_affinity()
            settle(40)
            delta = max(0, on - off)
            log('selfcheck affinity=0x%X on=%d off=%d delta=%d' % (val, on, off, delta))
            if excluded and delta <= 40:
                self.lbl_check.setText(
                    '✓ 正常：防采集属性已开启（0x11），GDI 差分 %d 点 ≈ 0。\n'
                    '直播伴侣也看不到边框；最终请以它的预览为准。' % delta)
                self.lbl_check.setStyleSheet('font-size:11px;color:#16A34A;')
            elif excluded:
                self.lbl_check.setText(
                    '✓ 属性已开启（0x11），但 GDI 差分 %d 点。\n'
                    '该抓屏路径仍能看到边框；直播伴侣预览为准。' % delta)
                self.lbl_check.setStyleSheet('font-size:11px;color:#B54708;')
            else:
                self.lbl_check.setText(
                    '✗ 防采集属性未开启（值 0x%X），GDI 差分 %d 点。请重启程序。' %
                    (val, delta))
                self.lbl_check.setStyleSheet('font-size:11px;color:#D92D20;')
        except Exception:
            self.lbl_check.setText('自检失败：' + traceback.format_exc().splitlines()[-1])

    # ---- 数据 ----
    def changed(self):
        if self.loading:
            return
        c = self.cfg
        c['visible'] = self.cb_visible.isChecked()
        c['locked'] = self.cb_lock.isChecked()
        c['fill_unlocked'] = self.cb_fill.isChecked()
        c['corner_mark'] = self.cb_corner.isChecked()
        c['bw'] = self.sld_bw.value()
        c['fill_alpha'] = self.sld_alpha.value()
        for val, b in self.step_buttons:
            if b.isChecked():
                c['step'] = val
                break
        c['autostart'] = self.cb_autostart.isChecked()
        c['remember_pos'] = self.cb_remember.isChecked()
        for k, sb in self.spin.items():
            try:
                c[k] = int(sb.text())
            except ValueError:
                pass
        self.lbl_bw.setText('%d px' % c['bw'])
        self.lbl_alpha.setText('%d%%' % c.get('fill_alpha', 10))
        self.app.apply_all()

    def reset_default(self):
        scr = QApplication.primaryScreen()
        g = scr.geometry() if scr else QRect(0, 0, 1920, 1080)
        c = self.cfg
        c.update(dict(DEFAULTS))
        c['w'], c['h'] = int(g.width() * 0.30), int(g.height() * 0.42)
        c['x'], c['y'] = g.x() + (g.width() - c['w']) // 2, g.y() + (g.height() - c['h']) // 2
        self.refresh()
        self.app.apply_all()

    def refresh(self):
        c = self.cfg
        self.loading = True
        self.cb_visible.setChecked(c['visible'])
        self.cb_lock.setChecked(c['locked'])
        self.cb_fill.setChecked(c['fill_unlocked'])
        self.cb_corner.setChecked(c['corner_mark'])
        self.sld_bw.setValue(c['bw'])
        self.lbl_bw.setText('%d px' % c['bw'])
        self.sld_alpha.setValue(c.get('fill_alpha', 10))
        self.lbl_alpha.setText('%d%%' % c.get('fill_alpha', 10))
        for k, sb in self.spin.items():
            sb.setText(str(int(c[k])))
        for val, b in self.step_buttons:
            b.setChecked(val == c['step'])
        self.cb_autostart.setChecked(c['autostart'])
        self.cb_remember.setChecked(c.get('remember_pos', True))
        self.key_hide._finish(format_hotkey(c['hotkey_hide']))
        self.key_settings._finish(format_hotkey(c['hotkey_settings']))
        # 保存按钮旁显示当前位置/屏幕，方便用户确认
        scr = self.app.frame.screenAtCenter()
        sname = scr.name() if scr else '未知屏幕'
        g = self.app.frame.geometry()
        self.lbl_pos.setText('当前位置：%s · (%d, %d)' % (sname, g.x(), g.y()))
        for hexv, b in self.color_buttons:
            b.setChecked(hexv.lower() == c['color'].lower())
        h = c['active_handle']
        for k, b in self.handle_buttons.items():
            b.setChecked(k == h)
        self.loading = False


# ---------------------------------------------------------------- 热键
class HotkeyBridge(QObject):
    fired = Signal()            # 显示/隐藏
    settings_fired = Signal()   # 打开设置


class HotkeyThread(threading.Thread):
    """v3.2：两个可自定义全局热键。改键时主线程调 reload，无需重启线程。"""
    def __init__(self, bridge, cfg):
        super().__init__(daemon=True)
        self.bridge = bridge
        self.cfg = cfg

    def run(self):
        if sys.platform == 'darwin':
            mac_native.register_hotkey(self.bridge,
                                       self.cfg['hotkey_hide'],
                                       self.cfg['hotkey_settings'], log)
            return
        # Windows 分支：本机代码只在 Mac 跑，保留兜底，逻辑由 win app.py 负责
        try:
            u = ctypes.windll.user32

            class MSG(ctypes.Structure):
                _fields_ = [('hwnd', w.HWND), ('message', w.UINT), ('wParam', w.WPARAM),
                            ('lParam', w.LPARAM), ('time', w.DWORD), ('pt', w.POINT)]

            u.RegisterHotKey(None, 1, 0x0002 | 0x0001 | 0x4000, 0x47)
            msg = MSG()
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312 and msg.wParam == 1:
                    self.bridge.fired.emit()
                u.TranslateMessage(ctypes.byref(msg))
                u.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            log('hotkey: ' + traceback.format_exc())


# ---------------------------------------------------------------- 主控制器
class Controller(QObject):
    def __init__(self, qapp):
        super().__init__()
        self.qapp = qapp
        self.cfg = load_cfg()
        self.frame = FrameWindow(self)
        self.menu = ModernMenu(self)
        self.settings = SettingsWindow(self)
        self.tray = None
        if sys.platform == 'darwin':
            # v3.1：和「卷心菜多屏控」一样用 NSStatusItem.menu = NSMenu。
            # AppKit 负责左右键、自动定位、原生磨砂材质，不再自绘 Qt 菜单。
            mac_native.install_status_item(
                ICON_PATH, self.native_menu_callbacks(), log)
        else:
            self.tray = QSystemTrayIcon(load_icon())
            self.tray.setToolTip(PRODUCT)
            self.tray.activated.connect(self.on_tray)
            self.tray.show()
        self.bridge = HotkeyBridge()
        self.bridge.fired.connect(self.toggle_visible)
        self.bridge.settings_fired.connect(self.open_settings)
        HotkeyThread(self.bridge, self.cfg).start()
        self.apply_all()

    def apply_all(self):
        self.frame.apply_config()
        self.menu.refresh()
        self.settings.refresh()
        if self.tray is not None:
            self.tray.setToolTip('%s  %d × %d  ·  %s' %
                                 (PRODUCT, self.cfg['w'], self.cfg['h'],
                                  '已锁定' if self.cfg['locked'] else '可编辑'))
        save_cfg(self.cfg)
        self.apply_autostart()

    def refresh_from_frame(self, save=True):
        self.menu.refresh()
        self.settings.refresh()
        if save:
            save_cfg(self.cfg)

    def apply_autostart(self):
        if sys.platform == 'darwin':
            try:
                mac_native.set_autostart(self.cfg['autostart'])
            except Exception:
                log('autostart mac: ' + traceback.format_exc())
            return
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r'Software\Microsoft\Windows\CurrentVersion\Run',
                                 0, winreg.KEY_SET_VALUE)
            if self.cfg['autostart']:
                winreg.SetValueEx(key, 'ScreenFrame', 0, winreg.REG_SZ,
                                  '"%s"' % sys.executable)
            else:
                try:
                    winreg.DeleteValue(key, 'ScreenFrame')
                except FileNotFoundError:
                    pass
            winreg.CloseKey(key)
        except Exception:
            log('autostart: ' + traceback.format_exc())

    def on_tray(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Context:
            self.menu.show_at(QCursor.pos())
        elif reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_visible()

    def native_menu_callbacks(self):
        """交给 mac_native 的原生 NSMenu 回调表。"""
        return {
            'toggle_visible': self.toggle_visible,
            'toggle_lock': self.toggle_lock,
            # 原生 NSMenu 是模态的：点「打开设置」时菜单还在 tracking，
            # 此时同步 show 设置页 + 切 Dock 图标会引发鼠标事件重放、菜单再弹。
            # 延后一点，等菜单先关掉再显示设置页。
            'open_settings': lambda: QTimer.singleShot(120, self.open_settings),
            'set_bw2': lambda: self.set_bw(2),
            'set_bw3': lambda: self.set_bw(3),
            'set_bw5': lambda: self.set_bw(5),
            'quit': self.quit,
            'state': self.native_menu_state,
        }

    def native_menu_state(self):
        """NSMenuDelegate 在每次打开前读取，保证动态文案最新。"""
        c = self.cfg
        return {
            'status': '%d × %d px  ·  %s' %
                      (c['w'], c['h'], '已锁定' if c['locked'] else '可编辑'),
            'visible': bool(c['visible']),
            'locked': bool(c['locked']),
            'bw': c['bw'],
        }

    def reload_hotkeys(self):
        """设置页改键后调用：注销旧热键并按新键码注册。"""
        if sys.platform == 'darwin':
            mac_native.reload_hotkeys(self.bridge,
                                      self.cfg['hotkey_hide'],
                                      self.cfg['hotkey_settings'], log)

    def toggle_visible(self):
        self.cfg['visible'] = not self.cfg['visible']
        self.apply_all()

    def toggle_lock(self):
        self.cfg['locked'] = not self.cfg['locked']
        self.apply_all()

    def set_bw(self, v):
        self.cfg['bw'] = v
        self.apply_all()

    def open_settings(self):
        self.settings.refresh()
        try:
            # 多屏：设置面板跟随取景框所在屏幕居中，不再固定主屏。
            scr = self.frame.screenAtCenter() or QApplication.primaryScreen()
            g = scr.availableGeometry()
            self.settings.move(g.center() - self.settings.rect().center())
        except Exception:
            log(traceback.format_exc())
        if sys.platform == 'darwin':
            # 先把 App 激活，再 show：否则窗口只是显示，并不算前台窗口。
            mac_native.activate_app()
            mac_native.install_accepts_first_mouse()
            mac_native.reset_cursor()      # 全局光标恢复箭头，别带着框的手型
        self.settings.show()
        self.settings.raise_()
        self.settings.activateWindow()
        if sys.platform == 'darwin':
            # 原生菜单刚关、Dock 模式刚切，同一轮里 Qt 的 activateWindow
            # 容易失效。分两次（120/400ms）把设置页提到前台并接管焦点，
            # 同时设置页已能接受「第一次点击」，用户不用再点一下才有反应。
            QTimer.singleShot(120, self.bring_settings_front)
            QTimer.singleShot(400, self.bring_settings_front)
        log('settings geo=%s vis=%s dpr=%.2f' % (self.settings.geometry(),
                                                 self.settings.isVisible(),
                                                 self.settings.devicePixelRatioF()))

    def bring_settings_front(self):
        """把设置页拉到前台并让焦点落在它身上（AppKit + Qt 双层），
        避免焦点留在取景框。"""
        if not self.settings.isVisible():
            return
        try:
            self.frame.clearFocus()       # 主动把取景框的焦点让出去
            mac_native.reset_cursor()     # 全局光标恢复箭头
            ok = mac_native.focus_settings_window()
            self.settings.raise_()
            self.settings.activateWindow()
            QApplication.setActiveWindow(self.settings)
            self.settings.setFocus()
            log('bring settings front: ns=%s qt_active=%r' % (
                ok, QApplication.activeWindow()))
        except Exception:
            log('bring settings front: ' + traceback.format_exc())

    def quit(self):
        # v3.0：macOS 没有 QSystemTrayIcon（self.tray is None），
        # 旧代码直接 self.tray.hide() 抛 AttributeError，qapp.quit() 永远执行不到，
        # 所以「退出」看起来完全没反应。这里所有清理都容错，最后一定退出。
        try:
            # 不再强制写 visible=False：边框下次启动一律默认开，由 load_cfg 保证。
            save_cfg(self.cfg)
        except Exception:
            log('quit save: ' + traceback.format_exc())
        try:
            if self.tray is not None:
                self.tray.hide()
        except Exception:
            log('quit tray: ' + traceback.format_exc())
        try:
            if sys.platform == 'darwin':
                mac_native.remove_status_item()
        except Exception:
            log('quit status: ' + traceback.format_exc())
        log('quit requested')
        self.qapp.quit()


def main():
    if sys.platform == 'darwin':
        qapp = QApplication(sys.argv)
        qapp.setQuitOnLastWindowClosed(False)
        qapp.setApplicationName(PRODUCT)
        qapp.setApplicationDisplayName(PRODUCT)
        qapp.setApplicationVersion(VERSION)
        qapp.setWindowIcon(load_icon())
        try:
            with open(QSS_PATH, 'r', encoding='utf-8') as f:
                qapp.setStyleSheet(f.read())
        except Exception:
            log('qss: ' + traceback.format_exc())
        ctrl = Controller(qapp)
        if os.environ.get('SFRAME_OPEN_SETTINGS'):
            ctrl.open_settings()
        if os.environ.get('SFRAME_OPEN_MENU'):
            ctrl.menu.show_at(QPoint(900, 500))
        sys.exit(qapp.exec())
    try:
        u = ctypes.windll.user32
        u.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
    qapp = QApplication(sys.argv)
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setApplicationName(PRODUCT)
    qapp.setApplicationDisplayName(PRODUCT)
    qapp.setApplicationVersion(VERSION)
    qapp.setWindowIcon(load_icon())
    try:
        with open(QSS_PATH, 'r', encoding='utf-8') as f:
            qapp.setStyleSheet(f.read())
    except Exception:
        log('qss: ' + traceback.format_exc())
    ctrl = Controller(qapp)
    if os.environ.get('SFRAME_OPEN_SETTINGS'):
        ctrl.open_settings()
    if os.environ.get('SFRAME_OPEN_MENU'):
        ctrl.menu.show_at(QPoint(900, 500))
    sys.exit(qapp.exec())


if __name__ == '__main__':
    try:
        main()
    except Exception:
        log('FATAL: ' + traceback.format_exc())
        raise
