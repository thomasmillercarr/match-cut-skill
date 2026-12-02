"""Match-cut builder: images -> shape/object detection -> alignment -> video.

  python matchcut.py search "wheel" "clock face" --shape circle --out DIR   (public-domain archives)
  python matchcut.py local ./photos more.jpg --shape object --out DIR       (your own images)
  python matchcut.py capture "https://site/page | .card" --max 3 --out DIR  (screenshots; needs playwright)
  python matchcut.py render DIR --seconds 5 [--order hue] [--drop 3,7] [--pick 1,4,9]
  python matchcut.py selftest
"""
import argparse, concurrent.futures as cf, json, math, os, random, subprocess, sys
import cv2, numpy as np, requests

UA = {"User-Agent": "matchcut-skill/1.0 (public-domain match-cut tool)"}
IMG_W = 1200


def get(url, **kw):
    r = requests.get(url, headers=kw.pop("headers", UA), timeout=40, **kw)
    r.raise_for_status()
    return r


# ---------- sources: each yields dicts {title, url (image), page, license} ----------
# ponytail: Library of Congress + Art Institute of Chicago images (bot walls), NYPL (needs token) and
# National Gallery of Art (no search API) are skipped; their PD holdings are largely mirrored on Commons.

def commons(q, n):
    j = get("https://commons.wikimedia.org/w/api.php", params={
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"{q} filetype:bitmap", "gsrlimit": n * 3, "prop": "imageinfo",
        "iiprop": "url|extmetadata", "iiurlwidth": IMG_W}).json()
    for p in (j.get("query", {}).get("pages", {}) or {}).values():
        ii = p["imageinfo"][0]
        lic = ii.get("extmetadata", {}).get("LicenseShortName", {}).get("value", "")
        if any(k in lic.lower() for k in ("public domain", "cc0", "pd")) or lic.lower().startswith("pd"):
            yield dict(title=p["title"][5:], url=ii.get("thumburl", ii["url"]), page=ii["descriptionurl"], license=lic)


def europeana(q, n):
    j = get("https://api.europeana.eu/record/v2/search.json", params={
        "wskey": os.environ.get("EUROPEANA_KEY", "api2demo"), "query": q, "rows": n,
        "qf": ["TYPE:IMAGE", "RIGHTS:*publicdomain*"], "media": "true"}).json()
    for it in j.get("items", []):
        url = (it.get("edmIsShownBy") or it.get("edmPreview") or [None])[0]
        if url:
            yield dict(title=(it.get("title") or ["?"])[0], url=url, page=it.get("guid", ""), license=it["rights"][0])


def archive(q, n):
    j = get("https://archive.org/advancedsearch.php", params={
        "q": f"({q}) AND mediatype:image AND licenseurl:*publicdomain*", "fl[]": ["identifier", "title", "licenseurl"],
        "rows": n, "output": "json"}).json()
    for d in j["response"]["docs"]:
        try:
            files = get(f"https://archive.org/metadata/{d['identifier']}").json().get("files", [])
        except Exception:
            continue
        jpg = [f for f in files if f.get("format") in ("JPEG", "PNG") and f.get("source") == "original"]
        if jpg:
            yield dict(title=d.get("title", d["identifier"]), page=f"https://archive.org/details/{d['identifier']}",
                       url=f"https://archive.org/download/{d['identifier']}/{jpg[0]['name']}", license=d.get("licenseurl", "PD"))


def smithsonian(q, n):
    j = get("https://api.si.edu/openaccess/api/v1.0/search", params={
        "q": f"{q} AND online_media_type:Images", "rows": n * 2,
        "api_key": os.environ.get("SI_KEY", "DEMO_KEY")}).json()
    if "error" in j:  # DEMO_KEY allows ~30 req/hr; free key at api.data.gov/signup -> SI_KEY
        raise RuntimeError(j["error"].get("code"))
    for row in j["response"]["rows"]:
        c = row["content"]["descriptiveNonRepeating"]
        for m in c.get("online_media", {}).get("media", [])[:1]:
            if m.get("usage", {}).get("access") == "CC0" and m.get("type") == "Images":
                yield dict(title=row["title"], url=m["content"] + f"&max={IMG_W}", page=c.get("record_link", ""), license="CC0")


