# match-cut

A Claude Code skill that makes **match-cut videos**: rapid cuts where a shape or object stays locked in exactly
the same spot from frame to frame. Images come from **public-domain** museum and library archives, your own
image files, or screenshots of web pages and UI components.

> "Make me a 5 second match cut of circles" · "vehicles from the past to the present" · "teapots, rainbow order" · "a match cut of our UI components"

![Vehicle wheels through time](examples/vehicle-wheels.jpg)
![Rainbow circles](examples/rainbow-circles.jpg)
![Teapots, object mode](examples/teapots.jpg)

## How it works

1. **Gather** images one of three ways:
   - `search` Wikimedia Commons, Europeana, Internet Archive, Smithsonian Open Access, Rijksmuseum, The Met,
     NASA and the Cleveland Museum of Art, keeping only public-domain / CC0 results;
   - `local` files or folders of your own;
   - `capture` screenshots of pages or elements (`"URL | css selector"`), via Playwright.
2. **Detect** the shape in every image: circles (Hough + least-squares refit), triangles, squares, pentagons,
   hexagons, or `object` (any subject; for your own images and screenshots it also finds small UI elements).
3. **Align**: scale and shift each image so the shape lands in the same place at the same size.
4. **Review** a contact sheet, drop false hits, choose the order (by colour, era, or by hand).
5. **Render** an H.264 MP4 with ffmpeg, plus a credits file (title, library, licence, URL per image).

## Install

```bash
git clone https://github.com/thomasmillercarr/match-cut-skill ~/.claude/skills/match-cut
pip install opencv-python-headless numpy requests   # plus ffmpeg on PATH
python ~/.claude/skills/match-cut/matchcut.py selftest
```

Then ask Claude Code for a match cut. `SKILL.md` holds the workflow Claude follows.

## Standalone use

```bash
python matchcut.py search "wheel" "coin" "planet" --shape circle --out runs/circles
# look at runs/circles/contact.jpg, note ids to drop
python matchcut.py render runs/circles --seconds 5 --order hue --drop 4,9

python matchcut.py local ./product-shots --shape object --out runs/products
python matchcut.py capture "https://example.com/charts | svg" --max 4 --dark --out runs/ui   # pip install playwright
python matchcut.py render runs/ui --seconds 5 --frac 0.4
```

`search` needs `--shape` (no default: pick what should stay still). `local` and `capture` default to `object`.

`render` options: `--pick` (exact images in order), `--drop`, `--order hue|random`, `--seconds`, `--fps`,
`--hold` (frames per image), `--size`, `--frac` (shape size as a fraction of the frame).

## API keys (optional)

- `SI_KEY`: Smithsonian via [api.data.gov](https://api.data.gov/signup/). The shared `DEMO_KEY` is limited
  to ~30 requests/hour.
- `EUROPEANA_KEY`: defaults to Europeana's public demo key.

Not covered: Library of Congress and Art Institute of Chicago (bot walls), NYPL (token required), National
Gallery of Art (no search API). Much of their public-domain material is on Wikimedia Commons anyway.

## Licences

Images are fetched at run time, nothing is bundled. `search` results are filtered to public domain / CC0, but
source tagging is occasionally wrong (especially on Commons), so check `*_credits.txt` before publishing.
Rights for `local` images and `capture` screenshots are yours to check; their credits are marked that way.
