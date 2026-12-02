---
name: match-cut
description: Make a match-cut video (rapid cuts between many images where the same shape or object stays locked in one spot) using only public-domain images from museum and library archives. Use whenever the user asks for a "match cut", "match-cut video", "shape supercut", or e.g. "5 second match cut of circles" / "teapots through history". Locks onto circles, triangles, squares, pentagons, hexagons, or any object's silhouette; can theme by subject, colour or era.
---

# Match cut

Script: `matchcut.py` in this skill's folder (needs `pip install opencv-python-headless numpy requests` + ffmpeg on PATH).
`python matchcut.py selftest` checks detection/alignment still works.

## Public-domain only

Every image comes from a library API, filtered to public domain / CC0:

| Source key | Library | Notes |
|---|---|---|
| commons | Wikimedia Commons | licence must be PD / CC0 |
| europeana | Europeana | `RIGHTS:*publicdomain*`; demo key `api2demo`, or `EUROPEANA_KEY` |
| archive | Internet Archive | `licenseurl:*publicdomain*` |
| smithsonian | Smithsonian Open Access | CC0 only. `DEMO_KEY` allows ~30 req/hr: set `SI_KEY` (free at api.data.gov/signup) |
| rijksmuseum | Rijksmuseum | Linked Art API, all CC0 |
| met | The Met | `isPublicDomain` only (uses v1.1 search) |
| nasa | NASA Image Library | NASA media is not copyrighted |
| cleveland | Cleveland Museum of Art (bonus) | `cc0=1` |

Not searched: **Library of Congress** and **Art Institute of Chicago** (bot walls block scripts; don't try to get around them), **NYPL** (needs an API token), **National Gallery of Art** (no search API). Lots of their PD material is on Wikimedia Commons, so it still turns up there. If asked, say so plainly.

Even with a PD tag, drop anything that is obviously modern branded artwork (airline/cartoon promos, game covers): Commons tags are sometimes wrong.

## What gets locked in place (`--shape`)

- `circle` (default): Hough + least-squares refit, very precise. Wheels, coins, clocks, planets, plates.
- `triangle` / `square` / `pentagon` / `hexagon`: largest convex polygon with that many corners.
- `object`: **any subject** on a plain-ish backdrop (most museum object photos). Centres its bounding box and
  scales its longest side to the same size. Works for teapots, chairs, vehicles, helmets, shoes, vases...
  Skips busy backgrounds; looks inside paper/mounts for drawings. Long thin objects show their surroundings.

Pick the mode from what should stay still: a matched *feature* (wheel → `circle`) is tighter than a whole
*object* (car → `object`). Offer the alternative if it fits better.

## Workflow

1. **Agree the brief** (ask only what's missing; default the rest):
   - what stays locked: shape or object (see above)
   - length: default 5 s; pace: `--hold` frames per image (default 4 at 24 fps ≈ 30 images in 5 s)
   - theme: subject, colour (rainbow sweep, single colour), or era (past → present)
2. **Turn it into 4–10 search terms for things that ARE that shape/object**, e.g.
   - circle: wheel, clock, coin, moon, planet, plate, medal, shield, porthole, globe, rose window
   - triangle: pyramid, pediment, sail, pennant, tent
   - square: tile, window, quilt block, stamp, chessboard
   - object: the object plus its variants/eras (teapot, tea kettle, samovar...)
   - era themes: one term per era (chariot wheel, carriage, penny-farthing, automobile, lunar rover, Mars rover)
3. **Search** (all sources, in parallel; takes a few minutes):
   ```
   python matchcut.py search "wheel" "clock" "coin" --shape circle --out <scratch>/<name>
   ```
   Report failing sources to the user, don't hide them. `--sources met,commons` to limit.
4. **Review the contact sheet**: `Read` `<out>/contact.jpg`. Tiles are pre-aligned, with a green ring where the
   shape/object should sit and the id in yellow. Drop false hits (ring not on a real object, sketches, text
   panels, cropped objects, photo albums). Titles/queries: read `manifest.json`
   (print titles with `ascii()` on Windows consoles). Too few good hits (< ~20 for 5 s)? Search more terms.
5. **Render**:
   ```
   python matchcut.py render <out> --seconds 5 --drop 3,7,12
   python matchcut.py render <out> --seconds 5 --pick 43,44,20,12,...   # exact images, exact order
   ```
   - `--order hue` sorts by mean hue inside the shape (greys last). It is fooled by mostly-white objects with
     coloured accents, so for colour themes pick the order by eye from the sheet (use hue values as a guide).
   - Era themes: order with `--pick` from titles/dates; say where dates were guessed.
   - `--size 1080` (square), `--fps 24`, `--hold 4`, `--frac 0.3` (shape radius as fraction of frame;
     use ~0.4 for `object`).
6. **Check before handing over**: pull a frame strip and look at it.
   ```
   ffmpeg -loglevel error -y -i <out>/matchcut.mp4 -vf "select='not(mod(n\,12))',scale=180:-1,tile=10x1" -frames:v 1 <out>/strip.jpg
   ```
   The shape/object must sit in the same spot in every frame.
7. **Deliver**: copy `matchcut.mp4` and `matchcut_credits.txt` (title | library | licence | page URL for every
   image used) into the user's working folder under `match-cuts/`, and send the video.

## Iterating

"Only blue ones", "slower", "reverse it" → same folder, new render options (no re-search).
New shape, object or subject → new `search` into a new folder.
