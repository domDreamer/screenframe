# -*- coding: utf-8 -*-
"""取景框 macOS 原生适配层。

Mac 的键码、系统 API 与 Windows 完全是两套，这里单独实现，禁止套用 Windows 逻辑。
依据：
- Apple SDK Events.h：kVK_ANSI_G = 0x05，optionKey = 1<<11，controlKey = 1<<12。
- Apple DTS：macOS 目前没有公开 API 可阻止窗口被屏幕采集；sharingType=none
  只是遗留属性，尽力设置但不作为“防采集成功”的依据，设置页会明确提示。
"""
import ctypes
import os
import plistlib
import sys
import traceback

try:
    import objc
except Exception:
    objc = None

LABEL = 'com.screenframe.mac'
CAPTURE_SUPPORTED = False          # macOS 无公开防采集 API
HOTKEY_LABEL = 'Ctrl+Option+G'     # 按真实物理位置：Ctrl + Option(Win 的 Alt 位) + G

_KVK_ANSI_G = 0x05                 # Apple Events.h
_KVK_ANSI_S = 0x01                 # Apple Events.h
_OPTION_KEY = 1 << 11              # Apple Events.h
_CONTROL_KEY = 1 << 12             # Apple Events.h
_SHIFT_KEY = 1 << 9                # Apple Events.h
_COMMAND_KEY = 1 << 8              # Apple Events.h

# Carbon 用的键码/修饰键位（v3.2）：key=KVK 虚拟键码，mods=Carbon 修饰键位或。
# 默认：显示/隐藏 Ctrl+Option+G，打开设置 Ctrl+Option+S。
DEFAULT_HIDE_HOTKEY = {'key': 0x05, 'mods': (1 << 11) | (1 << 12)}
DEFAULT_SETTINGS_HOTKEY = {'key': 0x01, 'mods': (1 << 11) | (1 << 12)}

# Qt 修饰键 -> Carbon 修饰键位。注意 Qt 在 Mac 上 ControlModifier 对应 Command，
# MetaModifier 对应物理 Ctrl，这里按真实物理键位映射，不能照搬 Windows。
def qt_mods_to_carbon(qmods):
    # Qt 在 macOS 上：ControlModifier=Command(⌘)，AltModifier=Option(⌥)，
    # MetaModifier=物理 Ctrl(⌃)。按真实物理键位映射到 Carbon，不能照搬 Windows。
    m = 0
    if qmods & 0x02000000:  # Qt.ShiftModifier
        m |= _SHIFT_KEY
    if qmods & 0x04000000:  # Qt.ControlModifier -> 物理 Command
        m |= _COMMAND_KEY
    if qmods & 0x08000000:  # Qt.AltModifier -> 物理 Option
        m |= _OPTION_KEY
    if qmods & 0x10000000:  # Qt.MetaModifier -> 物理 Ctrl
        m |= _CONTROL_KEY
    return m


def carbon_mods_label(mods):
    parts = []
    if mods & _CONTROL_KEY:
        parts.append('Ctrl')
    if mods & _OPTION_KEY:
        parts.append('Option')
    if mods & _SHIFT_KEY:
        parts.append('Shift')
    if mods & _COMMAND_KEY:
        parts.append('Command')
    return '+'.join(parts)