def rijksmuseum(q, n):
    A = {**UA, "Accept": "application/ld+json"}
    j = get("https://data.rijksmuseum.nl/search/collection", params={"description": q, "imageAvailable": "true"}).json()
    for it in j.get("orderedItems", [])[:n]:
        try:
            obj = get(it["id"], headers=A).json()
            vis = get(obj["shows"][0]["id"], headers=A).json()
            dig = get(vis["digitally_shown_by"][0]["id"], headers=A).json()
            url = dig["access_point"][0]["id"].replace("/full/max/", f"/full/{IMG_W},/")
            title = next((x["content"] for x in obj.get("identified_by", []) if x.get("type") == "Name"), it["id"])
            yield dict(title=title, url=url, page=it["id"], license="CC0 (Rijksmuseum)")
        except Exception:
            continue


def met(q, n):
    ids = get("https://collectionapi.metmuseum.org/public/collection/v1.1/search",  # v1 retired 2026-10-01
              params={"q": q, "hasImages": "true", "limit": n * 3}).json().get("objectIDs") or []
    found = 0
    for i in ids[: n * 3]:
        try:
            o = get(f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{i}").json()
        except Exception:
            continue
        if o.get("isPublicDomain") and o.get("primaryImageSmall"):
            found += 1
            yield dict(title=o["title"], url=o["primaryImageSmall"], page=o["objectURL"], license="CC0 (The Met)")
            if found >= n:
                return


def nasa(q, n):
    j = get("https://images-api.nasa.gov/search", params={"q": q, "media_type": "image"}).json()
    for it in j["collection"]["items"][:n]:
        d = it["data"][0]
        url = it["links"][0]["href"].replace("~thumb.", "~medium.")
        yield dict(title=d["title"], url=url, page=f"https://images.nasa.gov/details/{d['nasa_id']}", license="NASA (not copyrighted)")


def cleveland(q, n):  # bonus: Cleveland Museum of Art
    j = get("https://openaccess-api.clevelandart.org/api/artworks/", params={"q": q, "cc0": 1, "has_image": 1, "limit": n}).json()
    for d in j["data"]:
        web = (d.get("images") or {}).get("web")
        if web:
            yield dict(title=d["title"], url=web["url"], page=d["url"], license="CC0 (Cleveland Museum of Art)")


SOURCES = dict(commons=commons, europeana=europeana, archive=archive, smithsonian=smithsonian,
               rijksmuseum=rijksmuseum, met=met, nasa=nasa, cleveland=cleveland)


# ---------- shape detection: returns (cx, cy, r) in image pixels or None ----------

def detect(img, shape):
    h, w = img.shape[:2]
    s = 800 / max(h, w)
    small = cv2.resize(img, None, fx=s, fy=s) if s < 1 else img.copy()
    s = min(s, 1)
    g = cv2.medianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), 5)
    m = min(g.shape)
    if shape == "object":
        b = object_box(small)
        return None if b is None else ((b[0] + b[2] / 2) / s, (b[1] + b[3] / 2) / s, max(b[2], b[3]) / 2 / s)
    if shape == "circle":
        c = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT_ALT, dp=1.5, minDist=m / 4, param1=200, param2=0.8,
                             minRadius=int(m * 0.12), maxRadius=int(m * 0.5))
        if c is None:
            return None
        x, y, r = max(c[0], key=lambda t: t[2])  # biggest circle = the subject
        ys, xs = np.nonzero(cv2.Canny(g, 50, 150))
        for _ in range(2):  # Hough is a few px off; least-squares refit on edge pixels near the ring
            sel = np.abs(np.hypot(xs - x, ys - y) - r) < 0.08 * r
            if sel.sum() < 30:
                break
            X, Y = xs[sel].astype(float), ys[sel].astype(float)
            (cx2, cy2, c0), *_ = np.linalg.lstsq(np.c_[X, Y, np.ones_like(X)], X * X + Y * Y, rcond=None)
            x, y = cx2 / 2, cy2 / 2
            r = math.sqrt(c0 + x * x + y * y)
        return x / s, y / s, r / s
    sides = {"triangle": 3, "square": 4, "pentagon": 5, "hexagon": 6}[shape]
    edges = cv2.dilate(cv2.Canny(g, 50, 150), None)
    best = None
    for cnt in cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
        a = cv2.contourArea(cnt)
        if a < 0.04 * g.size:
            continue
        ap = cv2.approxPolyDP(cnt, 0.03 * cv2.arcLength(cnt, True), True)
        if len(ap) == sides and cv2.isContourConvex(ap) and (best is None or a > best[0]):
            best = (a, ap)
    if best is None:
        return None
    (x, y), r = cv2.minEnclosingCircle(best[1])
    return x / s, y / s, r / s


