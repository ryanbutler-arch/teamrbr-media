"""Storytelling Reel (Ryan's house style, 2 January 2027). Job "type": "storytelling".

{"out": "media/2027-01-05/reel.mp4", "type": "storytelling",
 "series": "The Landlord Files · Ep. 7",      top left, red line under it
 "place": "Blanco, George",                   under the series
 "scenes": [
  {"photo": "st-marks", "hook": ["See this little", "stone church?"],     1st scene: a real George photo (brand/places/stories.json)
   "say": "See this little stone church? It's been here since eighteen fifty.",
   "cap": "See this little stone church?|It's been here since 1850."},
  {"video": "lib:water", "bg": "tag:bathroom", "title": "Read the meter.", "say": "...", "cap": "...|..."},
  {"video": "lib:sunset", "bg": "tag:dusk", "title": "Get the checklist", "cta": "Comment LANDLORD", "next": "Next episode: ...", "say": "...", "cap": "..."}]}

A scene may use {"clip": "<key under clips in stories.json>", "start": <seconds>} instead of a photo: Ryan's own footage.
"say" is read aloud (numbers as words); "cap" is the same words as captions, | between cards.
Scenes with "video"/"bg" are stock or AI pictures and are labelled "Illustrative image" automatically.
Ryan's photo (brand/ryan-photo.jpg) sits top right throughout. It is never altered or animated.
"""
import json, os, re, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_post, video_bg, voice  # noqa: E402

REPO = make_post.REPO
W, H, X, SR = 1080, 1920, 0.4, 24000
RED, CH = (180, 1, 1), (43, 43, 43)
B = lambda *p: os.path.join(REPO, "brand", *p)


def font(size, weight=700):
    f = ImageFont.truetype(B("Montserrat.ttf"), size); f.set_variation_by_axes([weight]); return f


def fit(d, text, size, width, weight=800):
    while d.textlength(text, font=font(size, weight)) > width and size > 20:
        size -= 2
    return font(size, weight)


def wrap(d, text, f, width=940):
    lines, cur = [], ""
    for w in text.split():
        n = (cur + " " + w).strip()
        if cur and d.textlength(n, font=f) > width:
            lines.append(cur); cur = w
        else:
            cur = n
    return lines + [cur]


def ff(*a):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, a)], check=True)


def norm(s):
    return re.sub(r"[^a-z]", "", re.sub(r"\d[\d ]*", "", s.lower()))


def validate(job):
    make_post.check_wording(job)
    sc = job["scenes"]
    if not 2 <= len(sc) <= 6: sys.exit("needs 3 to 5 scenes for a Reel, 2 for a Story")
    if not ("photo" in sc[0] or "clip" in sc[0]) or "hook" not in sc[0]: sys.exit("scene 1 must be an area story: a real George photo and a hook")
    if "cta" not in sc[-1]: sys.exit("last scene needs a cta")
    for i, s in enumerate(sc):
        if not s.get("say") or not s.get("cap"): sys.exit(f"scene {i+1} needs say and cap")
        if any(len(c) > 62 for c in s["cap"].split("|")): sys.exit(f"scene {i+1}: caption card over 62 characters, split it with |")