# Carbon 虚拟键码 -> 可读名字，未收录的显示为 0xNN。
_KVK_NAMES = {
    0x00: 'A', 0x01: 'S', 0x02: 'D', 0x03: 'F', 0x04: 'H', 0x05: 'G',
    0x06: 'Z', 0x07: 'X', 0x08: 'C', 0x09: 'V', 0x0B: 'B', 0x0C: 'Q',
    0x0D: 'W', 0x0E: 'E', 0x0F: 'R', 0x10: 'Y', 0x11: 'T', 0x12: '1',
    0x13: '2', 0x14: '3', 0x15: '4', 0x16: '6', 0x17: '5', 0x18: '=',
    0x19: '9', 0x1A: '7', 0x1B: '-', 0x1C: '8', 0x1D: '0', 0x1E: ']',
    0x1F: 'O', 0x20: 'U', 0x21: '[', 0x22: 'I', 0x23: 'P', 0x24: 'Return',
    0x25: 'L', 0x26: 'J', 0x27: "'", 0x28: 'K', 0x29: ';', 0x2A: '\\',
    0x2B: ',', 0x2C: '/', 0x2D: 'N', 0x2E: 'M', 0x2F: '.',
    0x30: 'Tab', 0x31: 'Space', 0x33: 'Delete', 0x35: 'Escape',
    0x7A: 'F1', 0x78: 'F2', 0x63: 'F3', 0x76: 'F4', 0x60: 'F5',
    0x61: 'F6', 0x62: 'F7', 0x64: 'F8', 0x65: 'F9', 0x6D: 'F10',
    0x67: 'F11', 0x6F: 'F12',
    0x7B: 'Left', 0x7C: 'Right', 0x7D: 'Down', 0x7E: 'Up',
}


def key_label(key, mods):
    name = _KVK_NAMES.get(key, '0x%02X' % key)
    return '%s+%s' % (carbon_mods_label(mods), name) if mods else name


def qt_key_to_kvk(qkey):
    """Qt::Key 枚举 -> Carbon 虚拟键码。只收录常用键，其余返回 0。"""
    table = {
        0x41: 0x00, 0x53: 0x01, 0x44: 0x02, 0x46: 0x03, 0x48: 0x04,  # A S D F H
        0x47: 0x05, 0x5A: 0x06, 0x58: 0x07, 0x43: 0x08, 0x56: 0x09,  # G Z X C V
        0x42: 0x0B, 0x51: 0x0C, 0x57: 0x0D, 0x45: 0x0E, 0x52: 0x0F,  # B Q W E R
        0x59: 0x10, 0x54: 0x11, 0x49: 0x22, 0x4F: 0x1F, 0x50: 0x23,  # Y T I O P
        0x4A: 0x26, 0x4B: 0x28, 0x4C: 0x25, 0x4E: 0x2D, 0x4D: 0x2E,  # J K L N M
        0x55: 0x20, 0x30: 0x1D, 0x31: 0x12, 0x32: 0x13, 0x33: 0x14,  # U 0 1 2 3
        0x34: 0x15, 0x35: 0x17, 0x36: 0x16, 0x37: 0x1A, 0x38: 0x1C,  # 4 5 6 7 8
        0x39: 0x19, 0x20: 0x31, 0x01000004: 0x24, 0x01000005: 0x30,  # 9 Space Return Tab
        0x01000000: 0x35, 0x01000010: 0x33,  # Esc Delete(Backspace)
        0x01000012: 0x7B, 0x01000013: 0x7C, 0x01000014: 0x7D, 0x01000015: 0x7E,  # 方向键
    }
    for i, kvk in enumerate([0x7A, 0x78, 0x63, 0x76, 0x60, 0x61, 0x62, 0x64, 0x65, 0x6D, 0x67, 0x6F]):
        table[0x01000030 + i] = kvk  # F1..F12
    return table.get(qkey, 0)


def _ns_window(widget):
    """Qt 在 macOS 上 winId() 返回 NSView*，再取它的 window。"""
    if objc is None or widget is None:
        return None
    try:
        view = objc.objc_object(c_void_p=ctypes.c_void_p(int(widget.winId())))
        return view.window()
    except Exception:
        return None


def apply_affinity(widget):
    """尽力而为：遗留 sharingType=none；不代表能被现代截屏路径识别。"""
    w = _ns_window(widget)
    if w is None:
        return False
    try:
        w.setSharingType_(0)       # NSWindowSharingNone / kCGWindowSharingStateNone
        return True
    except Exception:
        return False


def sharing_type(widget):
    w = _ns_window(widget)
    if w is None:
        return -1
    try:
        return int(w.sharingType())
    except Exception:
        return -1


def set_ignores_mouse_events(widget, on):
    """锁定时窗口整体鼠标穿透。"""
    w = _ns_window(widget)
    if w is None:
        return False
    try:
        w.setIgnoresMouseEvents_(bool(on))
        return True
    except Exception:
        return False


