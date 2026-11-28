# -*- coding: utf-8 -*-
"""取景框 · 安装器（单文件 exe，内嵌程序本体）"""
import os
import sys
import shutil
import zipfile
import subprocess
import winreg
import traceback

sys.path.insert(0, os.path.join(getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__))), '_deps'))
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont
from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QPushButton, QLineEdit,
                               QCheckBox, QVBoxLayout, QHBoxLayout, QProgressBar,
                               QFileDialog, QGraphicsDropShadowEffect, QMessageBox,
                               QStackedWidget)

PRODUCT = '取景框'
VERSION = '3.2'
EXE_NAME = 'ScreenFrame.exe'
UNINST_KEY = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\ScreenFrame'
BASE = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(BASE, 'payload.zip')
ICON_PATH = os.path.join(BASE, 'icon.png')
ICON_ICO = os.path.join(BASE, 'app.ico')
DEFAULT_DIR = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')),
                           'Programs', PRODUCT)

QSS = """
/* 与主程序共用同一套 UI 令牌：白底 / #DDE3EA 描边 / 8px 圆角 / 12px #344054 文字 */
QWidget{font-family:"Microsoft YaHei UI","Microsoft YaHei","Segoe UI",sans-serif;}
#Root{background:#FFFFFF;border:1px solid #E6EBF2;border-radius:12px;}
#Title{font-size:19px;font-weight:700;color:#101828;}
#Sub{font-size:11px;color:#98A2B3;}
#Field{font-size:12px;font-weight:600;color:#344054;}
#Hint{font-size:11px;color:#98A2B3;}
#Sep{background:#F0F3F7;}
QPushButton#Primary{background:#16A34A;color:#FFFFFF;border:1px solid #16A34A;border-radius:8px;padding:10px 18px;font-size:12px;font-weight:700;}
QPushButton#Primary:hover{background:#15803D;border-color:#15803D;}
QPushButton#Primary:disabled{background:#A7D8B8;border-color:#A7D8B8;}
QPushButton#Ghost{background:#FFFFFF;color:#344054;border:1px solid #DDE3EA;border-radius:8px;padding:9px 15px;font-size:12px;}
QPushButton#Ghost:hover{background:#F2F4F7;border-color:#C3CCD8;}
QPushButton#WinClose{background:transparent;border:none;border-radius:8px;color:#667085;font-size:14px;font-weight:600;}
QPushButton#WinClose:hover{background:#FEE4E2;color:#D92D20;}
QLineEdit{background:#FFFFFF;border:1px solid #DDE3EA;border-radius:8px;padding:8px 10px;font-size:12px;color:#344054;}
QLineEdit:focus{border-color:#16A34A;}
QCheckBox{font-size:12px;color:#344054;spacing:9px;}
QCheckBox::indicator{width:17px;height:17px;border-radius:5px;border:1px solid #CFD8E3;background:#FFFFFF;}
QCheckBox::indicator:hover{border-color:#16A34A;}
QCheckBox::indicator:checked{background:#16A34A;border-color:#16A34A;}
QProgressBar{background:#EEF2F6;border:none;border-radius:5px;height:9px;text-align:center;}
QProgressBar::chunk{background:#16A34A;border-radius:5px;}
"""


def logo_icon():
    for p in (ICON_ICO, ICON_PATH):
        ic = QIcon(p)
        if not ic.isNull():
            return ic
    return QIcon()


def logo_pixmap(size):
    ic = logo_icon()
    if ic.isNull():
        return QPixmap()
    scr = QApplication.primaryScreen()
    dpr = scr.devicePixelRatio() if scr else 1.0
    n = max(1, int(round(size * dpr)))
    pm = ic.pixmap(n, n)
    pm.setDevicePixelRatio(dpr)
    return pm


def esc(s):
    return str(s).replace("'", "''")


def make_shortcut(lnk, target, workdir):
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
          "$s.TargetPath='%s';$s.WorkingDirectory='%s';"
          "$s.IconLocation='%s,0';$s.Description='%s';$s.Save()" %
          (esc(lnk), esc(target), esc(workdir), esc(target), esc(PRODUCT)))
    subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                    '-Command', ps], creationflags=0x08000000, timeout=30)