def object_box(img, depth=0):
    """Bounding box (x, y, w, h) of the main subject on a plain-ish backdrop (typical museum shot), or None."""
    H, W = img.shape[:2]
    border = np.concatenate([img[:6].reshape(-1, 3), img[-6:].reshape(-1, 3),
                             img[:, :6].reshape(-1, 3), img[:, -6:].reshape(-1, 3)]).astype(float)
    if border.std(0).mean() > 30:  # busy background -> can't separate subject reliably
        return None
    fg = (np.linalg.norm(img.astype(float) - np.median(border, 0), axis=2) > 40).astype(np.uint8)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    cnts = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    if not cnts:
        return None
    c = max(cnts, key=cv2.contourArea)
    bx, by, bw, bh = cv2.boundingRect(c)
    if cv2.contourArea(c) > 0.92 * bw * bh and depth < 2:  # solid rectangle = sheet/print/mount: look inside it
        i = int(0.04 * min(bw, bh))
        inner = object_box(img[by + i:by + bh - i, bx + i:bx + bw - i], depth + 1)
        return None if inner is None else (inner[0] + bx + i, inner[1] + by + i, inner[2], inner[3])
    touches = (bx <= 2) + (by <= 2) + (bx + bw >= W - 2) + (by + bh >= H - 2)
    if bw * bh < 0.05 * W * H or touches >= 2:  # too small, or cropped off the frame
        return None
    return bx, by, bw, bh


def align(img, det, S, frac=0.3):
    """Scale + shift so the detected shape sits dead centre at radius frac*S."""
    x, y, r = det
    k = frac * S / r
    M = np.float32([[k, 0, S / 2 - k * x], [0, k, S / 2 - k * y]])
    return cv2.warpAffine(img, M, (S, S), flags=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC, borderValue=(0, 0, 0))


def mean_hue(img, det):
    mask = np.zeros(img.shape[:2], np.uint8)
    cv2.circle(mask, (int(det[0]), int(det[1])), int(det[2] * 0.9), 255, -1)
    h, sat, v = cv2.mean(cv2.cvtColor(img, cv2.COLOR_BGR2HSV), mask)[:3]
    return float(h), float(sat), float(v)


# ---------- commands ----------

def cmd_search(a):
    raw = os.path.join(a.out, "raw")
    os.makedirs(raw, exist_ok=True)
    srcs = a.sources.split(",") if a.sources else list(SOURCES)
    hits = []

    def run(name, q):
        try:
            return [dict(r, source=name, query=q) for r in SOURCES[name](q, a.per_source)]
        except Exception as e:
            print(f"  {name} '{q}': failed ({e.__class__.__name__}: {e})"[:200], file=sys.stderr)
            return []

    with cf.ThreadPoolExecutor(8) as ex:
        for res in ex.map(lambda t: run(*t), [(s, q) for s in srcs for q in a.queries]):
            hits += res
    seen, cands = set(), []
    for h in hits:
        if h["url"] not in seen:
            seen.add(h["url"]); cands.append(h)
    print(f"{len(cands)} public-domain candidates; downloading + detecting {a.shape}s...")

    def fetch(i_h):
        i, h = i_h
        try:
            buf = np.frombuffer(get(h["url"]).content, np.uint8)
            img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
            if img is None or min(img.shape[:2]) < 300:
                return None
            det = detect(img, a.shape)
            if det is None:
                return None
            f = os.path.join(raw, f"{i:04d}.jpg")
            cv2.imwrite(f, img)
            return dict(h, file=f, det=[float(v) for v in det], hsv=mean_hue(img, det))
        except Exception:
            return None

    with cf.ThreadPoolExecutor(8) as ex:
        items = [r for r in ex.map(fetch, enumerate(cands)) if r]
    for n, it in enumerate(items):
        it["id"] = n
    json.dump(dict(shape=a.shape, queries=a.queries, items=items), open(os.path.join(a.out, "manifest.json"), "w"), indent=1)
    by = {}
    for it in items:
        by[it["source"]] = by.get(it["source"], 0) + 1
    print(f"{len(items)} with a {a.shape}: {by}")
    contact_sheet(items, os.path.join(a.out, "contact.jpg"))
    print("contact sheet:", os.path.join(a.out, "contact.jpg"))