def keep_visible_when_inactive(widget):
    """macOS 上 Qt.Tool 窗口在 App 失活时会自动隐藏。

    表现为「锁定后点一下别的 App，取景框就消失」。这里用原生 NSWindow
    明确关掉这个行为，并允许出现在所有桌面/全屏空间，符合置顶工具的预期。
    """
    w = _ns_window(widget)
    if w is None:
        return False
    ok = True
    try:
        w.setHidesOnDeactivate_(False)
    except Exception:
        ok = False
    try:
        w.setCanHide_(False)
    except Exception:
        ok = False
    try:
        # canJoinAllSpaces(1<<0) | fullScreenAuxiliary(1<<8)
        w.setCollectionBehavior_(1 << 0 | 1 << 8)
    except Exception:
        ok = False
    try:
        w.setLevel_(3)  # NSFloatingWindowLevel，符合置顶工具窗口语义
    except Exception:
        ok = False
    return ok


# ------------------------------------------------------------------ Mac 原生光标
# Qt 内置的 Size*Cursor 在 macOS 上不是系统样式。按 Apple NSCursor 标准：
# - 左右边：resizeLeftRight（左右双箭头）
# - 上下边：resizeUpDown（上下双箭头）
# - 四角：45° 双箭头，系统未提供稳定 selector，用 NSImage 自绘
# - 框内移动：openHand / closedHand（抓取手势，Mac 拖动的惯用样式）
_CURSOR_CACHE = {}


def _diagonal_cursor(up_right):
    """绘制 Mac 风格 45° 双向箭头（黑白描边，热点居中）。"""
    key = 'diag_ur' if up_right else 'diag_ul'
    if key in _CURSOR_CACHE:
        return _CURSOR_CACHE[key]
    try:
        from AppKit import (NSImage, NSCursor, NSBezierPath, NSColor,
                            NSMakeSize, NSMakePoint)
        s = 36.0
        img = NSImage.alloc().initWithSize_(NSMakeSize(s, s))
        img.lockFocus()
        c = 2.4

        # 用两条带箭头的线段画出 ↗↙ 或 ↖↘
        if up_right:
            a, b = (7, 7), (29, 29)
        else:
            a, b = (29, 7), (7, 29)

        def line(p1, p2, col, off):
            path = NSBezierPath.bezierPath()
            path.moveToPoint_(NSMakePoint(p1[0] + off, p1[1] + off))
            path.lineToPoint_(NSMakePoint(p2[0] + off, p2[1] + off))
            path.setLineWidth_(c + (0.8 if off else 0))
            col.set()
            path.stroke()

        def head(tip, dirx, diry, col, off):
            # 垂直于 dir 的两个方向
            px, py = -diry, dirx
            for k in (-1, 1):
                path = NSBezierPath.bezierPath()
                path.moveToPoint_(NSMakePoint(tip[0] + off, tip[1] + off))
                path.lineToPoint_(NSMakePoint(tip[0] - dirx * 9 + px * k * 6 + off,
                                              tip[1] - diry * 9 + py * k * 6 + off))
                path.setLineWidth_(c + (0.8 if off else 0))
                col.set()
                path.stroke()

        dx, dy = (b[0] - a[0]) / 22.0, (b[1] - a[1]) / 22.0
        for col, off in ((NSColor.whiteColor(), 1.2), (NSColor.blackColor(), 0.0)):
            line(a, b, col, off)
            head(a, -dx, -dy, col, off)
            head(b, dx, dy, col, off)
        img.unlockFocus()
        cur = NSCursor.alloc().initWithImage_hotSpot_(
            img, NSMakePoint(s / 2, s / 2))
        _CURSOR_CACHE[key] = cur
        return cur
    except Exception:
        return None


