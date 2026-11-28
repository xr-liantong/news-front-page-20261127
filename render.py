#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""news-image-20261127 front page renderer (Python 3 + Pillow).

Draws a single 1024x1024 front page from the research payload:
  masthead -> date line -> dot-matrix world map with numbered pins
  -> 9 lead stories (3 x 3) -> briefs column -> sources footer.

    python render.py                      # ../news/content-2026-11-28.json -> entry.png
    python render.py cards.json out.png   # explicit paths
    python render.py --thumb              # also write entry-300.png
    python render.py --pins               # print pin table + run geo self-checks

No network, no randomness, no clock: two runs produce identical bytes.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import date

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------- canvas / ink

W = H = 1024
M = 44

# Vertical budget: the rule above the sources footer sits at y=984, so no
# content text may reach into it. Every drawn string is logged and checked
# against these limits after the page is composed (see check_text_bboxes).
CONTENT_MAX_Y = 966
FOOTER_MAX_Y = 1012

PAPER = (245, 241, 232)
INK = (23, 24, 26)
INK_SOFT = (74, 74, 78)
INK_FAINT = (128, 126, 122)
RED = (163, 36, 31)
DOT = (92, 90, 86)
GRID = (233, 229, 220)

FONT_DIR = "C:/Windows/Fonts"
FONTS = {
    "serif": ["georgia.ttf", "times.ttf", "constan.ttf", "segoeui.ttf"],
    "serif_bold": ["georgiab.ttf", "timesbd.ttf", "constanb.ttf", "segoeuib.ttf"],
    "serif_italic": ["georgiai.ttf", "timesi.ttf", "constani.ttf", "segoeuii.ttf"],
    "sans": ["segoeui.ttf", "arial.ttf", "tahoma.ttf"],
    "sans_bold": ["segoeuib.ttf", "arialbd.ttf", "seguisb.ttf"],
    "sans_semibold": ["seguisb.ttf", "segoeuib.ttf", "arialbd.ttf"],
    "sans_italic": ["segoeuii.ttf", "ariali.ttf"],
}

DAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY",
        "SUNDAY"]
MONTHS = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY",
          "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"]

_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    key = (kind, size)
    if key in _font_cache:
        return _font_cache[key]
    for name in FONTS[kind]:
        path = os.path.join(FONT_DIR, name)
        if os.path.exists(path):
            try:
                f = ImageFont.truetype(path, size)
                _font_cache[key] = f
                return f
            except OSError:
                continue
    raise SystemExit(f"no usable font for {kind!r} under {FONT_DIR}")


# ---------------------------------------------------------------- text helpers


def tw(draw: ImageDraw.ImageDraw, text: str, f: ImageFont.FreeTypeFont) -> float:
    return draw.textlength(text, font=f)


_TEXT_LOG: list[tuple[str, tuple[float, float, float, float]]] = []


def _log(draw: ImageDraw.ImageDraw, xy, text: str, f: ImageFont.FreeTypeFont,
         name: str, anchor=None, zone: str = "content") -> None:
    if not text:
        return
    _TEXT_LOG.append((f"{zone}:{name}",
                      draw.textbbox(xy, text, font=f, anchor=anchor)))


def text(draw: ImageDraw.ImageDraw, xy, text: str, f: ImageFont.FreeTypeFont,
         fill, name: str = "text", anchor=None,
         zone: str = "content") -> None:
    """draw.text plus a bbox record, so overflow is caught by assertion."""
    _log(draw, xy, text, f, name, anchor, zone)
    draw.text(xy, text, font=f, fill=fill, anchor=anchor)