def desktop_dir():
    return os.path.join(os.environ.get('USERPROFILE', os.path.expanduser('~')), 'Desktop')


def startmenu_dir():
    return os.path.join(os.environ.get('APPDATA', ''),
                        r'Microsoft\Windows\Start Menu\Programs')


class InstallWorker(QThread):
    progress = Signal(int, str)
    done = Signal(bool, str)

    def __init__(self, target, desktop, startmenu, launch):
        super().__init__()
        self.target, self.desktop, self.startmenu, self.launch = target, desktop, startmenu, launch

    def run(self):
        try:
            self.progress.emit(5, '正在准备安装目录…')
            os.makedirs(self.target, exist_ok=True)
            self.progress.emit(15, '正在释放程序文件…')
            with zipfile.ZipFile(PAYLOAD) as z:
                z.extractall(self.target)
            exe = os.path.join(self.target, EXE_NAME)
            if not os.path.isfile(exe):
                raise RuntimeError('主程序未找到：' + exe)
            self.progress.emit(70, '正在创建快捷方式…')
            if self.desktop:
                make_shortcut(os.path.join(desktop_dir(), PRODUCT + '.lnk'), exe, self.target)
            if self.startmenu:
                make_shortcut(os.path.join(startmenu_dir(), PRODUCT + '.lnk'), exe, self.target)
            self.progress.emit(85, '正在写入卸载信息…')
            unins = os.path.join(self.target, 'uninstall.exe')
            shutil.copy2(sys.executable, unins)
            k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINST_KEY)
            winreg.SetValueEx(k, 'DisplayName', 0, winreg.REG_SZ, PRODUCT)
            winreg.SetValueEx(k, 'DisplayVersion', 0, winreg.REG_SZ, VERSION)
            winreg.SetValueEx(k, 'Publisher', 0, winreg.REG_SZ, 'Dom')
            winreg.SetValueEx(k, 'InstallLocation', 0, winreg.REG_SZ, self.target)
            winreg.SetValueEx(k, 'DisplayIcon', 0, winreg.REG_SZ, exe)
            winreg.SetValueEx(k, 'UninstallString', 0, winreg.REG_SZ,
                              '"%s" --uninstall' % unins)
            winreg.SetValueEx(k, 'NoModify', 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, 'NoRepair', 0, winreg.REG_DWORD, 1)
            winreg.CloseKey(k)
            if self.launch:
                self.progress.emit(95, '正在启动程序…')
                subprocess.Popen([exe], cwd=self.target, creationflags=0x08000000)
            self.progress.emit(100, '安装完成')
            self.done.emit(True, self.target)
        except Exception:
            self.done.emit(False, traceback.format_exc())


