# 取景框（ScreenFrame）

直播时在屏幕上画一圈彩色边框，只有主播自己看得见，用来对齐直播软件实际截取的画面范围。框能拖动、缩放、锁定。

Windows 版和 Mac 版是同一套功能的两个独立实现，界面长得一样（白底圆角卡片、灰字、无阴影菜单），平台相关的代码各写各的。

- Windows 版 v3.2：调用了系统接口，观众确实抓不到这圈边框。
- Mac 版 v3.2（Apple Silicon）：macOS 没有对口的公开接口，只能尽量设置，再提供一个副屏兜底方案。

两端都已支持：自定义「显示 / 隐藏」和「打开设置」两个全局快捷键；微调步长 1 / 2 / 5 / 10 像素；点框内任意位置选中整框、点边或角切换调整目标；记住上次位置（跨屏会认出原屏幕，屏不在就回主屏最后坐标）；设置页打开时任务栏 / Dock 显示程序图标，关闭或收起后图标消失。边框颜色可切换，启动时一律默认显示。

## 效果图

| 说明 | 预览 |
|---|---|
| Mac 设置页（显示 / 位置尺寸） | ![设置页](screenshots/01-settings.png) |
| Mac 设置页（微调 / 行为 / 防采集自检） | ![设置页下](screenshots/02-settings-detail.png) |
| 取景边框与操作提示（Mac） | ![边框悬停](screenshots/03-frame-hover.png) |
| 框内信息卡（Mac） | ![信息卡](screenshots/04-info-card.png) |
| macOS 原生右键菜单 | ![原生菜单](screenshots/05-native-menu.png) |

## 关于防采集

| 平台 | 具体做法 | 实际效果 |
|---|---|---|
| Windows | `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` | 主流采集工具抓不到 |
| Mac | 遗留属性 `sharingType=none` 加提示，再给副屏方案 | 尽力而为，现代截屏路径不保证抓不到 |

有一点得说清楚：macOS 到现在都没有公开接口能拦住窗口被截屏或录屏。ScreenCaptureKit 的排除能力在采集方手里，被采集的窗口没法强制自己消失。所以如果在直播伴侣预览里还能看到边框，就换副屏方案，把取景框放到没被采集的那块屏幕上。

不管用哪个平台，开播前都用直播伴侣预览一下，或者录 10 秒回放，确认观众画面里没有边框。这一步别省。

## Windows 版（v3.2）

### 安装

双击 `windows/取景框_安装包.exe`，选个位置装。默认装在 `%LOCALAPPDATA%\Programs\取景框`。

### 使用

- 托盘图标左键显示 / 隐藏边框，右键弹菜单
- 框内右键弹的是同一个菜单
- `Ctrl + Alt + G` 显示 / 隐藏
- 没锁定时，框内拖动整体移动，拖边或角改大小，框里显示坐标和尺寸
- 锁定后窗口鼠标穿透，信息卡隐藏
- 方向键微调：先点中某条边或某个角，再按方向键；按住 `Shift` 步长变 10 倍

配置在 `%APPDATA%\ScreenFrame\config.json`，日志在 `%APPDATA%\ScreenFrame\error.log`。更多细节看 [windows/使用说明.txt](windows/使用说明.txt)。

### 自己打包

需要 Windows + Python 3 + PySide6 + PyInstaller。

```bat
python build_exe.py
```

打包走两步：PyInstaller `--onedir` 生成程序本体，压成 `payload.zip`；再用 `--onefile` 把安装器和 payload 合成 `取景框_安装包.exe`。

## Mac 版 v3.2（Apple Silicon）

### 安装

1. 解压 `mac/取景框_Mac_arm64_v3.2.zip`，把 `取景框.app` 拖进「应用程序」。
2. 第一次打开，在访达里右键 App → 打开。要是被系统拦了，执行 `xattr -cr /Applications/取景框.app`。
   程序用的是本机临时签名，没做 Apple 公证，所以会有这一步。
3. 启动后只在菜单栏显示图标；打开设置页时 Dock 图标会临时出现，关闭设置页后自动消失。

适用 Apple Silicon（M1/M2/M3/M4），建议 macOS 12 以上。arm64 架构，Intel Mac 用不了。

### 使用

- 菜单栏图标左键、右键都弹原生菜单
- 框内右键弹的是同一个原生菜单
- `Ctrl + Option + G` 显示 / 隐藏（按物理键位，Option 就是 Windows 键盘 Alt 那个位置）
- 没锁定时，框内拖动移动，边和角拖动缩放
- 方向键微调同 Windows 版

配置与日志在 `~/Library/Application Support/ScreenFrame/`。更多细节看 [mac/使用说明_Mac.txt](mac/使用说明_Mac.txt)。

### 自己打包

需要 macOS + Python 3.9 + PySide6 + PyObjC + PyInstaller。

```bash
cd mac
python3 -m venv ../venv
../venv/bin/pip install PySide6 pyobjc PyInstaller
../venv/bin/python build_mac.py
```

## 目录结构

```
.
├── windows/                    Windows v3.2（真防采集）
│   ├── app.py                  主程序
│   ├── styles.qss              界面样式
│   ├── installer.py            安装器源码
│   ├── build_exe.py            打包脚本
│   ├── make_icon.py            图标生成脚本
│   ├── 使用说明.txt
│   ├── app.ico / icon.png      图标
│   └── 取景框_安装包.exe        最终安装包
├── mac/                        macOS v3.2（Apple Silicon）
│   ├── app.py                  主程序
│   ├── mac_native.py           macOS 原生适配层
│   ├── styles.qss              界面样式
│   ├── build_mac.py            打包脚本
│   ├── 取景框.spec             PyInstaller 配置（相对路径）
│   ├── 使用说明_Mac.txt
│   ├── app.icns / app.ico / icon.png  图标
│   └── 取景框_Mac_arm64_v3.2.zip  最终安装包
└── screenshots/                产品效果图（5 张）
```

## 许可证

MIT，见 [LICENSE](LICENSE)。