def tight_box(img):
    """Fallback lock for screenshots/UI: box around pixels that differ from the image's own edge colour.
    Unlike object_box it accepts small subjects and busy edges, so use it only for your own images."""
    edge = np.concatenate([img[:4].reshape(-1, 3), img[-4:].reshape(-1, 3), img[:, :4].reshape(-1, 3), img[:, -4:].reshape(-1, 3)])
    fg = (np.abs(img.astype(int) - np.median(edge, 0)).max(2) > 28).astype(np.uint8)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    ys, xs = np.nonzero(fg)
    if len(xs) < 50:
        return None
    x0, x1, y0, y1 = np.percentile(xs, .5), np.percentile(xs, 99.5), np.percentile(ys, .5), np.percentile(ys, 99.5)
    return (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0) / 2 * 1.08


def ingest(entries, shape, out):
    """entries: dicts with file (local path), title, source, license, page. Detect, copy, write manifest + sheet."""
    raw = os.path.join(out, "raw")
    os.makedirs(raw, exist_ok=True)
    items = []
    for e in entries:
        img = cv2.imread(e["file"])
        if img is None:
            print("  unreadable:", e["file"], file=sys.stderr); continue
        det = detect(img, shape)
        if det is None and shape == "object":
            det = tight_box(img)
        if det is None:
            print(f"  no {shape} found:", e["file"], file=sys.stderr); continue
        f = os.path.join(raw, f"{len(items):04d}.png")
        cv2.imwrite(f, img)
        items.append(dict(e, id=len(items), file=f, det=[float(v) for v in det], hsv=mean_hue(img, det)))
    json.dump(dict(shape=shape, queries=[], items=items), open(os.path.join(out, "manifest.json"), "w"), indent=1)
    contact_sheet(items, os.path.join(out, "contact.jpg"))
    print(f"{len(items)} with a {shape}; contact sheet:", os.path.join(out, "contact.jpg"))


def cmd_local(a):
    exts = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")
    files = []
    for p in a.paths:
        files += sorted(os.path.join(p, f) for f in os.listdir(p) if f.lower().endswith(exts)) if os.path.isdir(p) else [p]
    ingest([dict(file=f, title=os.path.basename(f), source="local", license=a.license, page=f) for f in files], a.shape, a.out)


