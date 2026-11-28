# -*- coding: utf-8 -*-
"""在 M 系列 Mac 上打包「取景框」arm64 .app + zip。"""
import os
import plistlib
import shutil
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
APP = '取景框'
DIST = os.path.join(BASE, 'dist_mac')
WORK = os.path.join(BASE, 'build_mac')
OUT_ZIP = os.path.join(BASE, '取景框_Mac_arm64_v3.2.zip')


def run(cmd):
    print('+', ' '.join(cmd), flush=True)
    subprocess.check_call(cmd, cwd=BASE)


def make_icns():
    src = os.path.join(BASE, 'icon.png')
    big = os.path.join(BASE, '_icon1024.png')
    iconset = os.path.join(BASE, '_icon.iconset')
    icns = os.path.join(BASE, 'app.icns')
    shutil.rmtree(iconset, ignore_errors=True)
    os.makedirs(iconset, exist_ok=True)
    run(['sips', '-z', '1024', '1024', src, '--out', big])
    for n in (16, 32, 128, 256, 512):
        run(['sips', '-z', str(n), str(n), big,
             '--out', os.path.join(iconset, 'icon_%dx%d.png' % (n, n))])
        n2 = n * 2
        if n2 <= 1024:
            run(['sips', '-z', str(n2), str(n2), big,
                 '--out', os.path.join(iconset, 'icon_%dx%d@2x.png' % (n, n))])
    run(['iconutil', '-c', 'icns', iconset, '-o', icns])
    shutil.rmtree(iconset, ignore_errors=True)
    os.remove(big)
    return icns


def main():
    icns = make_icns()
    cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
           '--windowed', '--name', APP,
           '--icon', icns,
           '--distpath', DIST, '--workpath', WORK, '--specpath', BASE,
           '--add-data', 'styles.qss:.',
           '--add-data', 'icon.png:.',
           '--hidden-import', 'objc',
           '--hidden-import', 'AppKit',
           '--hidden-import', 'mac_native',
           os.path.join(BASE, 'app.py')]
    run(cmd)

    app_path = os.path.join(DIST, APP + '.app')
    plist_path = os.path.join(app_path, 'Contents', 'Info.plist')
    with open(plist_path, 'rb') as f:
        info = plistlib.load(f)
    info['CFBundleIdentifier'] = 'com.screenframe.mac'
    info['CFBundleDisplayName'] = APP
    info['CFBundleName'] = APP
    info['LSUIElement'] = True          # 只做菜单栏图标，不显示 Dock 图标
    info['NSHighResolutionCapable'] = True
    with open(plist_path, 'wb') as f:
        plistlib.dump(info, f)
    print('Info.plist updated:', plist_path, flush=True)

    # 本机 ad-hoc 签名，避免无签名提示；分发时仍需用户右键打开或 xattr -cr。
    try:
        run(['codesign', '--force', '--deep', '--sign', '-', app_path])
    except Exception as e:
        print('codesign skipped:', e, flush=True)

    if os.path.exists(OUT_ZIP):
        os.remove(OUT_ZIP)
    run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', app_path, OUT_ZIP])
    print('DONE ->', OUT_ZIP, flush=True)


if __name__ == '__main__':
    main()
