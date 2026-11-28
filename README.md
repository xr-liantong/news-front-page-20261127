# news-image-20261127 — Friday 27 November 2026 front page

One page, one picture: the world's news of **Friday 27 November 2026**, drawn as
a single 1024×1024 front page.

- `entry.png` — the scored artifact (PNG, 1024×1024, well under 1 MiB).
- `render.py` — the renderer (Python 3 + Pillow, no network, no clock, no
  randomness). Reads the research payload, writes `entry.png`.
- `data/content-2026-11-27-final.json` — the payload it was rendered from
  (news-content/v1: 9 lead cards with lat/lon, 24 briefs, all `event_date`
  2026-11-27).
- `main.ts` — copies `entry.png` to `$MAKEFUN_OUTPUT_DIR` (default `/output`)
  as `entry.png`. It renders nothing.

## Reproduce

```
python render.py data\content-2026-11-27-final.json entry.png
```

Two consecutive runs produce identical bytes (the PNG is written with
`optimize=True` and no timestamps are embedded).

Debug switches:

```
python render.py --pins             # pin table + geo self-checks (anchors, land mask)
python render.py --briefs           # which 12 briefs were picked, and their short text
python render.py --thumb            # also write entry-300.png for the 300 px readability check
```

## How the page is built

1. Masthead and a date line whose text is **derived from `max(event_date)`** —
   if the payload's `meta.date_label` disagrees with that derivation the renderer
   exits instead of drawing two different dates.
2. A dot-matrix world map (equal-cylinder projection) with 9 numbered pins, one
   per lead card; pins are checked against three anchor cities and against the
   land mask, so a bad `lat`/`lon` fails the build rather than shipping.
3. Nine lead cards in a 3×3 grid: number badge, continent/section label, headline.
4. Twelve of the 24 briefs in a 4×3 strip, picked round-robin across continents so
   the strip shows breadth instead of one region.
5. Footer: the newsrooms credited in the payload, and the page slug.

Everything on the page is a compression of the payload; no fact is added and no
date other than 27 November 2026 appears.

## Licence

MIT — see `LICENSE`.