def set_cursor(zone, dragging=False):
    """按 Mac 标准设置系统光标。返回是否成功。"""
    if objc is None:
        return False
    try:
        from AppKit import NSCursor
        if zone in ('lt', 'rb'):
            cur = _diagonal_cursor(False)   # ↖↘
        elif zone in ('rt', 'lb'):
            cur = _diagonal_cursor(True)    # ↗↙
        elif zone in ('l', 'r'):
            cur = NSCursor.resizeLeftRightCursor()
        elif zone in ('t', 'b'):
            cur = NSCursor.resizeUpDownCursor()
        else:  # move / None
            cur = NSCursor.closedHandCursor() if dragging else NSCursor.openHandCursor()
        if cur is None:
            return False
        cur.set()
        return True
    except Exception:
        return False


def reset_cursor():
    if objc is None:
        return
    try:
        from AppKit import NSCursor
        # arrowCursor() 在 PyObjC 里可能返回 None，用 NSCursor.arrowCursor 兜底
        cur = NSCursor.arrowCursor()
        if cur is None:
            cur = NSCursor.alloc().init()
        cur.set()
    except Exception:
        pass


# ------------------------------------------------------------------ 原生菜单栏 / NSMenu
# v3.1：照「卷心菜多屏控」Swift 版改为 NSStatusItem.menu = NSMenu。
# 这样左右键都弹系统原生菜单，位置、阴影、深浅色、磨砂材质全由 AppKit 负责；
# 不再用 target/action + 自绘 Qt 菜单。框内右键也复用同一个 NSMenu。
_STATUS_ITEM = None
_NATIVE_MENU = None
_MENU_TARGET = None
_MENU_LOG = lambda msg: None
_MENU_POPPING = False   # 菜单正在弹出（模态 tracking）中
_LAST_POP_TS = 0.0      # 上次菜单关闭的时刻，用于短时间去重

MENU_TAG = {
    'title': 100,
    'status': 101,
    'visible': 110,
    'lock': 111,
    'settings': 112,
    'bw_title': 120,
    'bw2': 121,
    'bw3': 122,
    'bw5': 123,
    'tip': 125,
    'quit': 130,
}

_TAG_CALLBACK = {
    MENU_TAG['visible']: 'toggle_visible',
    MENU_TAG['lock']: 'toggle_lock',
    MENU_TAG['settings']: 'open_settings',
    MENU_TAG['bw2']: 'set_bw2',
    MENU_TAG['bw3']: 'set_bw3',
    MENU_TAG['bw5']: 'set_bw5',
    MENU_TAG['quit']: 'quit',
}


class _NativeMenuTarget(object):
    """NSMenuItem 的 target；同时做 NSMenuDelegate，打开前刷新动态文案。"""

    def __init__(self, callbacks, log_fn):
        self.callbacks = callbacks
        self.log = log_fn

    def menuItemClicked_(self, sender):
        try:
            key = _TAG_CALLBACK.get(int(sender.tag()))
            cb = self.callbacks.get(key) if key else None
            if cb is not None:
                cb()
        except Exception:
            self.log('native menu action: ' + traceback.format_exc())

    def menuWillOpen_(self, menu):
        try:
            state_cb = self.callbacks.get('state')
            st = state_cb() if state_cb else {}
            it = menu.itemWithTag_(MENU_TAG['status'])
            if it is not None:
                it.setTitle_(str(st.get('status', '')))
            it = menu.itemWithTag_(MENU_TAG['visible'])
            if it is not None:
                it.setTitle_('隐藏边框' if st.get('visible') else '显示边框')
            it = menu.itemWithTag_(MENU_TAG['lock'])
            if it is not None:
                it.setTitle_('解除锁定' if st.get('locked') else '锁定位置')
            bw = st.get('bw')
            for tag, val in ((MENU_TAG['bw2'], 2), (MENU_TAG['bw3'], 3),
                             (MENU_TAG['bw5'], 5)):
                it = menu.itemWithTag_(tag)
                if it is not None:
                    it.setState_(1 if bw == val else 0)
        except Exception:
            self.log('native menu will open: ' + traceback.format_exc())


