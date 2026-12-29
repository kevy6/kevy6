#!/usr/bin/env python3
"""Render the languages card used on the profile README.

Counts the bytes of every public repository he owns, groups them by
language and draws the four largest as bars, in the same pixel language
as the other two cards. All of it is public data.

Run: python scripts/stats_card.py
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from discord_card import (  # noqa: E402
    BOLD, CARD_H, CARD_W, INK, PAPER, QUIET, REG, SHADOW, VIOLET_BG,
    VIOLET_LINE, VIOLET_TEXT, W, H, ink, path,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "stats-card.svg")

LOGIN = "kevy6"
REPOS = "https://api.github.com/users/%s/repos?per_page=100&type=owner" % LOGIN
USER = "https://api.github.com/users/%s" % LOGIN
UA = "Mozilla/5.0 (compatible; profile-card/1.0)"

TOKEN = os.environ.get("GITHUB_TOKEN", "")

RAMP = ["#7C5CFF", "#A995FF", "#C9BCFF", "#B9A8F7"]


def fetch(url: str):
    headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    if TOKEN:
        headers["Authorization"] = "Bearer " + TOKEN
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def load_data() -> dict:
    repos = fetch(REPOS)
    user = fetch(USER)

    stars = 0
    langs = {}
    for repo in repos:
        stars += repo.get("stargazers_count", 0)
        if repo.get("fork"):
            continue
        try:
            for name, size in fetch(repo["languages_url"]).items():
                langs[name] = langs.get(name, 0) + size
        except Exception:
            continue

    total = sum(langs.values()) or 1
    top = sorted(langs.items(), key=lambda kv: -kv[1])[:4]

    return {
        "top": [(n, 100.0 * s / total) for n, s in top],
        "stars": stars,
        "repos": user["public_repos"],
        "followers": user["followers"],
    }


def render(d: dict) -> str:
    o = []
    add = o.append

    add('<rect x="%d" y="%d" width="%d" height="%d" fill="%s"/>'
        % (SHADOW, SHADOW, CARD_W, CARD_H, INK))
    add('<rect x="1.5" y="1.5" width="%d" height="%d" fill="%s" stroke="%s" stroke-width="3"/>'
        % (CARD_W - 3, CARD_H - 3, PAPER, INK))

    rows, w, h = ink("Languages", BOLD, 24)
    add('<path fill="%s" d="%s"/>' % (INK, path(rows, w, h, 20, 16)))
    rows, w, h = ink("by bytes across his public repos", REG, 13)
    add('<path fill="%s" d="%s"/>' % (QUIET, path(rows, w, h, 21, 44)))

    x0, y0 = 20, 72
    for i, (name, pct) in enumerate(d["top"]):
        y = y0 + i * 20
        rows, lw, lh = ink(name, BOLD, 13)
        add('<path fill="%s" d="%s"/>' % (INK, path(rows, lw, lh, x0, y)))
        bw = int(round(170 * pct / 100.0))
        add('<rect x="120" y="%d" width="170" height="10" fill="%s"/>' % (y, VIOLET_BG))
        add('<rect x="120" y="%d" width="%d" height="10" fill="%s"/>' % (y, max(2, bw), RAMP[i % len(RAMP)]))
        rows, pw, ph = ink("%.0f%%" % pct, REG, 13)
        add('<path fill="%s" d="%s"/>' % (QUIET, path(rows, pw, ph, 302, y)))

    chips = [("%d stars" % d["stars"], None), ("%d repos" % d["repos"], None),
             ("%d followers" % d["followers"], None)]
    chips = [c for c in chips if not c[0].startswith("0 ")]
    cx = CARD_W - 20
    for label, _ in reversed(chips):
        rows, cw, ch = ink(label, BOLD, 13)
        bw = 11 + 7 + 8 + cw + 11
        cx -= bw + 8
        add('<rect x="%d" y="20" width="%d" height="26" fill="%s"/>' % (cx, bw, INK))
        add('<rect x="%d" y="30" width="7" height="7" fill="%s"/>' % (cx + 11, VIOLET_LINE))
        add('<path fill="%s" d="%s"/>' % (PAPER, path(rows, cw, ch, cx + 26, 27)))

    if d["top"]:
        top = d["top"][0]
        rows, tw, th = ink("most bytes: %s, %.0f%%" % (top[0], top[1]), REG, 13)
        add('<path fill="%s" d="%s"/>' % (QUIET, path(rows, tw, th, CARD_W - 20 - tw, CARD_H - 16 - th)))

    title = "Kevy on GitHub: %d stars, %d repos" % (d["stars"], d["repos"])
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
        'role="img" aria-label="%s"><title>%s</title>%s</svg>\n'
        % (W, H, W, H, title, title, "".join(o))
    )


def main() -> int:
    try:
        data = load_data()
    except Exception as exc:
        print("could not load stats: %s" % exc, file=sys.stderr)
        return 0
    svg = render(data)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(svg)
    print("wrote %s (%d bytes, %d stars, %d repos)" % (OUT, len(svg), data["stars"], data["repos"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