def narrate(scenes, tmp):
    """Voice for every scene, caption times, and a quiet original music bed. Returns (timing, total, mixed audio)."""
    k = voice._load(); style = k.get_voice_style("bm_fable")
    buf, t, out = [np.zeros(int(.35 * SR))], .35, []
    for i, s in enumerate(scenes):
        a, _ = k.create(voice.phonemes(s["say"], "en-gb"), voice=style, speed=1.03, lang="en-gb", is_phonemes=True)
        idx = np.where(np.abs(a) > .01)[0]; a = a[max(0, idx[0] - 600):idx[-1] + 1800]
        print("voice: natural storyteller", flush=True)
        d, parts, x, caps, t0 = len(a) / SR, [p.strip() for p in s["cap"].split("|")], t, [], t
        n = [len(p) + 4 for p in parts]
        for p, m in zip(parts, n):
            caps.append((x, x + d * m / sum(n), p)); x += d * m / sum(n)
        g = int(.4 * SR); buf += [a, np.zeros(g)]; t += d + g / SR
        out.append({"t0": t0 if i else 0, "t1": t, "caps": caps})
    buf.append(np.zeros(int(1.6 * SR))); t += 1.6; out[-1]["t1"] = t
    import soundfile as sf
    v, m, mix = (os.path.join(tmp, f) for f in ("v.wav", "m.wav", "mix.m4a"))
    sf.write(v, np.concatenate(buf), SR)
    N = int(t * 44100); T = np.arange(N) / 44100; mu = np.zeros(N); L = 5.0
    ch = [[110, 164.81, 220, 261.63], [87.31, 130.81, 174.61, 220], [130.81, 196, 261.63, 329.63], [98, 146.83, 196, 246.94]]
    for i in range(int(t / L) + 2):
        c = ch[i % 4]; env = np.clip((T - i * L + 1.2) / 2.4, 0, 1) * np.clip(((i + 1) * L + 1.2 - T) / 2.4, 0, 1)
        if env.max() == 0: continue
        for f in c:
            for de in (-.25, .25):
                mu += env * .035 * (np.sin(2 * np.pi * (f + de) * T) + .25 * np.sin(4 * np.pi * (f + de) * T))
        for j, f in enumerate([c[2] * 2, c[3] * 2, c[1] * 2, c[3] * 2]):
            b = int((i * L + j * 1.25) * 44100)
            if b < N:
                x = T[:min(N - b, 88200)]; mu[b:b + len(x)] += .045 * np.sin(2 * np.pi * f * x) * np.exp(-2.6 * x) * np.minimum(x / .01, 1)
    mu *= np.clip(T, 0, 1) * np.clip((t - T) / 1.5, 0, 1); sf.write(m, mu, 44100)
    ff("-i", v, "-i", m, "-filter_complex",
       "[0]aresample=44100,highpass=f=75,equalizer=f=220:t=q:w=1:g=1.2,equalizer=f=3500:t=q:w=1:g=2,"
       "acompressor=threshold=-20dB:ratio=2.5:attack=8:release=120:makeup=2[v];[1]volume=0.55[m];"
       "[v][m]amix=inputs=2:duration=longest:dropout_transition=1000,volume=2,loudnorm=I=-15:TP=-1.5:LRA=8,aresample=44100,aformat=channel_layouts=stereo[o]",
       "-map", "[o]", "-c:a", "aac", "-b:a", "160k", mix)
    return out, t, mix