def _build_native_menu(target):
    from AppKit import NSMenu, NSMenuItem
    menu = NSMenu.alloc().initWithTitle_(PRODUCT_TITLE)
    menu.setAutoenablesItems_(False)

    def add(title, tag, enabled=True, state=None):
        mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            title, b'menuItemClicked:', '')
        mi.setTag_(tag)
        mi.setTarget_(target)
        mi.setEnabled_(bool(enabled))
        if state is not None:
            mi.setState_(int(state))
        menu.addItem_(mi)
        return mi

    add(PRODUCT_TITLE, MENU_TAG['title'], enabled=False)
    add('', MENU_TAG['status'], enabled=False)
    menu.addItem_(NSMenuItem.separatorItem())
    add('显示 / 隐藏', MENU_TAG['visible'])
    add('锁定位置', MENU_TAG['lock'])
    add('打开设置', MENU_TAG['settings'])
    menu.addItem_(NSMenuItem.separatorItem())
    add('边框粗细', MENU_TAG['bw_title'], enabled=False)
    add('细', MENU_TAG['bw2'])
    add('中', MENU_TAG['bw3'])
    add('粗', MENU_TAG['bw5'])
    menu.addItem_(NSMenuItem.separatorItem())
    add('解锁后点边框的角，再用方向键微调', MENU_TAG['tip'], enabled=False)
    menu.addItem_(NSMenuItem.separatorItem())
    add('退出', MENU_TAG['quit'])
    menu.setDelegate_(target)
    return menu


PRODUCT_TITLE = '取景框'


def install_status_item(icon_path, callbacks, log=lambda msg: None):
    """原生状态栏图标 + 原生 NSMenu：左右键同弹，系统自动定位。"""
    global _STATUS_ITEM, _NATIVE_MENU, _MENU_TARGET, _MENU_LOG
    _MENU_LOG = log
    remove_status_item()
    if objc is None:
        return False
    try:
        from AppKit import (NSStatusBar, NSVariableStatusItemLength,
                            NSImage, NSMakeSize)
        _MENU_TARGET = _NativeMenuTarget(callbacks, log)
        _NATIVE_MENU = _build_native_menu(_MENU_TARGET)
        si = NSStatusBar.systemStatusBar().statusItemWithLength_(
            NSVariableStatusItemLength)
        if os.path.isfile(icon_path):
            img = NSImage.alloc().initByReferencingFile_(icon_path)
            img.setSize_(NSMakeSize(20, 20))
            img.setTemplate_(False)    # 保留原来的彩色图标，不要变全黑
            si.button().setImage_(img)
            si.button().setTitle_('')
        else:
            si.button().setTitle_('框')
        si.button().setToolTip_(PRODUCT_TITLE)
        si.setMenu_(_NATIVE_MENU)
        _STATUS_ITEM = si
        return True
    except Exception:
        log('install status: ' + traceback.format_exc())
        return False


def pop_native_menu():
    """框内右键：在当前光标位置弹出同一个原生菜单。

    去重：同一次右键会先后派发 mousePressEvent 和 contextMenuEvent，
    两处都会调这里；加上「面板打开时鼠标仍在框内」可能引发的事件重放，
    一次右键可能弹出多次菜单。用标志 + 时间窗确保只弹一次。
    """
    global _MENU_POPPING, _LAST_POP_TS
    if _NATIVE_MENU is None or objc is None:
        return False
    import time
    # 正在弹出中（模态 tracking），或距上次关闭不到 0.4 秒，直接忽略。
    if _MENU_POPPING or (time.monotonic() - _LAST_POP_TS) < 0.4:
        return False
    _MENU_POPPING = True
    try:
        from AppKit import NSEvent
        pt = NSEvent.mouseLocation()
        # PyObjC 暴露的是 popUpMenuPositioningItem:atLocation:inView:，
        # 不是文档 Swift 名的 popUpPositioningAt:in:。
        _NATIVE_MENU.popUpMenuPositioningItem_atLocation_inView_(None, pt, None)
        _LAST_POP_TS = time.monotonic()
        return True
    except Exception:
        _MENU_LOG('pop native menu: ' + traceback.format_exc())
        return False
    finally:
        _MENU_POPPING = False


def remove_status_item():
    global _STATUS_ITEM, _NATIVE_MENU, _MENU_TARGET
    try:
        if _STATUS_ITEM is not None and objc is not None:
            from AppKit import NSStatusBar
            NSStatusBar.systemStatusBar().removeStatusItem_(_STATUS_ITEM)
    except Exception:
        pass
    _STATUS_ITEM = None
    _NATIVE_MENU = None
    _MENU_TARGET = None


