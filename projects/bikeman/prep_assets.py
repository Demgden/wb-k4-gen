# -*- coding: utf-8 -*-
"""prep_assets.py — 把 Tour-de-Bike 素材缩放/裁边后输出 assets.js（Node dataURI 模块）

缩放策略（舞台 1280x720，世界单位沿用原版：车长 120、轮半径 40）：
  - 车架 14 帧 x 3 辆车：0.4x 缩放 + 12px 透明边距（锚点不在边缘，pixi 更稳）
      原图 595x651，锚点（后轴）= (0, 570)（左上原点，y 向下）
      缩放后 238x260，锚点 (0, 228)；加 12px 边距 → 262x284，锚点 (12, 240)
      显示宽度 = 120 世界像素 → actor scale = 120/238*100 = 50.42
  - 轮辋 rafek：120x120，锚点中心 (60,60)，显示 80 → scale 66.67
  - 金币：60x60，显示 40 → scale 66.67
  - 食物（原在 1920 宽屏幕上显示 70/120/85 宽，折算到 1280 → x0.667）：
      香蕉 70x87（显示 46.7x58.2）、能量棒 120x34（显示 80x22.5）、鸡肉 85x55（显示 56.7x36.7）
      scale 66.67
  - 音效 6 个 mp3 原样 base64
"""
import base64
import io
import os
import sys

from PIL import Image

SRC = r"G:\celeste\Tour-de-Bike-main"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets.js")

PAD = 12


def datauri(png_bytes):
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")


def load(path):
    return Image.open(path).convert("RGBA")


def save_png(img):
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def scale_to(img, w, h):
    return img.resize((w, h), Image.LANCZOS)


def pad(img, p=PAD):
    w, h = img.size
    out = Image.new("RGBA", (w + 2 * p, h + 2 * p), (0, 0, 0, 0))
    out.paste(img, (p, p))
    return out


def main():
    lines = [
        "// assets.js — 由 prep_assets.py 自动生成，请勿手改",
        "// Tour-de-Bike 素材缩放后的 dataURI（舞台 1280x720）",
        "",
    ]

    # ---- 车架 3 辆 x 14 帧 ----
    total = 0
    frames = {}   # bike -> [datauri x14]
    for bike in range(3):
        uris = []
        for i in range(14):
            img = load(os.path.join(SRC, "img", str(bike), "kolo%04d.png" % i))
            img = scale_to(img, 238, 260)
            img = pad(img)                      # 262x284，锚点 (12,240)
            b = save_png(img)
            total += len(b)
            uris.append(datauri(b))
        frames[bike] = uris
    for bike in range(3):
        lines.append("const BIKE%d = [" % bike)
        for u in frames[bike]:
            lines.append('  "%s",' % u)
        lines.append("];")
        lines.append("")

    # ---- 轮辋 ----
    img = pad(scale_to(load(os.path.join(SRC, "img", "rafek.png")), 120, 120))
    b = save_png(img); total += len(b)
    lines.append('const RIM = "%s";' % datauri(b)); lines.append("")

    # ---- 金币 ----
    img = scale_to(load(os.path.join(SRC, "img", "mince.png")), 60, 60)
    b = save_png(img); total += len(b)
    lines.append('const COIN = "%s";' % datauri(b)); lines.append("")

    # ---- 食物 ----
    foods = [
        ("BANANA", "banan.png", 70, 87),
        ("BAR", "tycinka.png", 120, 34),
        ("CHICKEN", "kure.png", 85, 55),
    ]
    for name, fn, w, h in foods:
        img = scale_to(load(os.path.join(SRC, "img", fn)), w, h)
        b = save_png(img); total += len(b)
        lines.append('const %s = "%s";' % (name, datauri(b))); lines.append("")

    # ---- 速度表盘（原图 868x837，actor scale 30.76 → 显示 266.7x257.4 ≈ 原版 400x400×0.667）----
    img = load(os.path.join(SRC, "img", "tachometr.png"))
    b = save_png(img); total += len(b)
    lines.append('const TACHO = "%s";' % datauri(b)); lines.append("")

    # ---- 云 / 星（image_stamp 用；尺寸 = 原版屏幕像素 × 0.667）----
    # 云：原版 mrak 474x267 减半 → 237x134 屏幕 px → ×0.667 = 158x89 逻辑单位
    img = scale_to(load(os.path.join(SRC, "img", "mrak.png")), 158, 89)
    b = save_png(img); total += len(b)
    lines.append('const MRAK = "%s";' % datauri(b)); lines.append("")
    # 星：原版 hvezda 351x335 减半 → 88x84 屏幕 px → ×0.667 = 59x56 逻辑单位
    img = scale_to(load(os.path.join(SRC, "img", "mapy", "hvezda.png")), 59, 56)
    b = save_png(img); total += len(b)
    lines.append('const STAR = "%s";' % datauri(b)); lines.append("")

    # ---- 指针（生成 120x6 红线，锚点 (0,3)，actor scale 94.4 → 显示 113.3x5.7）----
    from PIL import ImageDraw
    img = Image.new("RGBA", (120, 6), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, 119, 5], fill=(255, 0, 0, 255))
    b = save_png(img); total += len(b)
    lines.append('const NEEDLE = "%s";' % datauri(b)); lines.append("")

    # ---- 音效 ----
    sounds = ["coin", "flip", "jidlo_eat", "smrt", "ui_click", "start"]
    for s in sounds:
        p = os.path.join(SRC, "sounds", s + ".mp3")
        with open(p, "rb") as f:
            raw = f.read()
        total += len(raw)
        lines.append('const SND_%s = "data:audio/mpeg;base64,%s";'
                     % (s.upper(), base64.b64encode(raw).decode("ascii")))
        lines.append("")

    lines.append("module.exports = {")
    for bike in range(3):
        lines.append("  BIKE%d," % bike)
    lines.append("  RIM, COIN, BANANA, BAR, CHICKEN, TACHO, MRAK, STAR, NEEDLE,")
    for s in sounds:
        lines.append("  SND_%s," % s.upper())
    lines.append("};")

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("wrote", OUT, "%.1f KB (raw image/audio bytes %.1f KB)" % (os.path.getsize(OUT) / 1024, total / 1024))


if __name__ == "__main__":
    main()