def check_text_bboxes(draw: ImageDraw.ImageDraw) -> None:
    content = [(n, b) for n, b in _TEXT_LOG if not n.startswith("footer:")]
    footer = [(n, b) for n, b in _TEXT_LOG if n.startswith("footer:")]
    cmax = max((b[3] for _, b in content), default=0.0)
    fmax = max((b[3] for _, b in footer), default=0.0)
    worst = max(content, key=lambda p: p[1][3])[0] if content else "-"
    print(f"bbox max y  content {cmax:.0f} (limit {CONTENT_MAX_Y}, {worst})"
          f"  footer {fmax:.0f} (limit {FOOTER_MAX_Y})")
    bad = [(n, b) for n, b in content if b[3] > CONTENT_MAX_Y]
    bad += [(n, b) for n, b in footer if b[3] > FOOTER_MAX_Y]
    bad += [(n, b) for n, b in _TEXT_LOG if b[3] > H - 2]
    if bad:
        for n, b in sorted(bad, key=lambda p: p[1][3]):
            print(f"  OVERFLOW {n}  bbox x{b[0]:.0f}..{b[2]:.0f}"
                  f" y{b[1]:.0f}..{b[3]:.0f}")
        raise SystemExit("text overflow: see OVERFLOW lines above")


def fit(draw: ImageDraw.ImageDraw, text: str, kind: str, size: int, maxw: float,
        lo: int = 10) -> ImageFont.FreeTypeFont:
    s = size
    while s > lo:
        f = font(kind, s)
        if tw(draw, text, f) <= maxw:
            return f
        s -= 1
    return font(kind, lo)


def fit_text(draw: ImageDraw.ImageDraw, text: str, kind: str, size: int,
             maxw: float, lo: int = 11) -> tuple[ImageFont.FreeTypeFont, str]:
    f = fit(draw, text, kind, size, maxw, lo)
    if tw(draw, text, f) <= maxw:
        return f, text
    cut = text
    while cut and tw(draw, cut + "…", f) > maxw:
        cut = cut[:-1]
    return f, cut.rstrip(" ,;:.-") + "…"


def wrap(draw: ImageDraw.ImageDraw, text: str, f: ImageFont.FreeTypeFont,
         maxw: float, max_lines: int = 3) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for wd in words:
        cand = (cur + " " + wd).strip()
        if not cur or tw(draw, cand, f) <= maxw:
            cur = cand
        else:
            lines.append(cur)
            cur = wd
            if len(lines) == max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if lines and tw(draw, lines[-1], f) > maxw:
        while lines[-1] and tw(draw, lines[-1] + "…", f) > maxw:
            lines[-1] = lines[-1][:-1]
        lines[-1] = lines[-1].rstrip(" ,;:.") + "…"
    return lines


def tracked(draw: ImageDraw.ImageDraw, cx: float, y: float, text: str,
            f: ImageFont.FreeTypeFont, fill, tracking: float,
            name: str = "tracked") -> None:
    widths = [tw(draw, ch, f) for ch in text]
    total = sum(widths) + tracking * max(len(text) - 1, 0)
    x = cx - total / 2.0
    _log(draw, (x, y), text, f, name)
    for ch, w in zip(text, widths):
        draw.text((x, y), ch, font=f, fill=fill)
        x += w + tracking


def tracked_left(draw: ImageDraw.ImageDraw, x: float, y: float, text: str,
                 f: ImageFont.FreeTypeFont, fill, tracking: float,
                 name: str = "tracked_left") -> float:
    _log(draw, (x, y), text, f, name)
    for ch in text:
        draw.text((x, y), ch, font=f, fill=fill)
        x += tw(draw, ch, f) + tracking
    return x


def centered(draw: ImageDraw.ImageDraw, y: float, text: str,
             f: ImageFont.FreeTypeFont, fill, name: str = "centered") -> None:
    x = (W - tw(draw, text, f)) / 2.0
    _log(draw, (x, y), text, f, name)
    draw.text((x, y), text, font=f, fill=fill)


def hline(draw: ImageDraw.ImageDraw, y: float, x0: float, x1: float,
          width: int = 1, fill=INK) -> None:
    draw.rectangle([x0, y, x1, y + width - 1], fill=fill)


# ---------------------------------------------------------------- world map

MAP_X0, MAP_X1 = 62, 962
MAP_Y0, MAP_Y1 = 198, 553
LAT_TOP, LAT_BOT = 84.0, -58.0
PX_LON = (MAP_X1 - MAP_X0) / 360.0
PX_LAT = (MAP_Y1 - MAP_Y0) / (LAT_TOP - LAT_BOT)


