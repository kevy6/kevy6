#!/usr/bin/env python3
"""Render the Discord card used on the profile README.

Pulls the public presence data and draws the card as a single self-contained
SVG: the avatar and the two collectibles are embedded, so the file has no
external references and looks the same everywhere it is rendered.

Animated collectibles (the avatar decoration, and the nameplate when it has an
animated form) are embedded frame by frame and stepped with SMIL, which is what
animates inside an <img> on a rendered page; a still frame of the same asset is
never substituted for the animation.

Run: python scripts/discord_card.py
"""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageFont

USER_ID = "725466717718970438"
LANYARD = "https://api.lanyard.rest/v1/users/" + USER_ID
PROFILE = "https://dcdn.dstn.to/profile/" + USER_ID
BADGE_ICON = "https://cdn.discordapp.com/badge-icons/8a88d63823d8a71cd5e390baa45efa02.png"
DECOR = "https://cdn.discordapp.com/avatar-decoration-presets/%s.png?size=160"
PLATE = "https://cdn.discordapp.com/assets/collectibles/%s"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "fonts")
OUT = os.path.join(ROOT, "assets", "discord-card.svg")

CARD_W, CARD_H = 620, 246

# tokyonight, the palette the stat cards above this one use
GROUND = "#1A1B27"
EDGE = "#2B2E45"
LIGHT = "#E4E2E2"
TEAL = "#38BDAE"
PURPLE = "#BF91F3"
MUTED = "#7A83A8"
WHITE = "#FFFFFF"
SANS = "'Segoe UI',Ubuntu,'Helvetica Neue',sans-serif"

# presence -> (dot colour, label)
STATES = {
    "online": ("#9ECE6A", "Online"),
    "idle": ("#E0AF68", "Idle"),
    "dnd": ("#F7768E", "Do not disturb"),
    "offline": ("#565F89", "Offline"),
}

# an animated collectible is stepped as frames; cap the count and the pixel
# size so the card stays a reasonable file
MAX_FRAMES = 30
DECO_PX = 176
PLATE_PX = 448
COLORS = 64


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "discord-card"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def fetch_optional(url: str) -> bytes:
    try:
        return fetch(url)
    except (urllib.error.HTTPError, urllib.error.URLError):
        return b""


def frames_of(data: bytes):
    """Every frame of an animated PNG, or the single frame of a still one."""
    if not data:
        return [], []
    im = Image.open(io.BytesIO(data))
    n = getattr(im, "n_frames", 1)
    out, durs = [], []
    for i in range(n):
        im.seek(i)
        out.append(im.convert("RGBA").copy())
        durs.append(float(im.info.get("duration") or 0))
    return out, durs


