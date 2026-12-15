"""生成 GitHub Social Preview（1280×640 PNG）。"""
import pathlib

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 640
ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "social-preview.png"

FONT_BD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_RG = r"C:\Windows\Fonts\msyh.ttc"


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size, index=0)


def lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))  # type: ignore[return-value]


# ── 背景：深色渐变 ─────────────────────────────────────────────
base = Image.new("RGB", (W, H), "#0b1020")
px = base.load()
top_left, bottom_right = (11, 16, 32), (23, 31, 54)
for y in range(H):
    for x in range(0, W, 4):
        c = lerp(top_left, bottom_right, (x / W + y / H) / 2)
        for dx in range(4):
            if x + dx < W:
                px[x + dx, y] = c

# ── 流光：彩色光晕 ───────────────────────────────────────────
glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
gd = ImageDraw.Draw(glow)
for cx, cy, rx, ry, color, alpha in [
    (250, 140, 430, 300, (79, 70, 229), 150),
    (830, 90, 420, 280, (139, 92, 246), 135),
    (1090, 520, 420, 300, (6, 182, 212), 110),
    (430, 560, 380, 240, (217, 70, 239), 80),
]:
    gd.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=color + (alpha,))
glow = glow.filter(ImageFilter.GaussianBlur(130))
base = Image.alpha_composite(base.convert("RGBA"), glow)

# ── 点阵纹理 ────────────────────────────────────────────────
dots = Image.new("RGBA", (W, H), (0, 0, 0, 0))
dd = ImageDraw.Draw(dots)
for y in range(0, H, 30):
    for x in range(0, W, 30):
        dd.ellipse([x, y, x + 2, y + 2], fill=(199, 210, 254, 26))
base = Image.alpha_composite(base, dots)

# ── 右侧：层级轮廓 ──────────────────────────────────────────
outline = Image.new("RGBA", (W, H), (0, 0, 0, 0))
od = ImageDraw.Draw(outline)
for i, (x, y) in enumerate([(900, 150), (950, 205), (1000, 260)]):
    od.rounded_rectangle([x, y, x + 220, y + 140], radius=18,
                         outline=(191, 219, 254, 40 - i * 8), width=2)
base = Image.alpha_composite(base, outline)

# ── 品牌图标（与 BrandMark 同形）─────────────────────────────
ICON = 112
icon = Image.new("RGBA", (ICON, ICON), (0, 0, 0, 0))
grad = Image.new("RGBA", (ICON, ICON))
gp = grad.load()
stops = [(37, 99, 235), (99, 102, 241), (139, 92, 246)]
for y in range(ICON):
    for x in range(ICON):
        t = (x / ICON + y / ICON) / 2
        seg = min(int(t * 2), 1)
        local = t * 2 - seg
        gp[x, y] = lerp(stops[seg], stops[seg + 1], local) + (255,)
mask = Image.new("L", (ICON, ICON), 0)
ImageDraw.Draw(mask).rounded_rectangle([0, 0, ICON - 1, ICON - 1], radius=ICON * 0.25, fill=255)
icon.paste(grad, (0, 0), mask)
idr = ImageDraw.Draw(icon)
c = ICON / 2
sat = ICON * 0.25
for sx, sy in [(-1, -1), (1, -1), (-1, 1), (1, 1)]:
    idr.line([c, c, c + sx * sat, c + sy * sat], fill=(255, 255, 255, 153), width=5)
for sx, sy in [(0, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)]:
    r = ICON * 0.106 if (sx, sy) == (0, 0) else ICON * 0.069
    a = 255 if (sx, sy) == (0, 0) else 204
    idr.ellipse([c + sx * sat - r, c + sy * sat - r, c + sx * sat + r, c + sy * sat + r],
                fill=(255, 255, 255, a))

base.alpha_composite(icon, (96, 92))

# ── 文字 ────────────────────────────────────────────────────
dr = ImageDraw.Draw(base)
dr.text((96, 240), "SkillHub", font=font(FONT_BD, 112), fill=(255, 255, 255))
dr.text((100, 380), "本地 AI Skill 管理平台", font=font(FONT_BD, 40), fill=(199, 210, 254))
dr.text(
    (100, 444),
    "用 Adapter 定义能力，用 Skill 描述能力，再一次同步给所有 Agent。",
    font=font(FONT_RG, 26),
    fill=(148, 163, 184),
)

# ── 底部标签 ────────────────────────────────────────────────
chips = ["Adapter", "Skill", "Agent", "Environment"]
x = 100
y = 530
for text in chips:
    f = font(FONT_RG, 22)
    tw = dr.textlength(text, font=f)
    box = [x, y, x + tw + 44, y + 46]
    dr.rounded_rectangle(box, radius=23, fill=(241, 245, 249, 235), outline=(148, 163, 184, 120), width=1)
    dr.text((x + 22, y + 8), text, font=f, fill=(15, 23, 42))
    x = box[2] + 14

# 右下角小字
#dr.text((884, 566), "Python · Vue 3 · 无数据库", font=font(FONT_RG, 20), fill=(100, 116, 139))

OUT.parent.mkdir(parents=True, exist_ok=True)
base.convert("RGB").save(OUT, "PNG", optimize=True)
print("saved", OUT, Image.open(OUT).size)
