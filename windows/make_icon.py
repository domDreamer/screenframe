# -*- coding: utf-8 -*-
"""
取景框 · 图标生成

设计：深墨绿圆角方底 + 亮绿「四角 L 形取景框」，中间完全留白。
只用一个符号表达「框出画面范围」，无渐变、无阴影、无多余装饰。
输出：app.ico（多尺寸）、icon.png（运行时）、图标/取景框_预览.png（设计稿）
"""
import os
import io
import struct
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(BASE, '图标')
os.makedirs(ART, exist_ok=True)

BG = (14, 59, 44, 255)        # 深墨绿
FG = (74, 222, 128, 255)      # 亮绿
S = 4                          # 超采样倍数，保证抗锯齿


def render(px, t=0.105, m=0.175, arm=0.285, radius=0.225, round_corner=True,
           full_frame=False):
    """画一枚图标。
    t     线宽占边长比例
    m     四角距边缘比例
    arm   L 形臂长占边长比例
    radius 圆角底半径占边长比例
    full_frame 为真时画完整细框（极小尺寸用，四角会糊成一团）
    """
    W = int(px * S)
    im = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, W - 1, W - 1], radius=int(W * radius), fill=BG)

    T, M, A = W * t, W * m, W * arm
    if full_frame:
        d.rounded_rectangle([M, M, W - M, W - M], radius=int(W * 0.085),
                            outline=FG, width=max(1, int(T)))
        return im.resize((px, px), Image.LANCZOS)

    rr = (T * 0.30) if round_corner else 0
    corners = [(M, M, 1, 1), (W - M, M, -1, 1),
               (M, W - M, 1, -1), (W - M, W - M, -1, -1)]
    for cx, cy, sx, sy in corners:
        # 横向臂
        x0, x1 = (cx, cx + sx * A) if sx > 0 else (cx - A, cx)
        y0, y1 = (cy, cy + T) if sy > 0 else (cy - T, cy)
        d.rounded_rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)],
                            radius=rr, fill=FG)
        # 纵向臂
        x0, x1 = (cx, cx + T) if sx > 0 else (cx - T, cx)
        y0, y1 = (cy, cy + sy * A) if sy > 0 else (cy - A, cy)
        d.rounded_rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)],
                            radius=rr, fill=FG)
    return im.resize((px, px), Image.LANCZOS)


def build_ico(path):
    """逐尺寸单独绘制：小尺寸加粗、直角，保证 16px 托盘里也清晰。"""
    sizes = [16, 24, 32, 48, 64, 128, 256]
    pngs = []
    for s in sizes:
        if s <= 24:
            # 16/24：四角会糊成一个环，改画干净细框
            im = render(s, t=0.135, m=0.165, full_frame=True)
        elif s <= 32:
            im = render(s, t=0.12, m=0.14, arm=0.26)
        elif s <= 48:
            im = render(s, t=0.115, m=0.15, arm=0.285)
        else:
            im = render(s, t=0.105, m=0.175, arm=0.285)
        buf = io.BytesIO()
        im.save(buf, 'PNG')
        pngs.append((s, buf.getvalue()))

    head = struct.pack('<HHH', 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries = b''
    for s, data in pngs:
        v = 0 if s >= 256 else s
        entries += struct.pack('<BBBBHHII', v, v, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    with open(path, 'wb') as f:
        f.write(head + entries + b''.join(d for _, d in pngs))
    print('ico ->', path, os.path.getsize(path), 'bytes, sizes', sizes)


def font(size, bold=False):
    for p in ('C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc',
              'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf'):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def build_preview(path):
    """一张设计展示稿：主图标 + 尺寸适配 + 深浅背景对照。"""
    W, H = 1200, 700
    im = Image.new('RGB', (W, H), (247, 249, 251))
    d = ImageDraw.Draw(im)

    def paste(icon, x, y):
        im.paste(icon, (x, y), icon)

    # 主图标
    big = render(260)
    paste(big, 72, 78)

    # 标题与定位
    d.text((380, 118), '取景框', fill=(16, 24, 40), font=font(56, True))
    d.text((382, 200), '只有主播看得见的采集边界', fill=(102, 112, 133), font=font(22))
    d.text((382, 246), '四角取景框  ·  极简单色  ·  中间留白', fill=(152, 162, 179), font=font(16))

    # 分隔线
    d.line([(72, 392), (1128, 392)], fill=(226, 232, 239), width=2)

    # 尺寸适配
    d.text((72, 420), '尺寸适配', fill=(16, 24, 40), font=font(20, True))
    xs = [80, 210, 340]
    for x, s in zip(xs, [64, 32, 16]):
        if s <= 24:
            ico = render(s, t=0.135, m=0.165, full_frame=True)
        elif s <= 32:
            ico = render(s, t=0.12, m=0.14, arm=0.26)
        else:
            ico = render(s, t=0.115, m=0.15, arm=0.285)
        paste(ico, x + (64 - s) // 2, 468 + (64 - s) // 2)
        d.text((x, 542), '%d px' % s, fill=(152, 162, 179), font=font(14))

    # 浅底 / 深底对照
    d.text((560, 420), '浅色 / 深色任务栏', fill=(16, 24, 40), font=font(20, True))
    d.rounded_rectangle([560, 462, 660, 562], radius=14, fill=(236, 240, 245))
    d.rounded_rectangle([690, 462, 790, 562], radius=14, fill=(30, 34, 40))
    for x in (588, 718):
        ico = render(72, t=0.115, m=0.15, arm=0.285)
        paste(ico, x, 476)

    d.text((850, 480), '托盘 · 任务栏 · 安装包', fill=(102, 112, 133), font=font(17))
    d.text((850, 512), '同一枚图标，全端一致', fill=(152, 162, 179), font=font(15))

    d.text((72, 640), 'ScreenFrame  /  v3.2', fill=(176, 184, 196), font=font(14))
    im.save(path)
    print('preview ->', path)


def main():
    # 运行时图标（打包进 exe）
    icon = render(512)
    icon.save(os.path.join(BASE, 'icon.png'))
    print('icon.png ->', os.path.join(BASE, 'icon.png'))
    # 主图标源文件
    render(1024).save(os.path.join(ART, '取景框_主图标.png'))
    # exe 图标
    build_ico(os.path.join(BASE, 'app.ico'))
    # 设计稿
    build_preview(os.path.join(ART, '取景框_预览.png'))


if __name__ == '__main__':
    main()