def cmd_capture(a):
    """Screenshot pages or elements. Spec: URL, or 'URL | css selector' (each match, up to --max)."""
    from playwright.sync_api import sync_playwright  # ponytail: optional dep, only this command needs it
    shots = os.path.join(a.out, "shots")
    os.makedirs(shots, exist_ok=True)
    entries = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel=a.browser or None)
        pg = b.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=2,
                        color_scheme="dark" if a.dark else "light")
        for spec in a.specs:
            url, _, sel = (s.strip() for s in spec.partition("|"))
            try:
                pg.goto(url, wait_until="domcontentloaded", timeout=45000)
                pg.wait_for_timeout(a.wait)
                for y in range(0, 6000, 800):  # trigger lazy-loaded content
                    pg.evaluate(f"window.scrollTo(0,{y})"); pg.wait_for_timeout(150)
                pg.evaluate("window.scrollTo(0,0)")
                if sel:  # skip hidden matches and icon-sized ones (a bare `svg` selector hits icons first)
                    big = lambda bb: bb and bb["width"] >= 120 and bb["height"] >= 80
                    targets = [t for t in pg.locator(sel).all() if t.is_visible() and big(t.bounding_box())][:a.max]
                else:
                    targets = [None]
                if not targets:
                    print("  no visible match:", spec, file=sys.stderr)
                for t in targets:
                    f = os.path.join(shots, f"{len(entries):04d}.png")
                    try:
                        if t is None:
                            pg.wait_for_timeout(1000); pg.screenshot(path=f)
                        else:
                            t.scroll_into_view_if_needed(timeout=8000); pg.wait_for_timeout(a.wait)  # let animations finish
                            t.screenshot(path=f, timeout=15000)
                    except Exception as e:
                        print(f"  skipped one match on {url}: {str(e)[:80]}", file=sys.stderr); continue
                    entries.append(dict(file=f, title=pg.title()[:80], source="screenshot", license=a.license, page=url))
                    print(f"  {len(entries) - 1:3d} {url} {sel}")
            except Exception as e:
                print(f"  failed {spec}: {str(e)[:120]}", file=sys.stderr)
        b.close()
    ingest(entries, a.shape, a.out)