class Installer(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle(PRODUCT + ' 安装')
        self.setWindowIcon(logo_icon())
        self.setFixedWidth(560)
        self.drag_origin = None
        root = QWidget(self)
        root.setObjectName('Root')
        root.setAttribute(Qt.WA_StyledBackground, True)
        sh = QGraphicsDropShadowEffect(root)
        sh.setBlurRadius(30)
        sh.setOffset(0, 8)
        sh.setColor(QColor(15, 23, 42, 50))
        root.setGraphicsEffect(sh)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(13, 13, 13, 13)
        outer.addWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.title_bar())
        self.stack = QStackedWidget()
        self.stack.addWidget(self.page_setup())
        self.stack.addWidget(self.page_done())
        v.addWidget(self.stack, 1)
        self.setStyleSheet(QSS)
        # 高度按内容实测，避免固定高度把控件压扁导致文字被裁
        self.setFixedSize(560, max(420, self.sizeHint().height()))

    def title_bar(self):
        bar = QWidget()
        bar.setFixedHeight(60)
        h = QHBoxLayout(bar)
        h.setContentsMargins(22, 10, 12, 8)
        ic = QLabel()
        ic.setPixmap(logo_pixmap(34))
        ic.setFixedSize(34, 34)
        t = QLabel(PRODUCT)
        t.setObjectName('Title')
        s = QLabel('v' + VERSION + '  ·  安装')
        s.setObjectName('Sub')
        h.addWidget(ic)
        h.addWidget(t)
        h.addWidget(s)
        h.addStretch(1)
        b = QPushButton('×')
        b.setObjectName('WinClose')
        b.setFixedSize(30, 30)
        b.clicked.connect(self.close)
        h.addWidget(b)
        return bar

    def mousePressEvent(self, e):
        if e.position().y() < 62 and e.button() == Qt.LeftButton:
            self.drag_origin = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self.drag_origin:
            self.move(e.globalPosition().toPoint() - self.drag_origin)

    def mouseReleaseEvent(self, _):
        self.drag_origin = None

    def page_setup(self):
        p = QWidget()
        v = QVBoxLayout(p)
        v.setContentsMargins(26, 6, 26, 20)
        v.setSpacing(11)
        info = QLabel('「取景框」在屏幕上画一圈彩色边框，标出直播伴侣「截屏捕获」对应的实际屏幕范围；\n这圈边框只给你自己看，不会被直播画面采集。')
        info.setObjectName('Hint')
        info.setWordWrap(True)
        v.addWidget(info)
        v.addSpacing(4)
        lab = QLabel('安装位置')
        lab.setObjectName('Field')
        v.addWidget(lab)
        r = QHBoxLayout()
        self.ed_path = QLineEdit(DEFAULT_DIR)
        self.ed_path.setFixedHeight(40)
        b = QPushButton('浏览')
        b.setObjectName('Ghost')
        b.setFixedSize(72, 40)
        b.clicked.connect(self.browse)
        r.addWidget(self.ed_path, 1)
        r.addWidget(b)
        v.addLayout(r)
        v.addSpacing(4)
        self.cb_desktop = QCheckBox('创建桌面快捷方式')
        self.cb_desktop.setChecked(True)
        self.cb_start = QCheckBox('创建开始菜单快捷方式')
        self.cb_start.setChecked(True)
        self.cb_launch = QCheckBox('安装完成后立即启动')
        self.cb_launch.setChecked(True)
        for c in (self.cb_desktop, self.cb_start, self.cb_launch):
            c.setMinimumHeight(26)
            v.addWidget(c)
        v.addSpacing(6)
        self.bar = QProgressBar()
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        v.addWidget(self.bar)
        self.lbl_status = QLabel('准备就绪')
        self.lbl_status.setObjectName('Hint')
        v.addWidget(self.lbl_status)
        v.addStretch(1)
        h = QHBoxLayout()
        h.addStretch(1)
        bc = QPushButton('取消')
        bc.setObjectName('Ghost')
        bc.setFixedHeight(42)
        bc.setMinimumWidth(92)
        bc.clicked.connect(self.close)
        self.btn_go = QPushButton('立即安装')
        self.btn_go.setObjectName('Primary')
        self.btn_go.setFixedHeight(42)
        self.btn_go.setMinimumWidth(116)
        self.btn_go.clicked.connect(self.start_install)
        h.addWidget(bc)
        h.addWidget(self.btn_go)
        v.addLayout(h)
        return p

    def page_done(self):
        p = QWidget()
        v = QVBoxLayout(p)
        v.setContentsMargins(30, 30, 30, 30)
        v.setSpacing(14)
        ok = QLabel('✓')
        ok.setStyleSheet('font-size:46px;color:#16A34A;font-weight:700;')
        ok.setAlignment(Qt.AlignCenter)
        t = QLabel('安装完成')
        t.setObjectName('Title')
        t.setAlignment(Qt.AlignCenter)
        s = QLabel('程序已安装，托盘图标在任务栏右下角。\n右键托盘可打开常用功能和设置页面。')
        s.setObjectName('Hint')
        s.setAlignment(Qt.AlignCenter)
        s.setWordWrap(True)
        self.lbl_path = QLabel('')
        self.lbl_path.setObjectName('Hint')
        self.lbl_path.setAlignment(Qt.AlignCenter)
        v.addStretch(1)
        for w in (ok, t, s, self.lbl_path):
            v.addWidget(w)
        v.addStretch(1)
        b = QPushButton('完成')
        b.setObjectName('Primary')
        b.setFixedSize(150, 42)
        b.clicked.connect(self.close)
        hb = QHBoxLayout()
        hb.addStretch(1)
        hb.addWidget(b)
        hb.addStretch(1)
        v.addLayout(hb)
        return p

    def browse(self):
        d = QFileDialog.getExistingDirectory(self, '选择安装位置', self.ed_path.text())
        if d:
            self.ed_path.setText(os.path.join(d, PRODUCT) if not d.endswith(PRODUCT) else d)

    def start_install(self):
        target = self.ed_path.text().strip()
        if not target:
            QMessageBox.warning(self, PRODUCT, '请选择安装位置')
            return
        self.btn_go.setEnabled(False)
        self.worker = InstallWorker(target, self.cb_desktop.isChecked(),
                                    self.cb_start.isChecked(), self.cb_launch.isChecked())
        self.worker.progress.connect(lambda v, s: (self.bar.setValue(v), self.lbl_status.setText(s)))
        self.worker.done.connect(self.on_done)
        self.worker.start()

    def on_done(self, ok, msg):
        self.btn_go.setEnabled(True)
        if ok:
            self.lbl_path.setText('安装位置：' + msg)
            self.stack.setCurrentIndex(1)
        else:
            QMessageBox.critical(self, PRODUCT, '安装失败：\n' + msg[-600:])