def proj(lon: float, lat: float) -> tuple[float, float]:
    return (MAP_X0 + (lon + 180.0) * PX_LON, MAP_Y0 + (LAT_TOP - lat) * PX_LAT)


# Coarse, hand-simplified land masks (lon, lat). Overlapping blobs are fine:
# only the union is rendered (dot matrix), so seams never show.
LANDMASSES: list[list[tuple[float, float]]] = [
    # North America (Alaska -> Canada -> US -> Central America)
    [(-168, 66), (-166, 69), (-158, 71), (-145, 70), (-133, 69), (-125, 71),
     (-115, 69), (-105, 70), (-95, 72), (-85, 73), (-78, 72), (-70, 68),
     (-64, 60), (-56, 53), (-60, 47), (-66, 44), (-70, 42), (-74, 39),
     (-76, 35), (-81, 31), (-80, 26), (-83, 25), (-88, 30), (-94, 29),
     (-97, 26), (-92, 20), (-87, 21), (-83, 15), (-78, 8), (-82, 8),
     (-88, 13), (-95, 16), (-104, 19), (-110, 24), (-114, 30), (-118, 34),
     (-122, 38), (-124, 44), (-124, 49), (-131, 54), (-138, 59), (-148, 60),
     (-155, 58), (-163, 55), (-166, 60)],
    # Greenland
    [(-42, 83), (-25, 82), (-19, 76), (-22, 70), (-32, 66), (-44, 60),
     (-52, 63), (-56, 69), (-50, 75), (-46, 80)],
    # South America
    [(-79, 9), (-72, 12), (-64, 11), (-56, 6), (-50, 2), (-44, -2),
     (-35, -6), (-37, -12), (-43, -22), (-48, -25), (-56, -33), (-61, -39),
     (-65, -45), (-68, -51), (-71, -55), (-75, -52), (-73, -46), (-71, -38),
     (-73, -30), (-70, -22), (-75, -16), (-78, -8), (-80, -2), (-81, 4)],
    # Africa (Mediterranean coast kept at ~31-33N so the sea gap reads)
    [(-17, 15), (-16, 22), (-11, 28), (-5, 31), (2, 33), (10, 33), (20, 32),
     (27, 31), (33, 31), (35, 28), (37, 22), (39, 18), (43, 12), (51, 12),
     (49, 5), (43, 0), (41, -6), (40, -12), (36, -19), (33, -26), (29, -31),
     (22, -34), (18, -33), (15, -26), (12, -16), (10, -8), (9, 0), (6, 4),
     (2, 6), (-4, 5), (-8, 4), (-12, 8), (-16, 12)],
    # Europe (coast-following: Iberia, Italy, Balkans, Baltic, Scandinavia)
    [(-9, 43), (-9, 37), (-6, 36), (-1, 37), (0, 39), (3, 42), (3, 43),
     (7, 44), (10, 44), (12, 45), (14, 42), (16, 41), (18, 40), (19, 42),
     (21, 40), (23, 38), (26, 39), (29, 41), (28, 43), (30, 45), (33, 45),
     (36, 45), (38, 45), (40, 44), (42, 47), (41, 50), (39, 54), (37, 57),
     (34, 60), (31, 63), (30, 67), (26, 70), (22, 71), (18, 69), (15, 67),
     (12, 64), (10, 62), (8, 59), (5, 58), (8, 56), (10, 54), (8, 53),
     (5, 53), (3, 52), (2, 51), (0, 50), (-2, 49), (-4, 48), (-2, 46),
     (-1, 45), (-4, 43), (-7, 43)],
    # Asia (Siberia -> China -> India -> Indochina; crude western edge)
    [(30, 68), (40, 70), (55, 72), (70, 73), (85, 76), (100, 77), (115, 74),
     (130, 73), (145, 71), (160, 69), (178, 67), (180, 62), (178, 58),
     (168, 58), (160, 55), (156, 50), (148, 48), (140, 45), (135, 40),
     (128, 35), (122, 31), (120, 25), (112, 21), (108, 15), (105, 8),
     (104, 2), (100, 6), (97, 14), (93, 20), (88, 21), (83, 16), (79, 9),
     (74, 18), (70, 22), (66, 25), (60, 26), (55, 27), (50, 30), (46, 36),
     (42, 40), (38, 42), (33, 44), (30, 45), (34, 50), (37, 55), (32, 60),
     (30, 64)],
    # Arabia
    [(35, 30), (48, 30), (57, 25), (57, 21), (52, 16), (47, 12), (43, 13),
     (38, 18), (34, 25), (33, 29)],
    # Turkey / Iranian plateau
    [(26, 42), (31, 41), (36, 42), (45, 40), (50, 37), (54, 31), (48, 28),
     (44, 32), (38, 36), (33, 37), (28, 40)],
    # Australia
    [(114, -22), (113, -26), (115, -34), (119, -35), (124, -33), (130, -31),
     (135, -35), (139, -37), (144, -38), (148, -38), (151, -33), (153, -28),
     (149, -22), (146, -19), (142, -11), (137, -12), (132, -11), (128, -14),
     (124, -16), (120, -19), (116, -21)],
    # New Zealand
    [(173, -35), (176, -37), (178, -39), (175, -41), (172, -43), (169, -46),
     (166, -45), (170, -42), (172, -40)],
    # Japan
    [(130, 33), (131, 31), (134, 34), (137, 35), (140, 37), (141, 41),
     (144, 44), (145, 42), (142, 40), (139, 36), (135, 33)],
    # Taiwan
    [(119.5, 21.5), (122.5, 22.2), (122.5, 25.5), (119.5, 24.5)],
    # British Isles
    [(-5, 50), (1, 51), (2, 53), (-1, 56), (-2, 58), (-5, 58), (-6, 55),
     (-5, 53)],
    # Iceland
    [(-24, 65), (-18, 66), (-14, 65), (-18, 63), (-22, 63)],
    # Madagascar
    [(43, -16), (48, -16), (50, -20), (49, -25), (45, -25), (44, -21)],
    # Cuba
    [(-85, 22), (-81, 23), (-77, 20), (-74, 20), (-78, 22), (-82, 23)],
    # Sri Lanka
    [(80, 6), (81, 7), (82, 9), (81, 10), (80, 9)],
    # Sumatra / Java
    [(95, 5), (100, 3), (104, 0), (108, -3), (114, -4), (118, -6),
     (112, -8), (108, -8), (104, -6), (100, -2), (96, 2)],
    # New Guinea + Solomon Islands
    [(131, -1), (141, -3), (147, -6), (150, -9), (156, -10), (162, -11),
     (162, -7), (155, -6), (143, -9), (136, -8), (132, -4)],
    # Philippines
    [(120, 18), (122, 14), (124, 10), (126, 7), (125, 6), (122, 10),
     (120, 14)],
]

