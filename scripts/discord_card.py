#!/usr/bin/env python3
"""Render the Discord card used on the profile README.

Pulls the public presence data, draws the card as pixel art and writes a
single self-contained SVG: text becomes vector blocks and the avatar is
embedded, so the file has no external references and looks the same
everywhere it is rendered.

Run: python scripts/discord_card.py
"""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageFont

USER_ID = "725466717718970438"
LANYARD = "https://api.lanyard.rest/v1/users/" + USER_ID
PROFILE = "https://dcdn.dstn.to/profile/" + USER_ID
BADGE_ICON = "https://cdn.discordapp.com/badge-icons/8a88d63823d8a71cd5e390baa45efa02.png"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "fonts")
OUT = os.path.join(ROOT, "assets", "discord-card.svg")

CARD_W, CARD_H = 620, 150
SHADOW = 6
W, H = CARD_W + SHADOW, CARD_H + SHADOW

PAPER = "#F4F3EE"
INK = "#15161A"
QUIET = "#6B6F78"
VIOLET_BG = "#E7E1FF"
VIOLET_LINE = "#B9A8F7"
VIOLET_TEXT = "#4B32B8"

# presence -> (dot colour, label)
STATES = {
    "online": ("#2FA85C", "Online"),
    "idle": ("#D9A03A", "Idle"),
    "dnd": ("#D9484F", "Do not disturb"),
    "offline": ("#9AA0A8", "Offline"),
}

# pixel shield for the badge chip, one string per row
SHIELD = [
    "..######..",
    ".########.",
    ".########.",
    ".########.",
    ".########.",
    ".########.",
    "..######..",
    "..######..",
    "...####...",
    "....##....",
]

BOLD = "PixelifySans-SemiBold.ttf"
REG = "PixelifySans-Regular.ttf"


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "discord-card"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def load_data() -> dict:
    live = json.loads(fetch(LANYARD))["data"]
    prof = json.loads(fetch(PROFILE))
    user = live["discord_user"]
    puser = prof.get("user") or {}
    detail = prof.get("user_profile") or {}

    status = live.get("discord_status") or "offline"
    badges = [b.get("description") for b in prof.get("badges") or [] if b.get("description")]
    created = datetime.fromtimestamp(((int(USER_ID) >> 22) + 1420070400000) / 1000, timezone.utc)

    avatar = user.get("avatar")
    if avatar:
        avatar_url = "https://cdn.discordapp.com/avatars/%s/%s.png?size=256" % (USER_ID, avatar)
    else:
        avatar_url = "https://cdn.discordapp.com/embed/avatars/%d.png" % ((int(USER_ID) >> 22) & 7)

    icon = b""
    if badges:
        try:
            icon = fetch(BADGE_ICON)
        except Exception:
            icon = b""

    deco = b""
    asset = (user.get("avatar_decoration_data") or {}).get("asset")
    if asset:
        try:
            deco = fetch("https://cdn.discordapp.com/avatar-decoration-presets/%s.png?size=160" % asset)
        except Exception:
            deco = b""

    plate = b""
    np_asset = ((puser.get("collectibles") or {}).get("nameplate") or {}).get("asset")
    if np_asset:
        try:
            plate = fetch("https://cdn.discordapp.com/assets/collectibles/%sstatic.png" % np_asset)
        except Exception:
            plate = b""

    return {
        "name": user.get("global_name") or user["username"],
        "handle": "@" + user["username"],
        "status": status if status in STATES else "offline",
        "tag": (user.get("primary_guild") or {}).get("tag"),
        "pronouns": detail.get("pronouns"),
        "badge": badges[0] if badges else None,
        "since": created.strftime("%b %Y"),
        "avatar": fetch(avatar_url),
        "icon": icon,
        "deco": deco,
        "plate": plate,
    }


# ----------------------------------------------------------------- shapes

def ink(text: str, font_file: str, size: int):
    """Rasterise text to a 1-bit bitmap, anchored at its top-left pixel."""
    font = ImageFont.truetype(os.path.join(FONTS, font_file), size)
    img = Image.new("L", (int(font.getlength(text)) + 8, size * 3), 0)
    ImageDraw.Draw(img).text((0, 0), text, font=font, fill=255)
    box = img.getbbox()
    if not box:
        return [], 0, 0
    img = img.crop(box).point(lambda v: 255 if v > 127 else 0)
    rows = []
    for y in range(img.height):
        row = 0
        for x in range(img.width):
            if img.getpixel((x, y)):
                row |= 1 << x
        rows.append(row)
    return rows, img.width, img.height


def path(rows, w: int, h: int, x: int, y: int) -> str:
    """Horizontal runs of set pixels as rectangle subpaths."""
    out = []
    for j, row in enumerate(rows):
        i = 0
        while i < w:
            if row >> i & 1:
                k = i
                while k + 1 < w and row >> (k + 1) & 1:
                    k += 1
                out.append("M%d %dh%dv1h-%dz" % (x + i, y + j, k - i + 1, k - i + 1))
                i = k + 1
            else:
                i += 1
    return "".join(out)