def uninstall():
    app = QApplication(sys.argv)
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINST_KEY, 0, winreg.KEY_READ)
        loc = winreg.QueryValueEx(k, 'InstallLocation')[0]
        winreg.CloseKey(k)
    except Exception:
        QMessageBox.information(None, PRODUCT, '未找到已安装的程序。')
        return
    r = QMessageBox.question(None, PRODUCT,
                             '确定要卸载「%s」吗？\n\n安装位置：%s' % (PRODUCT, loc),
                             QMessageBox.Yes | QMessageBox.No)
    if r != QMessageBox.Yes:
        return
    try:
        for d in (desktop_dir(), startmenu_dir()):
            p = os.path.join(d, PRODUCT + '.lnk')
            if os.path.isfile(p):
                os.remove(p)
        shutil.rmtree(loc, ignore_errors=True)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINST_KEY)
        try:
            rk = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r'Software\Microsoft\Windows\CurrentVersion\Run',
                                0, winreg.KEY_SET_VALUE)
            winreg.DeleteValue(rk, 'ScreenFrame')
            winreg.CloseKey(rk)
        except Exception:
            pass
        QMessageBox.information(None, PRODUCT, '卸载完成。')
    except Exception:
        QMessageBox.critical(None, PRODUCT, '卸载失败：\n' + traceback.format_exc())


def silent_install():
    """无人值守安装，用于自测与批量部署。"""
    target = DEFAULT_DIR
    os.makedirs(target, exist_ok=True)
    with zipfile.ZipFile(PAYLOAD) as z:
        z.extractall(target)
    exe = os.path.join(target, EXE_NAME)
    if not os.path.isfile(exe):
        raise RuntimeError('主程序未找到：' + exe)
    make_shortcut(os.path.join(desktop_dir(), PRODUCT + '.lnk'), exe, target)
    make_shortcut(os.path.join(startmenu_dir(), PRODUCT + '.lnk'), exe, target)
    unins = os.path.join(target, 'uninstall.exe')
    if not os.path.exists(unins):
        shutil.copy2(sys.executable, unins)
    k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINST_KEY)
    winreg.SetValueEx(k, 'DisplayName', 0, winreg.REG_SZ, PRODUCT)
    winreg.SetValueEx(k, 'DisplayVersion', 0, winreg.REG_SZ, VERSION)
    winreg.SetValueEx(k, 'Publisher', 0, winreg.REG_SZ, 'Dom')
    winreg.SetValueEx(k, 'InstallLocation', 0, winreg.REG_SZ, target)
    winreg.SetValueEx(k, 'DisplayIcon', 0, winreg.REG_SZ, exe)
    winreg.SetValueEx(k, 'UninstallString', 0, winreg.REG_SZ, '"%s" --uninstall' % unins)
    winreg.CloseKey(k)
    subprocess.Popen([exe], cwd=target, creationflags=0x08000000)
    with open(os.path.join(os.environ.get('TEMP', '.'), 'screenframe_install.log'),
              'w', encoding='utf-8') as f:
        f.write('installed: %s\n' % target)


def main():
    if '--silent' in sys.argv:
        silent_install()
        return
    if '--uninstall' in sys.argv:
        uninstall()
        return
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    w = Installer()
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