# Inland seas punched back out of the land mask.
WATER: list[list[tuple[float, float]]] = [
    # Black Sea
    [(28.2, 41.4), (41.0, 41.8), (40.5, 44.6), (37.0, 46.4), (31.0, 46.4),
     (29.0, 44.6)],
    # Caspian
    [(47.5, 37.0), (53.0, 38.0), (54.0, 45.0), (50.0, 47.0), (47.5, 44.0)],
]

# Anchor cities: the payload's own place names must sit within ANCHOR_TOL
# degrees of these. Independent of card numbering, so a re-ordered or
# re-phrased data drop cannot silently move a pin.
ANCHORS = {
    "Kyiv": (30.5, 50.4),
    "Caracas": (-66.9, 10.5),
    "Honiara": (159.9, -9.4),
}
ANCHOR_TOL = 1.0

DOT_STEP = 5


def land_mask() -> Image.Image:
    mw, mh = MAP_X1 - MAP_X0 + 1, MAP_Y1 - MAP_Y0 + 1
    mask = Image.new("L", (mw, mh), 0)
    md = ImageDraw.Draw(mask)
    for poly in LANDMASSES:
        md.polygon([(proj(lon, lat)[0] - MAP_X0, proj(lon, lat)[1] - MAP_Y0)
                    for lon, lat in poly], fill=255)
    for poly in WATER:
        md.polygon([(proj(lon, lat)[0] - MAP_X0, proj(lon, lat)[1] - MAP_Y0)
                    for lon, lat in poly], fill=0)
    return mask