def status_item_position():
    """返回状态栏图标在屏幕上的位置 (x, y)，Qt 全局坐标（原点左上）。"""
    if _STATUS_ITEM is None or objc is None:
        return None
    try:
        from AppKit import NSScreen
        btn = _STATUS_ITEM.button()
        win = btn.window()
        if win is None:
            return None
        f = btn.frame()
        # NSView 坐标 → 屏幕坐标（AppKit 原点左下）
        screen_rect = win.convertRectToScreen_(f)
        x = float(screen_rect.origin.x)
        bottom_y = float(screen_rect.origin.y)
        screen_h = 0.0
        if win.screen() is not None:
            screen_h = float(win.screen().frame().size.height)
        elif NSScreen.screens() and len(NSScreen.screens()) > 0:
            screen_h = float(NSScreen.screens()[0].frame().size.height)
        qy = screen_h - bottom_y          # 图标底边 → Qt 顶部坐标
        return (x, qy)
    except Exception:
        return None


def set_dock_icon(show):
    """运行时切换 Dock 图标：打开设置页显示，关闭/隐藏时收回。

    打包时 Info.plist 的 LSUIElement=True 让程序只留菜单栏图标；这里用
    AppKit 的 setActivationPolicy 在 Regular（有 Dock 图标）与 Accessory
    （无 Dock 图标）之间切换，菜单栏状态栏图标两种模式都保留。
    只在主线程调用（由 Qt 的 showEvent/hideEvent 触发），AppKit 调用不能放到后台线程。
    """
    if objc is None or sys.platform != 'darwin':
        return False
    try:
        from AppKit import (NSApplication, NSApplicationActivationPolicyRegular,
                            NSApplicationActivationPolicyAccessory)
        app = NSApplication.sharedApplication()
        policy = (NSApplicationActivationPolicyRegular if show
                  else NSApplicationActivationPolicyAccessory)
        app.setActivationPolicy_(policy)
        if show:
            # PyObjC 正确方法名是 activateIgnoringOtherApps_，
            # activateWithOptions_ 不存在，会抛 AttributeError 被吞掉。
            app.activateIgnoringOtherApps_(True)
        return True
    except Exception:
        return False


def activate_app():
    """把本 App 激活到前台。macOS 14 起对「抢焦点」收紧，老接口可能被忽略，
    这里依次尝试新老三种方式，任一生效即可。"""
    if objc is None or sys.platform != 'darwin':
        return False
    try:
        from AppKit import NSApplication, NSRunningApplication
    except Exception:
        return False
    ok = False
    app = NSApplication.sharedApplication()
    try:
        app.activate()                                  # macOS 14+ 协作式激活
        ok = True
    except Exception:
        pass
    try:
        NSRunningApplication.currentApplication().activateWithOptions_(1)  # AllWindows
        ok = True
    except Exception:
        pass
    try:
        app.activateIgnoringOtherApps_(True)            # 旧系统兜底
        ok = True
    except Exception:
        pass
    return ok


_FIRST_MOUSE_INSTALLED = False


def install_accepts_first_mouse():
    """让设置页「第一次点击就生效」。

    macOS 对非激活窗口的第一次点击只负责把窗口激活，不传给里面的控件，
    表现就是「必须点一下设置页才能操作」。这里给 Qt 的 QNSView 动态补一个
    acceptsFirstMouse:，仅对标题含「设置」的窗口返回 True，取景框等其它
    窗口保持系统默认行为。重复调用无副作用。
    """
    global _FIRST_MOUSE_INSTALLED
    if objc is None or sys.platform != 'darwin':
        return False
    if _FIRST_MOUSE_INSTALLED:
        return True
    try:
        cls = objc.lookUpClass('QNSView')
    except Exception:
        return False
    try:
        def _accepts_first_mouse(self, event):
            try:
                win = self.window()
                if win is None:
                    return False
                return '设置' in str(win.title() or '')
            except Exception:
                return False
        objc.classAddMethod(cls, b'acceptsFirstMouse:', _accepts_first_mouse)
        _FIRST_MOUSE_INSTALLED = True
        return True
    except Exception:
        _MENU_LOG('install acceptsFirstMouse: ' + traceback.format_exc())
        return False