def shield(x: int, y: int, fill: str, hi: str) -> str:
    out = []
    for j, row in enumerate(SHIELD):
        i = 0
        while i < len(row):
            if row[i] == "#":
                k = i
                while k + 1 < len(row) and row[k + 1] == "#":
                    k += 1
                out.append("M%d %dh%dv1h-%dz" % (x + i, y + j, k - i + 1, k - i + 1))
                i = k + 1
            else:
                i += 1
    body = '<path fill="%s" d="%s"/>' % (fill, "".join(out))
    return body + '<rect x="%d" y="%d" width="2" height="2" fill="%s"/>' % (x + 4, y + 2, hi)


def png_b64(data: bytes, size: int, pixelate: bool = False) -> str:
    img = Image.open(io.BytesIO(data)).convert("RGBA")
    if pixelate:
        img = img.resize((64, 64), Image.NEAREST)
    img = img.resize((size, size), Image.NEAREST if pixelate else Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def png_b64_box(data: bytes, w: int, h: int) -> str:
    img = Image.open(io.BytesIO(data)).convert("RGBA").resize((w, h), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def render(d: dict) -> str:
    o = []
    add = o.append

    add('<rect x="%d" y="%d" width="%d" height="%d" fill="%s"/>'
        % (SHADOW, SHADOW, CARD_W, CARD_H, INK))
    add('<rect x="1.5" y="1.5" width="%d" height="%d" fill="%s" stroke="%s" stroke-width="3"/>'
        % (CARD_W - 3, CARD_H - 3, PAPER, INK))

    add('<rect x="20" y="20" width="56" height="56" fill="%s"/>' % INK)
    add('<image x="23" y="23" width="50" height="50" href="data:image/png;base64,%s"/>'
        % png_b64(d["avatar"], 50, pixelate=True))
    if d.get("deco"):
        add('<image x="8" y="8" width="80" height="80" href="data:image/png;base64,%s"/>'
            % png_b64(d["deco"], 80))

    rows, w, h = ink(d["name"], BOLD, 24)
    add('<path fill="%s" d="%s"/>' % (INK, path(rows, w, h, 92, 18)))
    rows, w, h = ink(d["handle"], REG, 13)
    add('<path fill="%s" d="%s"/>' % (QUIET, path(rows, w, h, 93, 47)))

    dot, label = STATES[d["status"]]
    rows, lw, lh = ink(label, BOLD, 13)
    bw, bh = 11 + 7 + 8 + lw + 11, 26
    bx, by = CARD_W - 20 - bw, 20
    if d.get("plate"):
        add('<image x="%d" y="%d" width="%d" height="%d" href="data:image/png;base64,%s"/>'
            % (bx - 20, 13, bw + 32, 40, png_b64_box(d["plate"], bw + 32, 40)))
        add('<rect x="%d" y="13" width="%d" height="40" fill="none" stroke="%s" stroke-width="2"/>'
            % (bx - 20, bw + 32, INK))
    add('<rect x="%d" y="%d" width="%d" height="%d" fill="%s"/>' % (bx, by, bw, bh, INK))
    add('<rect x="%d" y="%d" width="7" height="7" fill="%s">'
        '<animate attributeName="opacity" values="1;0.2;1" dur="2.6s" repeatCount="indefinite"/>'
        '</rect>' % (bx + 11, by + 10, dot))
    add('<path fill="%s" d="%s"/>' % (PAPER, path(rows, lw, lh, bx + 26, by + (bh - lh) // 2)))

    if d["badge"]:
        rows, bw2, bh2 = ink(d["badge"], BOLD, 13)
        cw, cy = 9 + 10 + 8 + bw2 + 11, 92
        add('<rect x="20" y="%d" width="%d" height="26" fill="%s" stroke="%s" stroke-width="2"/>'
            % (cy, cw, VIOLET_BG, VIOLET_LINE))
        add(shield(30, cy + 8, "#7C5CFF", "#C9BCFF"))
        add('<path fill="%s" d="%s"/>' % (VIOLET_TEXT, path(rows, bw2, bh2, 30 + 10 + 8, cy + 7)))

    meta = " · ".join(b for b in (d["pronouns"], "since " + d["since"]) if b)
    rows, mw, mh = ink(meta, REG, 13)
    add('<path fill="%s" d="%s"/>' % (QUIET, path(rows, mw, mh, CARD_W - 20 - mw, CARD_H - 16 - mh)))

    title = "%s on Discord, %s" % (d["name"], label.lower())
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
        'role="img" aria-label="%s"><title>%s</title>%s</svg>\n'
        % (W, H, W, H, title, title, "".join(o))
    )


def main() -> int:
    try:
        data = load_data()
    except Exception as exc:  # leave the last good card in place
        print("could not load presence: %s" % exc, file=sys.stderr)
        return 0
    svg = render(data)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(svg)
    print("wrote %s (%d bytes, %s)" % (OUT, len(svg), data["status"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