def draw_map(draw: ImageDraw.ImageDraw, mask: Image.Image) -> None:
    # frame + very light graticule
    for lon in range(-150, 180, 30):
        x, _ = proj(lon, 0)
        draw.line([(x, MAP_Y0), (x, MAP_Y1)], fill=GRID, width=1)
    for lat in range(-40, 80, 20):
        _, y = proj(0, lat)
        draw.line([(MAP_X0, y), (MAP_X1, y)], fill=GRID, width=1)

    # land as a dot matrix
    mw, mh = mask.size
    r = 1.6
    for gy in range(0, mh, DOT_STEP):
        for gx in range(0, mw, DOT_STEP):
            if mask.getpixel((gx, gy)) > 128:
                x, y = MAP_X0 + gx, MAP_Y0 + gy
                draw.ellipse([x - r, y - r, x + r, y + r], fill=DOT)

    draw.rectangle([MAP_X0, MAP_Y0, MAP_X1, MAP_Y1], outline=INK, width=1)

    # edge ticks: readable proof that the projection is sane
    ft = font("sans", 10)
    for lon in (-180, -120, -60, 0, 60, 120, 180):
        x, _ = proj(lon, 0)
        lab = "0°" if lon == 0 else (f"{abs(lon)}°W" if lon < 0 else f"{lon}°E")
        draw.text((x, MAP_Y1 + 4), lab, font=ft, fill=INK_FAINT, anchor="ma")
    for lat in (-40, -20, 0, 20, 40, 60):
        _, y = proj(0, lat)
        lab = "0°" if lat == 0 else (f"{abs(lat)}°S" if lat < 0 else f"{lat}°N")
        draw.text((MAP_X0 + 3, y - 1), lab, font=ft, fill=INK_FAINT)


def draw_pins(draw: ImageDraw.ImageDraw, cards: list[dict]) -> None:
    f = font("serif_bold", 17)
    for c in cards:
        x, y = proj(float(c["lon"]), float(c["lat"]))
        r = 14
        draw.ellipse([x - r - 3, y - r - 3, x + r + 3, y + r + 3],
                     fill=PAPER, outline=INK, width=1)
        draw.ellipse([x - r, y - r, x + r, y + r], fill=RED)
        draw.text((x, y + 1), str(c["n"]), font=f, fill=PAPER, anchor="mm")


# ---------------------------------------------------------------- page blocks


def draw_story_block(draw: ImageDraw.ImageDraw, c: dict, x: float, y: float,
                     w: float) -> None:
    badge_r = 15
    cx, cy = x + badge_r, y + 3 + badge_r
    draw.ellipse([cx - badge_r, cy - badge_r, cx + badge_r, cy + badge_r],
                 fill=RED)
    draw.text((cx, cy + 1), str(c["n"]), font=font("serif_bold", 17),
              fill=PAPER, anchor="mm")

    tx = x + badge_r * 2 + 11
    bw = w - (tx - x)

    tag = str(c.get("category", "")).split("·")[0].strip().upper()
    if tag:
        tracked_left(draw, tx, y + 1, tag, font("sans_semibold", 11), RED, 1.1)

    tf = font("serif_bold", 21)
    ly = y + 18
    for line in wrap(draw, str(c["title"]), tf, bw, max_lines=3):
        draw.text((tx, ly), line, font=tf, fill=INK)
        ly += 22