def focus_settings_window():
    """把设置页直接设为前台 key window（绕开 Qt 的 activateWindow）。

    从原生右键菜单点「打开设置」时，菜单刚关闭、Dock 模式刚从 Accessory
    切到 Regular，都在同一轮事件循环里，Qt 的 activateWindow() 常常不生效。
    这里先激活 App，再用 makeKeyAndOrderFront_ 把标题含「设置」的窗口提到
    前台并设为 key/main，同时确保该窗口接受「第一次点击」。
    """
    if objc is None or sys.platform != 'darwin':
        return False
    try:
        from AppKit import NSApplication
        install_accepts_first_mouse()
        activate_app()
        app = NSApplication.sharedApplication()
        for w in app.windows():
            try:
                title = str(w.title() or '')
            except Exception:
                continue
            if '设置' in title:
                w.makeKeyAndOrderFront_(None)
                try:
                    w.makeMainWindow()
                except Exception:
                    pass
                return True
        return False
    except Exception:
        _MENU_LOG('focus settings window: ' + traceback.format_exc())
        return False


def _plist_path():
    return os.path.expanduser('~/Library/LaunchAgents/%s.plist' % LABEL)


def set_autostart(enabled):
    """用 launchd LaunchAgent 实现开机自启，和 Windows 注册表行为一致。"""
    path = _plist_path()
    try:
        if not enabled:
            if os.path.exists(path):
                os.remove(path)
            return True
        os.makedirs(os.path.dirname(path), exist_ok=True)
        exe = os.path.realpath(sys.executable)
        plist = {
            'Label': LABEL,
            'ProgramArguments': [exe],
            'RunAtLoad': True,
            'KeepAlive': False,
        }
        with open(path, 'wb') as f:
            plistlib.dump(plist, f)
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ 全局热键
class _EventHotKeyID(ctypes.Structure):
    _fields_ = [('signature', ctypes.c_uint32), ('id', ctypes.c_uint32)]


class _EventTypeSpec(ctypes.Structure):
    _fields_ = [('eventClass', ctypes.c_uint32), ('eventKind', ctypes.c_uint32)]


_HOTKEY_REF = None          # 显示/隐藏热键引用
_HOTKEY_SETTINGS_REF = None  # 打开设置热键引用
_HANDLER_REF = ctypes.c_void_p()
_CALLBACK = None
_HOTKEY_OK = False
_CARBON = None
_TARGET = None
_BRIDGE = None
_LOG = lambda msg: None


def _fourcc(s):
    return int.from_bytes(s.encode('ascii'), 'big')


