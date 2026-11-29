#!/usr/bin/env python3
"""Build committed, deterministic web images from the Facebook-page assets.

Source files live outside the repo (gray-county-watch-fb-assets/). This script
is not part of the daily rebuild. Re-run it only when the source graphics change.

post-3.jpg is intentionally not published: it shows a private landowner name
and parcel legal description (Llewellyn J. Balster, NW 1/4 17-28-28).
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SRC = Path("/workspace/gray-county-watch-fb-assets")
OUT = ROOT / "img"

# Fixed encoder settings so a rerun produces the same bytes.
JPEG = dict(quality=82, optimize=True, progressive=False, subsampling=0)
WEBP = dict(quality=80, method=6)


def save_jpeg(im: Image.Image, path: Path, **extra) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rgb = im.convert("RGB")
    opts = {**JPEG, **extra}
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", **opts)
    path.write_bytes(buf.getvalue())


def save_webp(im: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    im.save(buf, format="WEBP", **WEBP)
    path.write_bytes(buf.getvalue())


def save_png(im: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    path.write_bytes(buf.getvalue())


def fit_square(im: Image.Image, size: int) -> Image.Image:
    im = im.convert("RGB")
    im = im.resize((size, size), Image.Resampling.LANCZOS)
    return im


def width_fit(im: Image.Image, width: int) -> Image.Image:
    im = im.convert("RGB")
    if im.width <= width:
        return im
    height = max(1, round(im.height * (width / im.width)))
    return im.resize((width, height), Image.Resampling.LANCZOS)


def cover_crop(im: Image.Image, width: int, height: int, *, left_bias: float = 0.15) -> Image.Image:
    """Crop to aspect, slightly left-weighted so the logo stays in frame, then scale."""
    im = im.convert("RGB")
    target = width / height
    src = im.width / im.height
    if src > target:
        new_w = int(im.height * target)
        # bias toward the left (logo / title on the Gray County Watch cover)
        max_x = im.width - new_w
        x = int(max_x * left_bias)
        im = im.crop((x, 0, x + new_w, im.height))
    elif src < target:
        new_h = int(im.width / target)
        y = (im.height - new_h) // 2
        im = im.crop((0, y, im.width, y + new_h))
    return im.resize((width, height), Image.Resampling.LANCZOS)


def main() -> int:
    if not (SRC / "profile.jpg").exists():
        print(f"missing source images in {SRC}", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)

    profile = Image.open(SRC / "profile.jpg")
    cover = Image.open(SRC / "cover.png")

    # Header / identity
    for size, name in ((512, "logo"), (128, "logo-128"), (96, "logo-96")):
        sq = fit_square(profile, size)
        save_jpeg(sq, OUT / f"{name}.jpg")
        save_webp(sq, OUT / f"{name}.webp")

    icon180 = fit_square(profile, 180)
    save_png(icon180, OUT / "apple-touch-icon.png")
    save_png(fit_square(profile, 32), OUT / "favicon-32.png")
    save_png(fit_square(profile, 16), OUT / "favicon-16.png")
    # Multi-size ICO for browsers that ask for /favicon.ico at the site root
    ico_path = ROOT / "favicon.ico"
    icon180.resize((32, 32), Image.Resampling.LANCZOS).save(
        ico_path, format="ICO", sizes=[(16, 16), (32, 32)]
    )
    # Also keep a copy under img/ for pages not at the root
    ico_path.write_bytes(ico_path.read_bytes())
    (OUT / "favicon.ico").write_bytes(ico_path.read_bytes())

    # Hero banner (two widths)
    for width, name in ((1600, "banner"), (960, "banner-960")):
        fitted = width_fit(cover, width)
        save_jpeg(fitted, OUT / f"{name}.jpg")
        save_webp(fitted, OUT / f"{name}.webp")

    # Default Open Graph / Twitter card: 1200x630 crop, logo in the corner
    og = cover_crop(cover, 1200, 630, left_bias=0.08)
    badge = fit_square(profile, 160)
    # circular mask for the badge
    mask = Image.new("L", (160, 160), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, 159, 159), fill=255)
    og.paste(badge, (24, 630 - 160 - 24), mask)
    save_jpeg(og, OUT / "og-default.jpg", quality=85)
    save_webp(og, OUT / "og-default.webp")

    # Cleared Facebook post graphics (post-3 skipped — landowner + parcel)
    captions = {
        "post-1.jpg": "post-who-we-inherit",
        "post-2.jpg": "post-memorandum",
    }
    for src_name, dest_stem in captions.items():
        post = Image.open(SRC / src_name)
        fitted = width_fit(post, 1200)
        save_jpeg(fitted, OUT / "from-facebook" / f"{dest_stem}.jpg")
        save_webp(fitted, OUT / "from-facebook" / f"{dest_stem}.webp")

    print(f"wrote images under {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
