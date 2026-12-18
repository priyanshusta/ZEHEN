"""Draws ZEHEN's icon: the furry buddy itself, painted by ZEHEN's own BuddyArt (zehen.py), at every size Windows uses.
Run: python tools/make_icon.py  ->  zehen.ico (16-256 px) and docs/media/buddy.png (512 px).
(The installer's logo, installer/buddy.png, is the same buddy looking towards the name, rendered with the installer's film.)"""
import importlib.util
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
FPS = 30


def load_zehen():
    argv, sys.argv = sys.argv, ["zehen"]
    spec = importlib.util.spec_from_file_location("zehen_src", ROOT / "zehen.py")
    z = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(z)
    sys.argv = argv
    return z


def buddy(r=240, size=1024):
    """The buddy at rest, looking at you, on a transparent square of size px (RGBA)."""
    z = load_zehen()
    art = z.BuddyArt(r / 15, r)
    state = {"props": [], "kind": "idle", "t": 0.0, "ball": (0, 0), "mode": "idle", "level": 0.0, "voice": None,
             "tip": None, "calm": False, "home": True, "shadow": False}
    for j in range(int(2.5 * FPS)):  # let the fur and the eyes settle
        img = art.frame(j / FPS, dict(state, bodies=[z._B(look=(0.1, 0.15), eyes="open", mouth="smile")]), r)
    x, y, w, h = cv2.boundingRect((img[..., 3] > 0).astype(np.uint8))
    bgra = img[y:y + h, x:x + w].astype(np.float32)
    al = bgra[..., 3:4] / 255.0
    rgb = np.where(al > 0, bgra[..., 2::-1] / np.maximum(al, 1e-6), 0)  # premultiplied BGR -> straight RGB
    crop = np.dstack([np.clip(rgb, 0, 255), bgra[..., 3:4]]).astype(np.uint8)
    n = max(h, w)
    sq = np.zeros((n, n, 4), np.uint8)
    sq[(n - h) // 2:(n - h) // 2 + h, (n - w) // 2:(n - w) // 2 + w] = crop
    pad = size // 64  # a hair of room, so no fur touches the edge
    out = Image.new("RGBA", (size, size))
    out.paste(Image.fromarray(sq).resize((size - 2 * pad,) * 2, Image.LANCZOS), (pad, pad))
    return out


if __name__ == "__main__":
    big = buddy()
    sizes = [16, 24, 32, 48, 64, 128, 256]
    big.resize((256, 256), Image.LANCZOS).save(ROOT / "zehen.ico", sizes=[(s, s) for s in sizes])
    (ROOT / "docs" / "media").mkdir(parents=True, exist_ok=True)
    big.resize((512, 512), Image.LANCZOS).save(ROOT / "docs" / "media" / "buddy.png", optimize=True)
    print("zehen.ico and docs/media/buddy.png written")
