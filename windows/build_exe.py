# -*- coding: utf-8 -*-
"""构建脚本：程序 -> 独立目录 -> payload.zip -> 单文件安装包 exe"""
import os
import sys
import io
import struct
import shutil
import zipfile
import subprocess

BASE = os.path.dirname(os.path.abspath(__file__))
DEPS = os.path.join(BASE, '_deps')
WORK = os.path.join(BASE, '_build')
DIST = os.path.join(BASE, 'dist')
OUT = os.path.join(BASE, '安装包')
ICO = os.path.join(BASE, 'app.ico')
ICON_PNG = os.path.join(BASE, 'icon.png')
PAYLOAD = os.path.join(BASE, 'payload.zip')
APP = os.path.join(BASE, 'app.py')
INSTALLER = os.path.join(BASE, 'installer.py')
QSS = os.path.join(BASE, 'styles.qss')
NAME = 'ScreenFrame'

sys.path.insert(0, DEPS)


def ensure_assets():
    """图标由 make_icon.py 统一生成，避免打包脚本和设计稿脱节。"""
    if os.path.isfile(ICO) and os.path.isfile(ICON_PNG):
        return
    print('generating icon assets...', flush=True)
    r = subprocess.run([sys.executable, os.path.join(BASE, 'make_icon.py')], cwd=BASE)
    if r.returncode != 0:
        raise SystemExit('图标生成失败')


def pyinstaller(args):
    env = dict(os.environ)
    env['PYTHONPATH'] = DEPS + os.pathsep + env.get('PYTHONPATH', '')
    cmd = [sys.executable, '-m', 'PyInstaller'] + args
    print('RUN', ' '.join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=BASE, env=env)
    if r.returncode != 0:
        raise SystemExit('PyInstaller failed: %s' % r.returncode)


def main():
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    ensure_assets()

    # 1) 主程序 -> 独立目录
    pyinstaller([
        '--noconfirm', '--clean', '--windowed', '--onedir',
        '--name', NAME,
        '--icon', ICO,
        '--add-data', QSS + ';.',
        '--add-data', ICON_PNG + ';.',
        '--add-data', ICO + ';.',
        '--distpath', DIST,
        '--workpath', WORK,
        '--specpath', WORK,
        APP,
    ])
    app_dir = os.path.join(DIST, NAME)
    if not os.path.isdir(app_dir):
        raise SystemExit('dist not found: ' + app_dir)

    # 2) 压缩成 payload
    if os.path.exists(PAYLOAD):
        os.remove(PAYLOAD)
    with zipfile.ZipFile(PAYLOAD, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for root, _, files in os.walk(app_dir):
            for fn in files:
                full = os.path.join(root, fn)
                z.write(full, os.path.relpath(full, app_dir))
    print('payload ok', round(os.path.getsize(PAYLOAD) / 1024 / 1024, 1), 'MB', flush=True)

    # 3) 安装器 -> 单文件 exe
    pyinstaller([
        '--noconfirm', '--clean', '--windowed', '--onefile',
        '--name', '取景框_安装包',
        '--icon', ICO,
        '--add-data', PAYLOAD + ';.',
        '--add-data', ICON_PNG + ';.',
        '--add-data', ICO + ';.',
        '--distpath', OUT,
        '--workpath', WORK,
        '--specpath', WORK,
        INSTALLER,
    ])
    print('DONE ->', os.path.join(OUT, '取景框_安装包.exe'), flush=True)


if __name__ == '__main__':
    main()