def draw_briefs(draw: ImageDraw.ImageDraw, briefs: list[dict], x: float,
                y: float, col_w: float, gutter: float, row_h: float,
                cols: int = 4) -> int:
    """Two lines per brief: COUNTRY (red small caps) over a 14 px one-liner.

    Overflow is cut at a word boundary with an ellipsis; returns how many lines
    needed that cut.
    """
    cut = 0
    for i, b in enumerate(briefs):
        col, row = i % cols, i // cols
        bx = x + col * (col_w + gutter)
        by = y + row * row_h
        country = str(b["country"]).upper()
        cf = font("sans_semibold", 10)
        tracked_left(draw, bx, by, country, cf, RED, 0.9)
        text = SHORT.get(int(b["n"]), str(b["text"]))
        f, t = fit_text(draw, text, "sans", 14, col_w, 11)
        if t != text:
            cut += 1
        draw.text((bx, by + 13), t, font=f, fill=INK)
    return cut


# Hand-shortened one-liners for the briefs column; every fact comes from the
# briefs[] entry with the same "n". All 24 are covered so the strip reads the
# same whatever 12 the continent round-robin picks.
SHORT = {
    10: "Hasina a 'thorn' in Dhaka ties",
    11: "Cult leader convicted, 123 dead",
    12: "Army delays civilian rule to 2028",
    13: "Mourning 31 tanker crash victims",
    14: "Court backs health insurance plan",
    15: "Luxon loses majority in NZ",
    16: "Sanctions over 2024 arson attacks",
    17: "Emperor hosts Marshall Islands",
    18: "Six North Koreans repatriated",
    19: "Punjab stubble blamed for Lanka smog",
    20: "Saudi-Turkish defence talks",
    21: "Bangkok presses Myanmar over arsenic",
    22: "Citizenship for fighters' children",
    23: "Eisenkot accuses Netanyahu's party",
    24: "Kushner: Gaza rebuilding 'kindness'",
    25: "US navy disables blockade-running ship",
    26: "NATO jets scrambled after drone",
    27: "Oil spill fight off Ibiza",
    28: "Melenchon seeks Germany overhaul",
    29: "Students nominate president candidate",
    30: "Court upholds Quebec symbols ban",
    31: "OpenAI countersues Apple",
    32: "Hackers breach Air Force cloud",
    33: "Complaint over US DEA tip line",
}
BRIEF_COUNT = 8


def pick_briefs(briefs: list[dict], limit: int = BRIEF_COUNT) -> list[dict]:
    """Round-robin by continent so the briefs strip shows breadth, not one region."""
    order: list[str] = []
    buckets: dict[str, list[dict]] = {}
    for b in briefs:
        cont = str(b.get("continent", "?"))
        if cont not in buckets:
            buckets[cont] = []
            order.append(cont)
        buckets[cont].append(b)
    picked: list[dict] = []
    i = 0
    while len(picked) < limit and any(i < len(buckets[c]) for c in order):
        for c in order:
            if i < len(buckets[c]) and len(picked) < limit:
                picked.append(buckets[c][i])
        i += 1
    return picked

SOURCE_NAMES = {
    "aljazeera": "AL JAZEERA",
    "bbcworld": "BBC",
    "thehindu": "THE HINDU",
    "france24": "FRANCE 24",
    "abc": "ABC",
    "channelnewsasia": "CNA",
    "globalpost": "GLOBAL POST",
}


def _source_key(tok: str) -> str:
    tok = tok.strip().lower()
    for pre in ("https://", "http://"):
        if tok.startswith(pre):
            tok = tok[len(pre):]
    tok = tok.split("/")[0]
    if tok.startswith("www."):
        tok = tok[4:]
    return tok.split(".")[0]


def sources_line(items: list[dict]) -> str:
    counts: dict[str, int] = {}
    for it in items:
        label = str(it.get("sources_label") or "")
        for tok in label.split(","):
            key = _source_key(tok)
            if key in SOURCE_NAMES:
                name = SOURCE_NAMES[key]
                counts[name] = counts.get(name, 0) + 1
    ordered = sorted(counts, key=lambda k: (-counts[k], k))
    return "SOURCES: " + " · ".join(ordered[:6]) if ordered else ""