def chrome(job, path):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 20], fill=RED); d.rectangle([0, 1750, W, H], fill="white")
    top = job.get("series") or "Street by Street"
    d.text((60, 118), top.upper(), font=fit(d, top.upper(), 34, 690), fill="white")
    d.rectangle([60, 170, 150, 177], fill=RED); d.text((60, 192), job.get("place", "George"), font=font(32, 600), fill="white")
    d.text((60, 1778), "Ryan Butler", font=font(40, 800), fill=CH); d.text((60, 1830), "Team RBR  |  083 281 7918", font=font(30, 500), fill=CH)
    l = Image.open(B("kw-eden-logo.png")).convert("RGB"); l = l.resize((330, round(330 * l.height / l.width)), Image.LANCZOS); im.paste(l, (W - 390, 1835 - l.height // 2))
    n, q = 236, 3; cx, cy = W - 60 - n // 2, 110 + n // 2
    b = Image.new("RGBA", (n * q, n * q), (0, 0, 0, 0)); bd = ImageDraw.Draw(b)
    bd.ellipse([0, 0, n * q - 1, n * q - 1], fill="white"); bd.ellipse([12, 12, n * q - 13, n * q - 13], fill=RED)
    i = n * q - 60; mk = Image.new("L", (i, i), 0); ImageDraw.Draw(mk).ellipse([0, 0, i - 1, i - 1], fill=255)
    b.paste(ImageOps.fit(Image.open(B("ryan-photo.jpg")).convert("RGB"), (i, i), Image.LANCZOS), (30, 30), mk); b = b.resize((n, n), Image.LANCZOS)
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(sh).ellipse([cx - n // 2, cy - n // 2 + 8, cx + n // 2, cy + n // 2 + 8], fill=(0, 0, 0, 120))
    sh = sh.filter(ImageFilter.GaussianBlur(12)); sh.alpha_composite(im); sh.alpha_composite(b, (cx - n // 2, cy - n // 2)); sh.save(path)


def shade():
    y = np.arange(H) / H
    a = np.interp(y, [0, .12, .24, .42, .62, .80, 1], [.62, .45, .12, .12, .62, .86, .9])
    o = np.zeros((H, W, 4), np.uint8); o[..., :3] = 16; o[..., 3] = (a * 255).astype(np.uint8)[:, None]
    return Image.fromarray(o, "RGBA")


def layers(s, tm, tmp, i, credit):
    """Transparent PNGs: [(path, start, end)] in scene time. The first is always on."""
    t0 = tm["t0"]; im = shade(); d = ImageDraw.Draw(im); T = lambda x, y, t, f, c="white": d.text((x, y), t, font=f, fill=c, anchor="lm")
    if s.get("hook"):
        f = min((fit(d, l, 104, 960) for l in s["hook"]), key=lambda q: q.size); y = 1330 - 112 * (len(s["hook"]) - 1)
        for l in s["hook"]: T(60, y, l, f); y += 112
    elif s.get("title"):
        f = fit(d, s["title"], 92, 1e9); L = wrap(d, s["title"], f, 960); y = (1180 if s.get("cta") else 1340) - 100 * (len(L) - 1)
        for l in L: T(60, y, l, f); y += 100
    if s.get("cta"):
        f = fit(d, s["cta"], 64, 820); w = d.textlength(s["cta"], font=f); d.rounded_rectangle([60, 1255, 60 + w + 90, 1385], 20, fill=RED); T(105, 1320, s["cta"], f)
        if s.get("next"): T(60, 1640, s["next"], fit(d, s["next"], 36, 960, 600), (235, 230, 226))
    T(60, 1708, credit, font(26, 500), (225, 220, 215))
    p = os.path.join(tmp, f"o{i}.png"); im.save(p); out = [(p, 0, 1e6)]
    for n, (a, b, c) in enumerate(tm["caps"]):
        if n == 0 and s.get("hook") and norm(c) == norm(" ".join(s["hook"])): continue  # the hook is already on screen
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im); f = font(58, 800)
        for m, l in enumerate(wrap(d, c, f)): d.text((60, 1470 + 72 * m), l, font=f, fill="white", anchor="lm")
        p = os.path.join(tmp, f"o{i}-{n}.png"); im.save(p); last = n == len(tm["caps"]) - 1
        out.append((p, 0 if n == 0 and i == 0 else a - t0, (tm["t1"] - t0 + X) if last else b - t0))
    return out


def place_clip(ph, d, path):
    """Real photo: top 1300 px sharp, melting into its own dark blur, slow sideways pan, no zoom."""
    im = Image.open(B("places", ph["file"])).convert("RGB"); k = max(1300 / im.height, W / im.width)
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS).crop((0, 0, round(im.width * k), 1300))
    b = np.array(ImageOps.fit(im, (W // 8, H // 8)).filter(ImageFilter.GaussianBlur(12)).resize((W, H), Image.BICUBIC)).astype(np.float32) * .45
    m = np.clip((1300 - np.arange(1300)) / 330, 0, 1)[:, None, None].astype(np.float32); n = int(d * 30) + 1; r = im.width - W; x0, x1 = ph["pan"]
    dr = int(ph.get("drop", 0))  # start the photo lower, so detail at its top edge clears the header
    if dr: m *= np.clip(np.arange(1300) / 12, 0, 1)[:, None, None].astype(np.float32)
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "30", "-i", "-",
                          "-c:v", "libx264", "-crf", "14", "-preset", "veryfast", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    for j in range(n):
        x = r * (x0 + (x1 - x0) * j / n)
        f = np.array(im.transform((W, 1300), Image.AFFINE, (1, 0, x, 0, 1, 0), Image.BILINEAR)).astype(np.float32)
        o = b.copy(); o[dr:dr + 1300] = f * m + o[dr:dr + 1300] * (1 - m); p.stdin.write(o.clip(0, 255).astype(np.uint8).tobytes())
    p.stdin.close()
    if p.wait(): sys.exit("place photo failed")


def build(job_path):
    job = json.load(open(job_path)); validate(job); sc = job["scenes"]; out = os.path.join(REPO, job["out"]); os.makedirs(os.path.dirname(out), exist_ok=True)
    bank = json.load(open(B("places", "stories.json"))); photos, clips = bank["photos"], bank.get("clips", {}); tmp = tempfile.mkdtemp()
    tms, total, mix = narrate(sc, tmp); story = tms[0]["t1"]
    print(f"story {story:.1f}s, total {total:.1f}s", flush=True)
    if story > 10.5: sys.exit(f"area story is {story:.1f} s; it must be 10 s or less")
    if total > 36: sys.exit(f"Reel is {total:.1f} s; keep it under 36 s")
    segs, used, usedbg = [], [], set()
    for i, (s, tm) in enumerate(zip(sc, tms)):
        d = tm["t1"] - tm["t0"] + (X if i < len(sc) - 1 else 0); credit = "Illustrative image"; src = None
        if s.get("clip"):  # Ryan's own footage, listed under "clips" in stories.json; sound already removed
            c = clips[s["clip"]]; credit = c["credit"]; inp = ["-ss", str(s.get("start", 0)), "-i", B("places", c["file"])]; base = video_bg.filter_for(d)
            if s.get("start", 0) + d > c["seconds"]: sys.exit(f"scene {i+1}: clip too short for its line")
            print(f"slide {i} own clip {s['clip']}", flush=True)
        elif s.get("photo"):
            ph = photos[s["photo"]]; credit = ph["credit"]; src = os.path.join(tmp, f"p{i}.mp4"); place_clip(ph, d, src); inp = ["-i", src]; base = "[0]null[b]"
            print(f"slide {i} place photo {s['photo']}", flush=True)
        else:
            tag = str(s.get("video", "")); clip, info = (video_bg.from_library(tag[4:], json.dumps(sc)[:300] + str(i), tmp, used) if tag.startswith("lib:") else (None, "no footage tag"))
            print(f"slide {i} video '{tag}':", f"pixabay clip {info}" if clip else info, flush=True)
            if clip:
                used.append(info); inp = ["-stream_loop", "-1", "-i", clip]; base = video_bg.filter_for(d)
            else:
                bg = make_post.pick_bg(s, {"type": "reel", "slides": sc}, i, usedbg)
                if not bg: sys.exit(f"scene {i+1}: no footage and no photo")
                pj = os.path.join(tmp, f"b{i}.png"); make_post.fit_bg(bg, H)[0].save(pj); inp = ["-loop", "1", "-framerate", "30", "-i", pj]; base = "[0]setsar=1[b]"
        fc, prev = base, "b"
        ls = layers(s, tm, tmp, i, credit)
        for n, (p, a, b) in enumerate(ls):
            inp += ["-i", p]; en = "" if n == 0 else f":enable='between(t,{a:.3f},{b - .001:.3f})'"
            fc += f";[{prev}][{n+1}]overlay=0:0{en}[l{n}]"; prev = f"l{n}"
        seg = os.path.join(tmp, f"s{i}.mp4"); ff(*inp, "-filter_complex", fc + f";[{prev}]fps=30,setsar=1,format=yuv420p[v]", "-map", "[v]", "-t", f"{d:.3f}", "-an", "-c:v", "libx264", "-crf", "15", "-preset", "veryfast", seg); segs.append(seg)
    cp = os.path.join(tmp, "chrome.png"); chrome(job, cp); a = []; prev = "b0"
    # crossfades by alpha overlay: the runner's ffmpeg (4.2) has no xfade
    fc = f"[0]tpad=stop_mode=clone:stop_duration={total:.2f},setpts=PTS-STARTPTS[b0];"
    for g in segs: a += ["-i", g]
    for i in range(1, len(segs)):
        fc += (f"[{i}]format=yuva420p,fade=t=in:st=0:d={X}:alpha=1,setpts=PTS-STARTPTS+{tms[i]['t0']:.3f}/TB[f{i}];"
               f"[{prev}][f{i}]overlay=0:0:eof_action=pass[x{i}];"); prev = f"x{i}"
    n = len(segs); part = out + ".part.mp4"
    ff(*a, "-i", cp, "-i", mix, "-filter_complex", fc + f"[{prev}][{n}]overlay=0:0,format=yuv420p[v]", "-map", "[v]", "-map", f"{n+1}:a", "-c:v", "libx264", "-crf", "20",
       "-maxrate", "4500k", "-bufsize", "9000k", "-preset", "medium", "-c:a", "copy", "-t", f"{total:.2f}", "-movflags", "+faststart", part)
    os.replace(part, out); return out


if __name__ == "__main__":
    for j in sys.argv[1:]: print("built", build(j))
