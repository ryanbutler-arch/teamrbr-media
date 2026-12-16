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
        if any(p in tags for p in PEOPLE) or hit.get("id") in used:
            continue
        if (hit.get("duration") or 0) < 4:
            continue
        for size in ("large", "medium"):
            v = (hit.get("videos") or {}).get(size) or {}
            if v.get("url") and _fits(v):
                cands.append((hit["id"], v["url"])); break
    if not cands:
        return None, f"no sharp people-free clip for '{query}' ({len(data.get('hits', []))} results)"
    seed = int(hashlib.md5((seed_text + query).encode()).hexdigest(), 16)
    cid, curl = cands[seed % min(len(cands), 12)]  # stay among the most popular dozen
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
