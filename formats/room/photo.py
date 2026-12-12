"""The maker's photo: downloaded from the maker's own address, cut out of its white background, trimmed. Nothing else.

D-166 (everfields/every-little-room, company/decisions.md): the product stays the maker's real pixels. This file may remove the
plain background around it and scale it down; it never redraws, recolours or completes it. The file is fetched at render time
into the PC's cache and never committed: the repo keeps the address, the maker and the sha256.
"""

from __future__ import annotations

import hashlib
import io
import json
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from PIL import Image

# Only makers. Never Amazon, a store's image server, an agency, a reviewer or a marketplace (D-166, rule 1).
MAKERS = {
    "images.salsify.com": "Spin Master", "www.spinmaster.com": "Spin Master", "images.ctfassets.net": "Spin Master", "shop.spinmaster.com": "Spin Master",
    "www.lego.com": "LEGO", "shop.mattel.com": "Mattel", "www.moosetoys.com": "Moose Toys", "justplayproducts.com": "Just Play",
    "www.vtechkids.com": "VTech", "www.leapfrog.com": "LeapFrog", "us.tonies.com": "tonies", "cdn.tonies.com": "tonies",
}
NEVER = ("amazon", "walmart", "target.", "scene7", "media-amazon", "gamestop", "kohls", "ebay", "etsy", "gettyimages", "shutterstock")
MAX_SIDE = 1500


def check_source(url: str, page: str, maker: str) -> None:
    host = urlsplit(url).netloc.lower()
    if any(n in url.lower() for n in NEVER):
        raise ValueError(f"photo: {host} is a store or an agency, never a maker (D-166)")
    if urlsplit(url).scheme != "https" or not maker or not page.startswith("https://"):
        raise ValueError("photo: needs an https url, the maker's page and the maker's name")
    if MAKERS.get(host) not in (None, maker) or host not in MAKERS:
        raise ValueError(f"photo: {host} is not on the list of makers for {maker} (photo.py MAKERS); add it only for a maker's own site")


def fetch(url: str, cache: Path, sha: str = "") -> tuple[Path, str]:
    cache.mkdir(parents=True, exist_ok=True)
    dest = cache / f"{hashlib.sha1(url.encode()).hexdigest()[:16]}.img"
    if not dest.is_file():
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "image/png,image/jpeg"})
        data = urllib.request.urlopen(req, timeout=60).read()
        Image.open(io.BytesIO(data)).verify()
        dest.write_bytes(data)
    got = hashlib.sha256(dest.read_bytes()).hexdigest()
    return dest, got


def cutout(src: Path, out: Path, crop: list | None = None, white: int = 246, floor_step: float = 1.6) -> dict:
    """White background -> transparent, by growing in from the border only, so white parts of the toy stay. Trimmed to the toy."""
    from scipy import ndimage

    im = Image.open(src)
    if crop:
        w, h = im.size
        im = im.crop((int(crop[0] * w), int(crop[1] * h), int(crop[2] * w), int(crop[3] * h)))
    has_alpha = im.mode in ("RGBA", "LA", "P") and np.asarray(im.convert("RGBA"))[..., 3].min() < 250
    a = np.asarray(im.convert("RGBA")).astype(np.float32)
    if not has_alpha:
        rgb = a[..., :3]
        lo, sat = rgb.min(-1), rgb.max(-1) - rgb.min(-1)
        near = (lo >= white) & (sat <= 9)
        lab, _ = ndimage.label(near)
        edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
        bg = np.isin(lab, edge[edge > 0])
        # small white holes closed in by the toy (a ring, the gap under an arm) are background too when they are pure white
        pure = (lo >= 253) & ~bg
        hl, n = ndimage.label(pure)
        if n:
            size = ndimage.sum(pure, hl, range(1, n + 1))
            big = [i + 1 for i, s in enumerate(size) if s > 0.0012 * lo.size]
            bg |= np.isin(hl, big)
        # the studio floor's soft shadow: light, neutral, and reached from the background without crossing an edge. It becomes a real
        # shadow (dark and see-through) instead of a white patch on our table
        sm = ndimage.gaussian_filter(lo, 1.2)
        step = np.maximum(np.abs(np.diff(sm, axis=0, prepend=sm[:1])), np.abs(np.diff(sm, axis=1, prepend=sm[:, :1])))
        flat = (step < float(floor_step)) & (lo >= 178) & (sat <= 14)
        low = np.zeros_like(bg); low[int(bg.shape[0] * 0.5):] = True
        sl, _ = ndimage.label((flat & low) | bg)
        floor = np.isin(sl, np.unique(sl[bg])) & ~bg
        floor = ndimage.binary_closing(floor | bg, iterations=2) & ~bg & (lo >= 170) & (sat <= 18) & low
        gone = bg | floor
        # crumbs of light floor left between the shadow and the toy
        rest, n = ndimage.label(~gone)
        if n:
            size = ndimage.sum(~gone, rest, range(1, n + 1)); light = ndimage.mean(lo, rest, range(1, n + 1))
            crumbs = [i + 1 for i in range(n) if size[i] < 0.0015 * lo.size and light[i] > 205]
            floor |= np.isin(rest, crumbs); gone = bg | floor
        alpha = np.clip((ndimage.gaussian_filter(np.where(gone, 0.0, 1.0), 0.9) - 0.35) / 0.6, 0, 1)
        shadow = np.clip((250 - ndimage.gaussian_filter(lo, 2)) / 255 * 1.3, 0, 0.5) * gone
        mix = np.maximum(alpha, shadow)
        a[..., :3] = np.where((alpha < 0.02)[..., None], 28.0, rgb)
        a[..., 3] = mix * 255
    img = Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")
    solid = np.asarray(img)[..., 3] > 110
    ys, xs = np.where(solid.any(1))[0], np.where(solid.any(0))[0]
    img = img.crop((int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1))
    if max(img.size) > MAX_SIDE:
        k = MAX_SIDE / max(img.size)
        img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return {"w": img.width, "h": img.height}


def prepare(product: dict, cache: Path) -> dict:
    """The piece's product, ready for the scene: the cut-out file, its size, and how many inches the whole picture is wide."""
    check_source(product["url"], product["page"], product["maker"])
    src, got = fetch(product["url"], cache)
    if product.get("sha256") and product["sha256"] != got:
        raise ValueError(f"photo: {product['url']} changed since the spec was written (sha256)")
    key = hashlib.sha1(json.dumps([got, product.get("crop"), product.get("white", 246)]).encode()).hexdigest()[:16]
    out, meta = cache / f"{key}.png", cache / f"{key}.json"
    if not (out.is_file() and meta.is_file()):
        meta.write_text(json.dumps(cutout(src, out, product.get("crop"), int(product.get("white", 246)))), encoding="utf-8")
    m = json.loads(meta.read_text(encoding="utf-8"))
    size = product["size"]  # {"dim": "h"|"w", "in": 6, "span": [0, 1]}: the span is the part of the picture that size measures
    a, b = size.get("span") or [0, 1]
    px_per_in = (m["h"] if size["dim"] == "h" else m["w"]) * (b - a) / float(size["in"])
    return {**product, "file": str(out), "sha256": got, "image_width_in": round(m["w"] / px_per_in, 3), "px": m}