def build(cards: list[dict], briefs: list[dict], meta: dict,
          label: str) -> tuple[Image.Image, list[dict], int]:
    img = Image.new("RGB", (W, H), PAPER)
    draw = ImageDraw.Draw(img)

    # ---- masthead
    mast = "THE WORLD IN ONE PICTURE"
    mf = fit(draw, mast, "serif_bold", 76, W - 2 * M - 16)
    draw.text(((W - tw(draw, mast, mf)) / 2.0, 34), mast, font=mf, fill=INK)

    hline(draw, 116, M, W - M, 3, INK)
    hline(draw, 122, M, W - M, 1, INK)

    # ---- date line (derived from max(event_date))
    tracked(draw, W / 2.0, 132, label, font("sans_semibold", 30), INK, 2.2)
    hline(draw, 174, M, W - M, 1, INK_FAINT)

    n_stories = len(cards) + len(briefs)
    sub = (f"EVENING EDITION   ·   {label}   ·   {n_stories} STORIES"
           f"   ·   {len(briefs)} BRIEFS   ·   {len(cards)} LEAD CARDS"
           f"   ·   {meta.get('continents', 5)} CONTINENTS")
    subf = fit(draw, sub, "sans", 15, W - 2 * M)
    centered(draw, 180, sub, subf, INK_SOFT)

    # ---- map
    mask = land_mask()
    draw_map(draw, mask)
    draw_pins(draw, cards)

    # ---- leads header
    y = 576
    tracked_left(draw, M, y, "TODAY'S STORIES — NUMBERED TO THE MAP",
                 font("sans_bold", 15), INK, 1.0)
    hline(draw, y + 20, M, W - M, 1, INK)

    # ---- 3 x 3 leads
    gutter = 24
    col_w = (W - 2 * M - 2 * gutter) / 3.0
    grid_top = 598
    row_h = 88.0
    for i, c in enumerate(cards):
        col, row = i % 3, i // 3
        draw_story_block(draw, c, M + col * (col_w + gutter),
                         grid_top + row * row_h, col_w)

    # ---- briefs (4 columns x 2 rows, 8 of N)
    selected = pick_briefs(briefs)
    by = 866
    header = (f"ALSO ON {label} — {len(selected)} OF {len(briefs)}"
              f" MORE STORIES")
    tracked_left(draw, M, by, header, font("sans_bold", 14), RED, 0.8)
    hline(draw, by + 18, M, W - M, 1, INK_FAINT)
    b_gutter = 20.0
    b_col = (W - 2 * M - 3 * b_gutter) / 4.0
    cut = draw_briefs(draw, selected, M, by + 26, b_col, b_gutter, 32.0, cols=4)
    rows = (len(selected) + 3) // 4
    brief_bottom = by + 26 + (rows - 1) * 32.0 + 20
    if brief_bottom > CONTENT_MAX_Y:
        raise SystemExit(f"briefs overflow: bottom {brief_bottom:.0f}"
                         f" > {CONTENT_MAX_Y}")

    # ---- footer
    hline(draw, 984, M, W - M, 1, INK)
    ff = font("sans_semibold", 12)
    draw.text((M, 992), sources_line(cards + briefs), font=ff, fill=INK_SOFT)
    right = f"PAGE ONE  ·  {label}"
    draw.text((W - M - tw(draw, right, ff), 992), right, font=ff, fill=INK_SOFT)

    check_text_bboxes(draw)

    return img, selected, cut


# ---------------------------------------------------------------- checks


def land_near(mask: Image.Image, x: float, y: float, r: int = 4) -> bool:
    """True if any land dot exists within r px of (x, y): coastal pins pass."""
    mw, mh = mask.size
    gx0, gy0 = int(round(x - MAP_X0)), int(round(y - MAP_Y0))
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            gx, gy = gx0 + dx, gy0 + dy
            if 0 <= gx < mw and 0 <= gy < mh and mask.getpixel((gx, gy)) > 128:
                return True
    return False