def contact_sheet(items, path, T=220, cols=8):
    if not items:
        return
    rows = math.ceil(len(items) / cols)
    sheet = np.zeros((rows * T, cols * T, 3), np.uint8)
    for it in items:
        tile = align(cv2.imread(it["file"]), it["det"], T)
        cv2.circle(tile, (T // 2, T // 2), int(0.3 * T), (0, 255, 0), 1)
        cv2.putText(tile, str(it["id"]), (5, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        r, c = divmod(it["id"], cols)
        sheet[r * T:(r + 1) * T, c * T:(c + 1) * T] = tile
    cv2.imwrite(path, sheet)


def cmd_render(a):
    man = json.load(open(os.path.join(a.dir, "manifest.json")))
    items = man["items"]
    if a.pick:
        order = [int(x) for x in a.pick.split(",")]
        items = [next(i for i in items if i["id"] == k) for k in order]
    drop = {int(x) for x in a.drop.split(",")} if a.drop else set()
    items = [i for i in items if i["id"] not in drop]
    if a.order == "hue":
        items.sort(key=lambda i: (i["hsv"][1] < 40, i["hsv"][0]))  # greys last, then round the colour wheel
    elif a.order == "random":
        random.Random(1).shuffle(items)
    total = int(a.seconds * a.fps)
    n = min(len(items), max(1, total // a.hold))
    items = items[:n]
    assert items, "no images to render"
    out = a.output or os.path.join(a.dir, "matchcut.mp4")
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                          "-s", f"{a.size}x{a.size}", "-r", str(a.fps), "-i", "-", "-c:v", "libx264",
                          "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    for k in range(total):  # spread frames evenly so the cut lands exactly on --seconds
        it = items[k * n // total]
        if k == 0 or items[(k - 1) * n // total] is not it:
            frame = align(cv2.imread(it["file"]), it["det"], a.size, a.frac).tobytes()
        p.stdin.write(frame)
    p.stdin.close()
    assert p.wait() == 0, "ffmpeg failed"
    with open(os.path.splitext(out)[0] + "_credits.txt", "w", encoding="utf-8") as f:
        for it in items:
            f.write(f"{it['title']} | {it['source']} | {it['license']} | {it['page']}\n")
    print(f"{out}: {n} images, {a.seconds}s @ {a.fps}fps (~{total / n:.1f} frames each)")


def cmd_selftest(_):
    S = 600
    img = np.full((S, S + 200, 3), 30, np.uint8)
    cv2.circle(img, (450, 250), 140, (40, 180, 220), -1)
    x, y, r = detect(img, "circle")
    assert abs(x - 450) < 8 and abs(y - 250) < 8 and abs(r - 140) < 10, (x, y, r)
    out = align(img, (x, y, r), 400)
    # circle should land centred with radius 0.3*400 = 120
    assert out[200, 200 + 112].tolist() == [40, 180, 220] and out[200, 200 + 128].tolist() == [30, 30, 30]
    assert out[200 - 112, 200].tolist() == [40, 180, 220] and out[200 - 128, 200].tolist() == [30, 30, 30]
    tri = np.full((S, S, 3), 255, np.uint8)
    cv2.fillPoly(tri, [np.array([[300, 80], [520, 480], [80, 480]])], (0, 0, 0))
    assert detect(tri, "triangle") is not None and detect(tri, "square") is None
    car = np.full((S, S + 300, 3), 240, np.uint8)  # wide blob on plain backdrop -> object box
    cv2.ellipse(car, (450, 325), (250, 75), 0, 0, 360, (30, 30, 160), -1)
    x, y, r = detect(car, "object")
    assert abs(x - 450) < 10 and abs(y - 325) < 10 and abs(r - 250) < 12, (x, y, r)
    sheet = np.full((S, S + 300, 3), 60, np.uint8)  # drawing on paper on a dark scanner bed
    cv2.rectangle(sheet, (50, 50), (850, 550), (225, 235, 240), -1)
    cv2.ellipse(sheet, (450, 300), (150, 50), 0, 0, 360, (40, 40, 40), -1)
    x, y, r = detect(sheet, "object")
    assert abs(x - 450) < 10 and abs(y - 300) < 10 and abs(r - 150) < 12, (x, y, r)
    noisy = np.random.default_rng(0).integers(0, 255, (S, S, 3), dtype=np.uint8)
    assert detect(noisy, "object") is None
    ui = np.full((S, S + 300, 3), 18, np.uint8)  # small UI control on a dark page -> tight_box fallback
    cv2.rectangle(ui, (400, 280), (520, 320), (230, 230, 230), -1)
    assert detect(ui, "object") is None
    x, y, r = tight_box(ui)
    assert abs(x - 460) < 4 and abs(y - 300) < 4 and abs(r - 60 * 1.08) < 5, (x, y, r)
    print("selftest ok")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    shapes = ["circle", "triangle", "square", "pentagon", "hexagon", "object"]
    s = sp.add_parser("search")
    s.add_argument("queries", nargs="+")
    s.add_argument("--shape", required=True, choices=shapes)  # ponytail: no default; pick from the user's ask
    s.add_argument("--out", required=True)
    s.add_argument("--per-source", type=int, default=12)
    s.add_argument("--sources", help="comma list, default all: " + ",".join(SOURCES))
    lo = sp.add_parser("local", help="use your own image files / folders")
    lo.add_argument("paths", nargs="+")
    lo.add_argument("--shape", default="object", choices=shapes)
    lo.add_argument("--out", required=True)
    lo.add_argument("--license", default="user-supplied (check rights)")
    ca = sp.add_parser("capture", help="screenshot web pages or elements: 'URL' or 'URL | css selector'")
    ca.add_argument("specs", nargs="+")
    ca.add_argument("--shape", default="object", choices=shapes)
    ca.add_argument("--out", required=True)
    ca.add_argument("--max", type=int, default=1, help="elements per selector")
    ca.add_argument("--wait", type=int, default=2500, help="ms to wait for content/animations")
    ca.add_argument("--dark", action="store_true", help="prefer dark colour scheme")
    ca.add_argument("--browser", default="chrome", help="installed channel (chrome/msedge); '' for Playwright's own")
    ca.add_argument("--license", default="screenshot (check rights)")
    r = sp.add_parser("render")
    r.add_argument("dir")
    r.add_argument("--seconds", type=float, default=5)
    r.add_argument("--fps", type=int, default=24)
    r.add_argument("--hold", type=int, default=4, help="target frames per image")
    r.add_argument("--size", type=int, default=1080)
    r.add_argument("--frac", type=float, default=0.3, help="shape radius as fraction of frame")
    r.add_argument("--order", choices=["as-is", "hue", "random"], default="as-is")
    r.add_argument("--pick", help="exact ids in order")
    r.add_argument("--drop", help="ids to exclude")
    r.add_argument("--output")
    sp.add_parser("selftest")
    a = ap.parse_args()
    {"search": cmd_search, "local": cmd_local, "capture": cmd_capture, "render": cmd_render, "selftest": cmd_selftest}[a.cmd](a)
