# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 自动生成；路径已改为相对当前目录，便于跨机器复用。
import os

BASE = os.path.dirname(os.path.abspath(__file__))

a = Analysis(
    [os.path.join(BASE, 'app.py')],
    pathex=[],
    binaries=[],
    datas=[('styles.qss', '.'), ('icon.png', '.')],
    hiddenimports=['objc', 'AppKit', 'mac_native'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='取景框',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[os.path.join(BASE, 'app.icns')],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='取景框',
)
app = BUNDLE(
    coll,
    name='取景框.app',
    icon=os.path.join(BASE, 'app.icns'),
    bundle_identifier=None,
)
