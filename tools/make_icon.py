"""Draws ZEHEN's icon: the buddy itself, a glossy glass drop with a face, at every size Windows uses.
Run: python tools/make_icon.py  ->  zehen.ico (16-256 px), docs/media/buddy.png (512 px), installer/buddy.png."""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
N = 1024  # drawn big, then scaled down: smooth edges at every size


def buddy(face=True):
    R = N * 0.33
    tx = ty = N * 0.13  # the tip, where it clicks
    cx, cy = tx + R * 1.25, ty + R * 1.25  # the orb sits down-right of its tip, like a pointer's body
    theta = math.atan2(ty - cy, tx - cx)
    span = math.acos(R / math.hypot(tx - cx, ty - cy))
    body = [(tx, ty)] + [(cx + R * math.cos(theta + span + k * (2 * math.pi - 2 * span) / 96),
                          cy + R * math.sin(theta + span + k * (2 * math.pi - 2 * span) / 96)) for k in range(97)]
    mask = Image.new("L", (N, N))
    ImageDraw.Draw(mask).polygon(body, fill=255)

    shadow = Image.new("RGBA", (N, N))
    ImageDraw.Draw(shadow).polygon([(x + N * 0.02, y + N * 0.035) for x, y in body], fill=(0, 20, 30, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(N * 0.025))

    glass = Image.new("RGBA", (N, N), "#0a93ad")  # lit from the top left: shades of cyan, softly blended
    d = ImageDraw.Draw(glass)
    for scale, off, col in ((0.86, 0.12, "#17bcd6"), (0.66, 0.24, "#3fe0f5"), (0.38, 0.40, "#8ff4ff")):
        r, ox, oy = R * scale, cx - R * off, cy - R * off
        d.ellipse((ox - r, oy - r, ox + r, oy + r), fill=col)
    glass = glass.filter(ImageFilter.GaussianBlur(R * 0.12))
    img = Image.alpha_composite(Image.new("RGBA", (N, N)), shadow)
    img.paste(glass, (0, 0), mask)

    over = Image.new("RGBA", (N, N))
    d = ImageDraw.Draw(over)
    hx, hy = cx - R * 0.48, cy - R * 0.52  # the shine
    d.ellipse((hx - R * 0.2, hy - R * 0.13, hx + R * 0.2, hy + R * 0.13), fill=(239, 254, 255, 235))
    d.line(body + [body[0]], fill="#c9fbff", width=int(N * 0.012), joint="curve")
    if face:
        for ex in (-0.34, 0.30):
            ex, ey = cx + ex * R, cy + 0.04 * R
            d.ellipse((ex - R * 0.17, ey - R * 0.23, ex + R * 0.17, ey + R * 0.23), fill="white")
            px, py = ex - R * 0.035, ey - R * 0.045  # looking up at you, a little towards its tip
            d.ellipse((px - R * 0.1, py - R * 0.1, px + R * 0.1, py + R * 0.1), fill="#06222b")
            d.ellipse((px - R * 0.06, py - R * 0.075, px - R * 0.01, py - R * 0.025), fill="white")  # a sparkle
            d.ellipse((ex - R * 0.13, ey + R * 0.3, ex + R * 0.09, ey + R * 0.4), fill=(255, 158, 192, 200))
        d.arc((cx - R * 0.12, cy + R * 0.26, cx + R * 0.1, cy + R * 0.44), 20, 160, fill="#06222b",
              width=int(N * 0.012))  # a small smile
    return Image.alpha_composite(img, over)


if __name__ == "__main__":
    big = buddy()
    sizes = [16, 24, 32, 48, 64, 128, 256]
    big.resize((256, 256), Image.LANCZOS).save(ROOT / "zehen.ico", sizes=[(s, s) for s in sizes])
    (ROOT / "docs" / "media").mkdir(parents=True, exist_ok=True)
    big.resize((512, 512), Image.LANCZOS).save(ROOT / "docs" / "media" / "buddy.png")
    big.resize((88, 88), Image.LANCZOS).save(ROOT / "installer" / "buddy.png")  # the installer's logo, pre-sized
    print("zehen.ico, docs/media/buddy.png and installer/buddy.png written")
