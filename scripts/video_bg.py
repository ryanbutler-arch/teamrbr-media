"""Real moving-footage backgrounds for Reels (Pixabay stock video).

A slide asks for footage with  "video": "<search words>"  e.g.
  "garden flowers wind", "swimming pool water", "water fountain garden",
  "curtain window breeze", "kitchen tap water", "trees wind house", "rain window".
Its "bg" photo stays as the fallback, so a Reel never fails because of footage.

Needs the repo secret PIXABAY_KEY (free Pixabay account -> API docs page shows the key).
Pixabay Content License: free for commercial use, no attribution required, may be
modified into new works such as a video montage. Content may still show trademarks or
people, so clips tagged with people are skipped.

Quality gate (Ryan rejects soft pictures): a clip is used only if a 9:16 crop of it fills
1080x1920 with at most 5% upscaling, i.e. 4K landscape (2160 tall) or vertical 1080x1920+.
Clips used recently are remembered in brand/backgrounds/video-used.json so they don't repeat.
"""
import hashlib, json, os, subprocess, urllib.error, urllib.parse, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
USED = os.path.join(REPO, "brand", "backgrounds", "video-used.json")
PEOPLE = ("people", "person", "woman", "women", "man", "men", "girl", "boy", "child", "kid", "baby",
          "family", "couple", "lady", "face", "portrait", "crowd", "human", "model", "selfie")
MAX_UP = 1.05
GOOD = ("house", "home", "garden", "interior", "room", "living", "villa", "residential", "pool", "patio",
        "apartment", "architecture", "property", "bedroom", "bathroom", "lounge", "backyard", "estate", "cottage")
BAD = ("ruin", "abandoned", "old", "rust", "decay", "cemetery", "war", "fire", "snow", "winter", "night club",
       "church", "castle", "temple", "logo", "text", "animation", "3d", "render", "cartoon",
       "meat", "food", "cooking", "cook", "bacon", "steak", "fish", "chicken", "pork", "beef", "meal", "dish",
       "vegetables", "fruit", "bread", "cake", "restaurant", "dinner", "breakfast", "lunch", "eating", "chef",
       "insect", "bee", "spider", "snake", "dog", "cat", "bird", "animal", "car", "traffic", "city", "skyscraper")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
KEEP_USED = 150


def _load_used():
    try:
        return json.load(open(USED))
    except Exception:
        return []


def _save_used(ids):
    os.makedirs(os.path.dirname(USED), exist_ok=True)
    json.dump(ids[-KEEP_USED:], open(USED, "w"))


def _fits(v):
    w, h = v.get("width") or 0, v.get("height") or 0
    if not w or not h:
        return False
    if h >= w:  # vertical: scale to fill 1080x1920
        need = max(1080 / w, 1920 / h)
    else:       # landscape: crop 9:16 from the middle, height must carry 1920
        need = 1920 / h
    return need <= MAX_UP


