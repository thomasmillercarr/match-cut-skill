---
name: match-cut
description: Make a match-cut video (rapid cuts between many images where the same shape or object stays locked in one spot). Images come from public-domain museum and library archives, the user's own image files, or screenshots of web pages and UI elements. Use whenever the user asks for a "match cut", "match-cut video", "shape supercut", e.g. "5 second match cut of circles", "teapots through history", or "a match cut of our UI components". Locks onto circles, triangles, squares, pentagons, hexagons, or any object/component; can theme by subject, colour or era.
---

# Match cut

Script: `matchcut.py` in this skill's folder (needs `pip install opencv-python-headless numpy requests` + ffmpeg on PATH;
`capture` also needs `pip install playwright`, and uses the installed Chrome by default).
`python matchcut.py selftest` checks detection/alignment still works.

## Pick the image source from the ask

| Ask is about... | Command | Rights |
|---|---|---|
| Things in the world (wheels, teapots, planets, eras) | `search` | Public domain / CC0 archives only (below) |
| The user's own photos, renders, product shots | `local` | User-supplied; credits say "check rights" |
| Websites, apps, UI components, products online | `capture` | Screenshots; credits say "check rights" |

Don't force archive images onto an ask about software, a brand or the user's own work, and don't default to
circles. Choose the subject and lock from what the user asked for.

### `search`: public-domain archives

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

### `local`: the user's own images

```
python matchcut.py local <folder or files...> --shape object --out <scratch>/<name>
```

### `capture`: screenshots of pages or elements

```
python matchcut.py capture "https://site/docs/calendar | .preview" "https://site/charts | svg" --max 3 --dark --out <scratch>/<name>
```

- Spec is `URL` (viewport shot) or `URL | css selector` (screenshot each match, up to `--max`).
- Find selectors first by looking at the page in a browser tool. Prefer the element that *is* the component
  (`svg`, `canvas`, a preview container), not the whole page.
- `--dark` for a consistent dark set; `--wait` (ms) if animations haven't finished.
- Known limit: some WebGL/canvas charts screenshot blank in headless Chrome. Check the contact sheet and drop them.
- Only capture public pages. Never sign in, and never capture anything behind a login or paywall.

## What gets locked in place (`--shape`)

- `object` (default for `local`/`capture`): **any subject**. Centres its bounding box and scales its longest side to
  the same size. Archive photos need a plain-ish backdrop; for `local`/`capture` a fallback also finds small subjects
  (a button, a slider) by contrast with the image edge.
- `circle`: Hough + least-squares refit, very precise. Wheels, coins, clocks, planets, plates, donut charts.
- `triangle` / `square` / `pentagon` / `hexagon`: largest convex polygon with that many corners.

`search` has no default: pick the mode from what should stay still. A matched *feature* (wheel → `circle`) is
tighter than a whole *object* (car → `object`). Offer the alternative if it fits better.

## Workflow

1. **Agree the brief** (ask only what's missing; default the rest):
   - source: archives, the user's images, or screenshots (see table above)
   - what stays locked: shape or object
   - length: default 5 s; pace: `--hold` frames per image (default 4 at 24 fps ≈ 30 images in 5 s)
   - theme: subject, colour (rainbow sweep, single colour), or era (past → present)
2. **Gather images.**
   - `search`: 4–10 terms for things that ARE that shape/object, e.g. circle: wheel, clock, coin, moon, rose
     window; triangle: pyramid, pediment, sail; square: tile, window, quilt block; object: the object plus its
     variants/eras (teapot, tea kettle, samovar); era themes: one term per era. Takes a few minutes; report
     failing sources, don't hide them. `--sources met,commons` to limit.
   - `local` / `capture`: as above.
3. **Review the contact sheet**: `Read` `<out>/contact.jpg`. Tiles are pre-aligned, with a green ring where the
   shape/object should sit and the id in yellow. Drop false hits (ring not on a real object, blank captures,
   sketches, text panels, cropped objects). Titles: read `manifest.json` (print with `ascii()` on Windows
   consoles). Too few good hits (< ~15 for 5 s)? Gather more.
4. **Render**:
   ```
   python matchcut.py render <out> --seconds 5 --drop 3,7,12
   python matchcut.py render <out> --seconds 5 --pick 43,44,20,12,...   # exact images, exact order
   ```
   - `--order hue` sorts by mean hue inside the shape (greys last). It is fooled by mostly-white objects with
     coloured accents, so for colour themes pick the order by eye from the sheet.
   - Era themes: order with `--pick` from titles/dates; say where dates were guessed.
   - Mixed sources (e.g. several libraries): interleave them with `--pick` so one doesn't dominate a run.
   - `--size 1080` (square), `--fps 24`, `--hold 4`, `--frac 0.3` (shape radius as fraction of frame;
     use ~0.4 for `object`).
5. **Check before handing over**: pull a frame strip and look at it.
   ```
   ffmpeg -loglevel error -y -i <out>/matchcut.mp4 -vf "select='not(mod(n\,12))',scale=180:-1,tile=10x1" -frames:v 1 <out>/strip.jpg
   ```
   The shape/object must sit in the same spot in every frame.
6. **Deliver**: copy `matchcut.mp4` and `matchcut_credits.txt` (title | source | licence | page for every
   image used) into the user's working folder under `match-cuts/`, and send the video. For `local`/`capture`,
   tell the user the rights are theirs to check.

## Iterating

"Only blue ones", "slower", "reverse it" → same folder, new render options (no re-gather).
New shape, object or subject → new `search` / `local` / `capture` into a new folder.