def _register_one(carbon, target, hid, key, mods):
    ref = ctypes.c_void_p()
    carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
    carbon.RegisterEventHotKey.argtypes = [
        ctypes.c_uint32, ctypes.c_uint32, _EventHotKeyID, H_CARBON,
        ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
    carbon.UnregisterEventHotKey(ref)  # 幂等：没注册过也无害
    err = carbon.RegisterEventHotKey(key, mods, _EventHotKeyID(_fourcc('SFKF'), hid),
                                     target, 0, ctypes.byref(ref))
    return ref if err == 0 else None


H_CARBON = ctypes.c_void_p


def reload_hotkeys(bridge, hide, settings, log=lambda msg: None):
    """运行时改键：注销两个旧热键，按新键码重新注册。主线程调用。"""
    global _HOTKEY_REF, _HOTKEY_SETTINGS_REF, _HOTKEY_OK, _BRIDGE, _LOG
    _BRIDGE = bridge
    _LOG = log
    if not _HOTKEY_OK or _CARBON is None or _TARGET is None:
        return False
    ok = True
    ref1 = _register_one(_CARBON, _TARGET, 1, int(hide['key']), int(hide['mods']))
    ref2 = _register_one(_CARBON, _TARGET, 2, int(settings['key']), int(settings['mods']))
    _HOTKEY_REF, _HOTKEY_SETTINGS_REF = ref1, ref2
    if ref1 is None:
        log('mac hide hotkey register failed key=0x%X' % int(hide['key']))
        ok = False
    if ref2 is None:
        log('mac settings hotkey register failed key=0x%X' % int(settings['key']))
        ok = False
    if ok:
        log('mac hotkeys registered hide=0x%X settings=0x%X' %
            (int(hide['key']), int(settings['key'])))
    return ok


def register_hotkey(bridge, hide, settings, log=lambda msg: None):
    """Carbon RegisterEventHotKey：不需要辅助功能授权，也不产生系统事件音。

    hide / settings 均为 {'key': KVK, 'mods': Carbon 修饰键位}，支持用户自定义。
    """
    global _HOTKEY_REF, _HOTKEY_SETTINGS_REF, _HANDLER_REF, _CALLBACK, _HOTKEY_OK
    global _CARBON, _TARGET, _BRIDGE, _LOG
    _BRIDGE = bridge
    _LOG = log
    if _HOTKEY_OK:
        return reload_hotkeys(bridge, hide, settings, log)
    try:
        carbon = ctypes.CDLL('/System/Library/Frameworks/Carbon.framework/Carbon')
        core = ctypes.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
        H = ctypes.c_void_p
        carbon.GetApplicationEventTarget.restype = H
        carbon.RegisterEventHotKey.argtypes = [
            ctypes.c_uint32, ctypes.c_uint32, _EventHotKeyID, H,
            ctypes.c_uint32, ctypes.POINTER(H)]
        carbon.UnregisterEventHotKey.argtypes = [H]
        carbon.InstallEventHandler.argtypes = [
            H, H, ctypes.c_size_t, ctypes.POINTER(_EventTypeSpec), H, ctypes.POINTER(H)]
        core.CFRunLoopRun.restype = None

        # id=1 显示/隐藏，id=2 打开设置；回调按 hotkeyID 区分
        def handler(_call_ref, event, _user_data):
            try:
                hkid = _EventHotKeyID()
                carbon.GetEventParameter.argtypes = [
                    H, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                    ctypes.POINTER(ctypes.c_size_t), ctypes.c_size_t, ctypes.c_void_p]
                out = ctypes.c_size_t()
                err = carbon.GetEventParameter(
                    event, _fourcc('----'), _fourcc('hkid'), None,
                    ctypes.byref(out), ctypes.sizeof(hkid), ctypes.byref(hkid))
                hid = hkid.id if err == 0 else 1
                if hid == 2:
                    _BRIDGE.settings_fired.emit()
                else:
                    _BRIDGE.fired.emit()
            except Exception:
                pass
            return 0            # noErr

        cb_type = ctypes.CFUNCTYPE(ctypes.c_int32, H, H, H)
        _CALLBACK = cb_type(handler)      # 必须保持引用，否则回调地址失效
        target = carbon.GetApplicationEventTarget()
        spec = _EventTypeSpec(_fourcc('keyb'), 5)   # kEventHotKeyPressed
        err = carbon.InstallEventHandler(target, ctypes.cast(_CALLBACK, H), 1,
                                          ctypes.byref(spec), H(), ctypes.byref(_HANDLER_REF))
        if err:
            log('mac hotkey install handler err=%s' % err)
            return False
        _CARBON, _TARGET = carbon, target
        ref1 = _register_one(carbon, target, 1, int(hide['key']), int(hide['mods']))
        ref2 = _register_one(carbon, target, 2, int(settings['key']), int(settings['mods']))
        _HOTKEY_REF, _HOTKEY_SETTINGS_REF = ref1, ref2
        _HOTKEY_OK = True
        log('mac hotkeys registered hide=0x%X settings=0x%X' %
            (int(hide['key']), int(settings['key'])))
        # 事件处理必须在有 run loop 的线程里；daemon 线程随主程序退出。
        import threading
        threading.Thread(target=core.CFRunLoopRun, daemon=True).start()
        return True
    except Exception:
        log('mac hotkey: ' + traceback.format_exc())
        return False
