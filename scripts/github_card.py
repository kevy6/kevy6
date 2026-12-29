#!/usr/bin/env python3
"""Render the GitHub card used on the profile README.

Draws the contribution activity in the same pixel language as the Discord
card: same paper, same frame, same type, same size. Everything is public
data, so the scheduled job can rebuild it without a token.

Run: python scripts/github_card.py
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from discord_card import (  # noqa: E402
    BOLD, CARD_H, CARD_W, FONTS, INK, PAPER, QUIET, REG, SHADOW, VIOLET_BG,
    VIOLET_LINE, VIOLET_TEXT, W, H, ink, path,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "github-card.svg")

LOGIN = "kevy6"
CONTRIB = "https://github.com/users/%s/contributions" % LOGIN
USER_API = "https://api.github.com/users/%s" % LOGIN
UA = "Mozilla/5.0 (compatible; profile-card/1.0)"

TZ = timezone(timedelta(hours=2))

# contribution level -> cell colour, sitting inside the ink square
LEVEL = {0: "#43464E", 1: "#5B44C9", 2: "#7C5CFF", 3: "#A995FF", 4: "#C9BCFF"}

# tiny bar-chart glyph for the chip, one string per row
GLYPH = [
    "........##",
    "........##",
    "....##..##",
    "....##..##",
    "##..##..##",
    "##..##..##",
    "##..##..##",
]


TOKEN = os.environ.get("GITHUB_TOKEN", "")


def fetch(url: str) -> str:
    headers = {"User-Agent": UA}
    if TOKEN:
        headers["Authorization"] = "Bearer " + TOKEN
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def load_data() -> dict:
    html = fetch(CONTRIB)
    m = re.search(r'id="js-contribution-activity-description"[^>]*>\s*([\d,]+)\s*contributions', html)
    if not m:
        raise ValueError("no contribution total on the page")
    total = int(m.group(1).replace(",", ""))

    days = {}
    for tag in re.finditer(r"<td\b[^>]*>", html):
        t = tag.group(0)
        d = re.search(r'data-date="([\d-]+)"', t)
        lv = re.search(r'data-level="(\d)"', t)
        if d and lv:
            days[d.group(1)] = int(lv.group(1))
    if not days:
        raise ValueError("no contribution calendar on the page")

    api = json.loads(fetch(USER_API))

    ordered = sorted(days.items())
    best = run = 0
    for _, lv in ordered:
        run = run + 1 if lv > 0 else 0
        best = max(best, run)

    active = [d for d, lv in ordered if lv > 0]
    last = date.fromisoformat(active[-1]) if active else None
    today = datetime.now(TZ).date()
    gap = (today - last).days if last else None

    joined = datetime.strptime(api["created_at"], "%Y-%m-%dT%H:%M:%SZ")

    return {
        "total": total,
        "cells": ordered[-49:],
        "streak": best,
        "gap": gap,
        "repos": api["public_repos"],
        "joined": joined.strftime("%b %Y"),
    }


def glyph(x: int, y: int) -> str:
    out = []
    for j, row in enumerate(GLYPH):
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
    return "".join(out)


def last_line(gap):
    if gap is None:
        return "no commits yet"
    if gap <= 0:
        return "last commit today"
    if gap == 1:
        return "last commit yesterday"
    return "last commit %d days ago" % gap


def render(d: dict) -> str:
    o = []
    add = o.append

    add('<rect x="%d" y="%d" width="%d" height="%d" fill="%s"/>'
        % (SHADOW, SHADOW, CARD_W, CARD_H, INK))
    add('<rect x="1.5" y="1.5" width="%d" height="%d" fill="%s" stroke="%s" stroke-width="3"/>'
        % (CARD_W - 3, CARD_H - 3, PAPER, INK))

    # contribution heatmap, last seven weeks, inside the ink square
    add('<rect x="20" y="20" width="56" height="56" fill="%s"/>' % INK)
    for i, (_, lv) in enumerate(d["cells"]):
        cx, cy = 21 + (i // 7) * 8, 21 + (i % 7) * 8
        add('<rect x="%d" y="%d" width="6" height="6" fill="%s"/>' % (cx, cy, LEVEL[lv]))

    rows, w, h = ink("%d contributions" % d["total"], BOLD, 24)
    add('<path fill="%s" d="%s"/>' % (INK, path(rows, w, h, 92, 18)))
    rows, w, h = ink("in the last year · joined %s" % d["joined"], REG, 13)
    add('<path fill="%s" d="%s"/>' % (QUIET, path(rows, w, h, 93, 47)))

    label = "%d repos" % d["repos"]
    rows, lw, lh = ink(label, BOLD, 13)
    bw, bh = 11 + 7 + 8 + lw + 11, 26
    bx, by = CARD_W - 20 - bw, 20
    add('<rect x="%d" y="%d" width="%d" height="%d" fill="%s"/>' % (bx, by, bw, bh, INK))
    add('<rect x="%d" y="%d" width="7" height="7" fill="%s"/>' % (bx + 11, by + 10, "#C9BCFF"))
    add('<path fill="%s" d="%s"/>' % (PAPER, path(rows, lw, lh, bx + 26, by + (bh - lh) // 2)))

    if d["streak"] > 1:
        label = "longest streak %d days" % d["streak"]
        rows, sw, sh = ink(label, BOLD, 13)
        cw, cy = 9 + 10 + 8 + sw + 11, 92
        add('<rect x="20" y="%d" width="%d" height="26" fill="%s" stroke="%s" stroke-width="2"/>'
            % (cy, cw, VIOLET_BG, VIOLET_LINE))
        add('<path fill="%s" d="%s"/>' % ("#7C5CFF", glyph(30, cy + 8)))
        add('<path fill="%s" d="%s"/>' % (VIOLET_TEXT, path(rows, sw, sh, 30 + 10 + 8, cy + 7)))

    rows, mw, mh = ink(last_line(d["gap"]), REG, 13)
    add('<path fill="%s" d="%s"/>' % (QUIET, path(rows, mw, mh, CARD_W - 20 - mw, CARD_H - 16 - mh)))

    title = "Kevy on GitHub, %d contributions in the last year" % d["total"]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
        'role="img" aria-label="%s"><title>%s</title>%s</svg>\n'
        % (W, H, W, H, title, title, "".join(o))
    )


def main() -> int:
    try:
        data = load_data()
    except Exception as exc:  # leave the last good card in place
        print("could not load activity: %s" % exc, file=sys.stderr)
        return 0
    svg = render(data)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(svg)
    print("wrote %s (%d bytes, %d contributions)" % (OUT, len(svg), data["total"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