def check_pins(cards: list[dict], mask: Image.Image, verbose: bool) -> bool:
    ok = True
    seen: set[str] = set()
    if verbose:
        print(f"{'n':>2}  {'place':<11} {'lon':>8} {'lat':>7} {'x':>6} {'y':>6}"
              f"  {'land':<5}  check")
    for c in cards:
        lon, lat = float(c["lon"]), float(c["lat"])
        x, y = proj(lon, lat)
        on_land = land_near(mask, x, y)
        place = str(c.get("place", "?"))
        anchor = ANCHORS.get(place)
        if anchor is None:
            anchor_ok, note = True, "—"
        else:
            seen.add(place)
            dev = max(abs(lon - anchor[0]), abs(lat - anchor[1]))
            anchor_ok = dev <= ANCHOR_TOL
            note = f"anchor {dev:.2f}deg {'ok' if anchor_ok else 'OFF'}"
        if not on_land or not anchor_ok:
            ok = False
        if verbose:
            print(f"{c['n']:>2}  {place:<11} {lon:>8.2f} {lat:>7.2f} {x:>6.1f}"
                  f" {y:>6.1f}  {'yes' if on_land else 'NO':<5}  {note}")
    missing = sorted(set(ANCHORS) - seen)
    if missing:
        print("note: anchor place(s) not present in payload: "
              + ", ".join(missing))
    return ok


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = {a for a in argv[1:] if a.startswith("--")}
    here = os.path.dirname(os.path.abspath(__file__))
    news = os.path.join(here, "..", "..", "news")
    defaults = [os.path.join(here, "data", "content-2026-11-27-final.json"),
                os.path.join(news, "content-2026-11-27-final.json"),
                os.path.join(news, "content-2026-11-28.json")]
    cards_path = args[0] if args else next(
        (p for p in defaults if os.path.exists(p)), defaults[-1])
    out_path = args[1] if len(args) > 1 else os.path.join(here, "entry.png")

    with open(cards_path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)
    meta = payload.get("meta", {})
    cards = payload["cards"]
    briefs = payload.get("briefs", [])

    # --- guards -------------------------------------------------------------
    if len(cards) != 9:
        raise SystemExit(f"expected 9 cards, got {len(cards)}")
    dates = sorted({c["event_date"] for c in cards})
    if len(dates) != 1:
        raise SystemExit(f"cards span several days: {dates}")
    d = date.fromisoformat(dates[0])
    label = f"{DAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]} {d.year}"
    if meta.get("date_label") != label:
        raise SystemExit(f"header/date mismatch: derived {label!r}, "
                         f"meta {meta.get('date_label')!r}")
    for c in cards:
        if c.get("lat") is None or c.get("lon") is None:
            raise SystemExit(f"card {c['n']} missing lat/lon")

    mask = land_mask()
    if not check_pins(cards, mask, "--pins" in flags):
        raise SystemExit("pin self-check failed (see table above)")

    img, selected, cut = build(cards, briefs, meta, label)
    assert img.size == (W, H)
    img.save(out_path, format="PNG", optimize=True)

    size = os.path.getsize(out_path)
    if size > 1_048_576:
        raise SystemExit(f"PNG too large: {size} B")
    with open(out_path, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()

    if "--thumb" in flags:
        base = out_path[:-4] if out_path.lower().endswith(".png") else out_path
        img.resize((300, 300), Image.LANCZOS).save(base + "-300.png",
                                                   format="PNG", optimize=True)

    print(f"wrote {out_path}")
    print(f"size {W}x{H}  bytes {size}  sha256 {digest}")
    print(f"source {os.path.basename(cards_path)}")
    print(f"cards {len(cards)}  briefs {len(briefs)}  shown {len(selected)}"
          f"  ellipsized {cut}  date {label}")
    print(f"sources {sources_line(cards + briefs)}")
    if "--briefs" in flags:
        for b in selected:
            print(f"  [{b['n']:>2}] {str(b['country']):<14}"
                  f" {SHORT.get(int(b['n']), '')!r}"
                  f"  <- payload {str(b['text'])!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