def fetch(query, seed_text, dest_dir, used_now=None):
    """Download one suitable clip for `query`. Returns (path, clip_id) or (None, reason)."""
    key = os.environ.get("PIXABAY_KEY", "").strip()
    if not key:
        return None, "no PIXABAY_KEY secret"
    used = set(_load_used()) | set(used_now or [])
    url = "https://pixabay.com/api/videos/?" + urllib.parse.urlencode(
        {"key": key, "q": query[:100], "video_type": "film", "safesearch": "true", "per_page": 60, "order": "popular"})
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        data = json.load(urllib.request.urlopen(req, timeout=30))
    except urllib.error.HTTPError as e:
        body = e.read()[:160].decode("utf-8", "replace")
        return None, f"search failed: HTTP {e.code} {body}"
    except Exception as e:
        return None, f"search failed: {e!r}"[:200]
    cands = []
    for hit in data.get("hits", []):
        tags = (hit.get("tags") or "").lower()
        if any(p in set(tags.replace(",", " ").split()) for p in PEOPLE) or hit.get("id") in used:
            continue
        if (hit.get("duration") or 0) < 4:
            continue
        tagwords = set(tags.replace(",", " ").split())
        if any((b in tags) if " " in b else (b in tagwords) for b in BAD):
            continue
        if not any(g in tagwords for g in GOOD) and not any(w in tagwords for w in ("flowers", "flower", "water", "fountain", "curtain", "window", "trees", "sunset", "clouds")):
            continue  # must clearly be a home, room, garden or a calm home detail
        words = [w for w in query.lower().split() if len(w) > 2]
        match = sum(1 for w in words if w in tagwords) + sum(1 for g in GOOD if g in tagwords) * 0.5
        for size in ("large", "medium"):
            v = (hit.get("videos") or {}).get(size) or {}
            if v.get("url") and _fits(v):
                cands.append((match, hit["id"], v["url"])); break
    if not cands:
        return None, f"no sharp people-free clip for '{query}' ({len(data.get('hits', []))} results)"
    # best tag match first (all query words, home-related), then popularity; vary among the top few
    best = max(c[0] for c in cands)
    top = [c for c in cands if c[0] >= best - 0.5][:5]
    seed = int(hashlib.md5((seed_text + query).encode()).hexdigest(), 16)
    _, cid, curl = top[seed % len(top)]
    path = os.path.join(dest_dir, f"clip-{cid}.mp4")
    try:
        req = urllib.request.Request(curl, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
            f.write(r.read())
    except Exception as e:
        return None, f"download failed: {e!r}"[:200]
    ids = _load_used(); ids.append(cid); _save_used(ids)
    return path, cid


def filter_for(d):
    """ffmpeg filter for input 0 (the clip): fill 1080x1920, 30 fps, a touch of contrast, no audio."""
    return ("[0]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,"
            f"fps=30,setsar=1,eq=contrast=1.04:saturation=1.05,trim=duration={d:.2f},setpts=PTS-STARTPTS[b]")


# ---------------------------------------------------------------- vetted library
LIBRARY = os.path.join(REPO, "brand", "backgrounds", "video-library.json")


def _api(params):
    key = os.environ.get("PIXABAY_KEY", "").strip()
    url = "https://pixabay.com/api/videos/?" + urllib.parse.urlencode(dict(params, key=key))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def _download(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
        f.write(r.read())


def from_library(tag, seed_text, dest_dir, used_now=None):
    """Clip from the vetted library (brand/backgrounds/video-library.json) for "lib:<tag>"."""
    if not os.environ.get("PIXABAY_KEY", "").strip():
        return None, "no PIXABAY_KEY secret"
    try:
        lib = json.load(open(LIBRARY))
    except Exception:
        return None, "no video library yet"
    pool = [c for c in lib if tag in c.get("tags", [])] or []
    if not pool:
        return None, f"no approved clip tagged '{tag}'"
    recent = _load_used()[-20:] + list(used_now or [])
    fresh = [c for c in pool if c["id"] not in recent] or pool
    seed = int(hashlib.md5((seed_text + tag).encode()).hexdigest(), 16)
    c = fresh[seed % len(fresh)]
    try:
        hit = _api({"id": c["id"]})["hits"][0]
        v = hit["videos"]["large"] if _fits(hit["videos"].get("large") or {}) else hit["videos"]["medium"]
        path = os.path.join(dest_dir, f"clip-{c['id']}.mp4")
        _download(v["url"], path)
    except Exception as e:
        return None, f"library clip {c['id']} failed: {e!r}"[:200]
    ids = _load_used(); ids.append(c["id"]); _save_used(ids)
    return path, c["id"]


def scout(job_path):
    """Job {"type":"video_scout","out":"brand/backgrounds/video-scout/<name>","queries":{"tag":"search words",...}}
    Writes candidates.json and one contact sheet per tag (numbered thumbnails) for a human/Claude to vet."""
    from PIL import Image, ImageDraw
    job = json.load(open(job_path))
    out = os.path.join(REPO, job["out"]); os.makedirs(out, exist_ok=True)
    per = int(job.get("per_query", 9))
    cands = {}
    for tag, q in job["queries"].items():
        try:
            data = _api({"q": q[:100], "video_type": "film", "safesearch": "true", "per_page": 80, "order": "popular"})
        except Exception as e:
            print("search failed", tag, repr(e)); continue
        picks = []
        for hit in data.get("hits", []):
            tw = set((hit.get("tags") or "").lower().replace(",", " ").split())
            if any(p in tw for p in PEOPLE) or (hit.get("duration") or 0) < 5:
                continue
            v = hit["videos"].get("large") or {}
            if not (v.get("url") and _fits(v)):
                v = hit["videos"].get("medium") or {}
                if not (v.get("url") and _fits(v)):
                    continue
            thumb = v.get("thumbnail") or (hit["videos"].get("medium") or {}).get("thumbnail")
            if not thumb:
                continue
            picks.append({"id": hit["id"], "tags": hit.get("tags"), "w": v["width"], "h": v["height"],
                          "duration": hit.get("duration"), "thumb": thumb, "page": hit.get("pageURL")})
            if len(picks) >= per:
                break
        cands[tag] = picks
        tiles = []
        for i, p in enumerate(picks):
            tp = os.path.join(out, f"t-{p['id']}.jpg")
            try:
                _download(p["thumb"], tp)
                im = Image.open(tp).convert("RGB"); im.thumbnail((480, 480))
            except Exception:
                im = Image.new("RGB", (480, 270), "grey")
            d = ImageDraw.Draw(im); d.rectangle([0, 0, 120, 44], fill="black"); d.text((8, 8), f"{i+1}: {p['id']}", fill="white")
            tiles.append(im); os.remove(tp)
        if tiles:
            cols = 3; w = max(t.width for t in tiles); h = max(t.height for t in tiles)
            sheet = Image.new("RGB", (cols * (w + 8), ((len(tiles) + cols - 1) // cols) * (h + 8)), "white")
            for i, t in enumerate(tiles):
                sheet.paste(t, ((i % cols) * (w + 8), (i // cols) * (h + 8)))
            sheet.save(os.path.join(out, f"sheet-{tag}.jpg"), quality=85)
        print(tag, len(picks), "candidates")
    json.dump(cands, open(os.path.join(out, "candidates.json"), "w"), indent=1)
    return out