def encode(img: Image.Image, size: int) -> str:
    w, h = img.size
    scale = size / max(w, h)
    if scale < 1:
        img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    alpha = img.getchannel("A")
    flat = img.convert("RGB").quantize(colors=COLORS)
    flat = flat.convert("RGBA")
    flat.putalpha(alpha)
    buf = io.BytesIO()
    flat.save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def filmstrip(data: bytes, size: int):
    """Frames as (base64, duration_ms), thinned to MAX_FRAMES."""
    imgs, durs = frames_of(data)
    if not imgs:
        return []
    if len(imgs) == 1:
        return [(encode(imgs[0], size), 0)]
    step = max(1, -(-len(imgs) // MAX_FRAMES))
    out = []
    for i in range(0, len(imgs), step):
        group = durs[i:i + step]
        out.append((encode(imgs[i], size), sum(group) or 83.0))
    return out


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
        icon = fetch_optional(BADGE_ICON)

    deco = b""
    asset = (user.get("avatar_decoration_data") or {}).get("asset")
    if asset:
        deco = fetch_optional(DECOR % asset)

    # prefer the animated form of the nameplate when the collectible has one
    plate = b""
    np_asset = ((puser.get("collectibles") or {}).get("nameplate") or {}).get("asset")
    if np_asset:
        for suffix in ("animated.png", "static.png"):
            plate = fetch_optional(PLATE % (np_asset + suffix))
            if plate:
                break

    return {
        "name": user.get("global_name") or user["username"],
        "handle": "@" + user["username"],
        "status": status if status in STATES else "offline",
        "pronouns": detail.get("pronouns"),
        "badge": badges[0] if badges else None,
        "since": created.strftime("%b %Y"),
        "avatar": fetch(avatar_url),
        "icon": icon,
        "deco": filmstrip(deco, DECO_PX),
        "plate": filmstrip(plate, PLATE_PX),
    }


def png_b64(data: bytes, size: int) -> str:
    img = Image.open(io.BytesIO(data)).convert("RGBA")
    w, h = img.size
    img = img.resize((size, round(size * h / w)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def text_width(s: str, size: int) -> float:
    """Width of the name as the card draws it, so the plate can be sized to it."""
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(path, size).getlength(s)
        except OSError:
            continue
    return len(s) * size * 0.66


def animated(frames, x, y, w, h) -> str:
    """Frame-by-frame playback: each frame owns a slice of the loop."""
    if not frames:
        return ""
    if len(frames) == 1:
        return ('<image x="%s" y="%s" width="%s" height="%s" href="data:image/png;base64,%s"/>'
                % (x, y, w, h, frames[0][0]))
    total = sum(d for _, d in frames) / 1000.0
    out = []
    t = 0.0
    for i, (b64, dur) in enumerate(frames):
        start = (t / 1000.0) / total
        end = min(1.0, ((t + dur) / 1000.0) / total)
        t += dur
        if i == 0:
            anim = ('<animate attributeName="opacity" dur="%.3fs" begin="0s" repeatCount="indefinite" '
                    'calcMode="discrete" values="1;0;0" keyTimes="0;%.4f;1"/>' % (total, end))
        else:
            anim = ('<animate attributeName="opacity" dur="%.3fs" begin="0s" repeatCount="indefinite" '
                    'calcMode="discrete" values="0;1;0;0" keyTimes="0;%.4f;%.4f;1"/>'
                    % (total, start, end))
        out.append('<image x="%s" y="%s" width="%s" height="%s" opacity="0" '
                   'href="data:image/png;base64,%s">%s</image>' % (x, y, w, h, b64, anim))
    return "".join(out)


def render(d: dict) -> str:
    o = []
    add = o.append

    dot, label = STATES[d["status"]]
    name = d["name"]
    handle = d["handle"]
    meta = " · ".join(b for b in (d["pronouns"], "since " + d["since"]) if b)
    badge = d["badge"]

    add('<defs><clipPath id="avatar"><circle cx="310" cy="58" r="38"/></clipPath></defs>')
    add('<rect x="0.5" y="0.5" width="%d" height="%d" rx="8" fill="%s" stroke="%s"/>'
        % (CARD_W - 1, CARD_H - 1, GROUND, EDGE))

    # avatar with its decoration behind it, sitting on the card's top edge
    add(animated(d["deco"], 255, 3, 110, 110))
    add('<image x="272" y="20" width="76" height="76" clip-path="url(#avatar)" '
        'href="data:image/png;base64,%s"/>' % png_b64(d["avatar"], 76))

    # nameplate, sized to the name and sitting behind it
    plate_w = max(200, int(text_width(name, 22)) + 104)
    plate_h = 48
    plate_x = (CARD_W - plate_w) / 2
    plate_y = 110
    add(animated(d["plate"], plate_x, plate_y, plate_w, plate_h))
    add('<rect x="%s" y="%d" width="%d" height="%d" rx="5" fill="#12131C" opacity="0.32"/>'
        % (plate_x, plate_y, plate_w, plate_h))
    add('<rect x="%s" y="%d" width="%d" height="%d" rx="5" fill="none" stroke="%s" opacity="0.9"/>'
        % (plate_x, plate_y, plate_w, plate_h, "#39406A"))

    add('<text x="310" y="142" font-family="%s" font-size="22" font-weight="600" fill="%s" '
        'text-anchor="middle">%s</text>' % (SANS, WHITE, name))
    add('<text x="310" y="186" font-family="%s" font-size="13" fill="%s" text-anchor="middle">%s</text>'
        % (SANS, TEAL, handle))

    add('<circle cx="228" cy="208" r="3.5" fill="%s">'
        '<animate attributeName="opacity" values="1;0.35;1" dur="2.8s" repeatCount="indefinite"/>'
        '</circle>' % dot)
    add('<text x="240" y="212" font-family="%s" font-size="13" fill="%s">%s</text>' % (SANS, MUTED, label))

    if badge and d["icon"]:
        add('<image x="330" y="200" width="14" height="14" href="data:image/png;base64,%s"/>'
            % png_b64(d["icon"], 14))
        add('<text x="350" y="212" font-family="%s" font-size="13" fill="%s">%s</text>'
            % (SANS, PURPLE, badge))

    add('<text x="310" y="234" font-family="%s" font-size="12" fill="%s" text-anchor="middle">%s</text>'
        % (SANS, MUTED, meta))

    title = "%s on Discord, %s" % (name, label.lower())
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
            'role="img" aria-label="%s"><title>%s</title>%s</svg>\n'
            % (CARD_W, CARD_H, CARD_W, CARD_H, title, title, "".join(o)))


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
    print("wrote %s (%d bytes, %s, deco frames %d, plate frames %d)"
          % (OUT, len(svg), data["status"], len(data["deco"]), len(data["plate"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
