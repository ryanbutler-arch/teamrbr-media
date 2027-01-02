"""Build a voiced Reel (or a Story) from a job file. Runs on GitHub Actions.

Job JSON (jobs/<name>.json):
{
  "out": "media/2026-10-23/reel.mp4",
  "type": "reel",                 # or "story" (out should end .jpg)
  "voice": "storyteller",         # optional: storyteller (default) | host | presenter (scripts/voice.py)
  "pace": 1.0,                    # optional: 0.95 calmer, 1.05 livelier
  "slides": [
    {"kicker": "Buyer tip", "headline": "Viewing a house this weekend?",
     "body": "3 things most buyers forget to check.",
     "say": "Viewing a house this weekend? Here are three things most buyers forget to check."}
  ]
}
Each slide stays on screen for as long as its voiceover lasts (min 2.5 s).
A slide may add "video": "<search words>" for real moving footage behind the text
(scripts/video_bg.py, Pixabay, needs the PIXABAY_KEY secret); its photo "bg" is the fallback.
"""
import asyncio, json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
import make_post  # noqa: E402

def dur(path):
    import shutil, re
    if shutil.which("ffprobe"):
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "csv=p=0", path], capture_output=True, text=True, check=True)
        return float(out.stdout.strip())
    # no ffprobe (pip static ffmpeg): read "Duration: HH:MM:SS.xx" from ffmpeg's banner
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    h, m, sec = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err).groups()
    return int(h) * 3600 + int(m) * 60 + float(sec)

async def _edge(text, voice, path):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate="+5%").save(path)

def tts(text, voice, path, pace=1.0):
    """Natural voice from scripts/voice.py. Returns the voice used.
    Only if that fails twice: Google's basic voice, so a planned post is never missed."""
    import voice as natural
    if voice in natural.PRESETS:
        for attempt in (1, 2):
            try:
                natural.speak(text, path, voice, pace)
                print("voice: natural", voice, flush=True)
                return "natural"
            except Exception as e:
                print(f"natural voice failed (attempt {attempt}):", repr(e), flush=True)
        print("VOICE FALLBACK: basic Google voice used", flush=True)
    basic_tts(text, voice, path)
    return "basic"

def basic_tts(text, voice, path):
    """Old Google voice; "edge:<name>" tries Microsoft first (blocked on GitHub runners)."""
    if not str(voice).startswith("edge:"):
        from gtts import gTTS
        gTTS(text, lang="en", tld="co.za").save(path); return
    voice = voice[5:]
    try:
        asyncio.run(asyncio.wait_for(_edge(text, voice, path), 45))
        if os.path.getsize(path) > 1000:
            print("voice: edge", voice, flush=True); return
    except Exception as e:
        print("edge-tts failed:", repr(e), flush=True)
    from gtts import gTTS
    gTTS(text, lang="en", tld="co.za").save(path)
    print("voice: gtts en-ZA", flush=True)

def build(job_path):
    job = json.load(open(job_path))
    make_post.check_wording(job)
    out = job["out"]
    os.makedirs(os.path.dirname(out.rstrip('/')) or '.', exist_ok=True)
    tmp = tempfile.mkdtemp()
    pngs, layers = asyncio.run(make_post.render(job, tmp, layers=True))
    if job.get("type") == "carousel":
        from PIL import Image
        os.makedirs(out, exist_ok=True)
        for i, png in enumerate(pngs, 1):
            Image.open(png).convert("RGB").save(os.path.join(out, f"slide-{i}.jpg"), quality=90)
        return out
    if job.get("type") == "story":
        from PIL import Image
        Image.open(pngs[0]).convert("RGB").save(out, quality=90)
        return out
    voice = job.get("voice", "storyteller")
    segs, used_clips = [], []
    for i, (png, s, (ov, bg)) in enumerate(zip(pngs, job["slides"], layers)):
        say = s.get("say") or " ".join(x for x in (s.get("headline"), s.get("body")) if x)
        mp3 = os.path.join(tmp, f"v{i}.mp3")
        used = tts(say, voice, mp3, job.get("pace", 1.0))
        tempo = 1.0 if used == "natural" else float(job.get("tempo", 1.2))
        lead = float(s.get("lead_silence", 0) or 0)  # hook-first: footage + on-screen hook, voice starts after `lead` s
        if lead > 0:
            mp3b = os.path.join(tmp, f"v{i}b.mp3")
            ms = int(lead * tempo * 1000)  # atempo later speeds the silence up too
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-af", f"adelay={ms}|{ms}", mp3b], check=True)
            mp3 = mp3b
        d = max(2.2, dur(mp3) / tempo + 0.3)
        seg = os.path.join(tmp, f"s{i}.mp4")
        enc = ["-af", f"atempo={tempo},apad", "-t", f"{d:.2f}", "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", seg]
        clip = None
        if bg and s.get("video"):  # real moving footage behind the text, photo as fallback
            import video_bg
            seedt = json.dumps(job["slides"])[:300] + str(i)
            if s["video"].startswith("lib:"):
                clip, info = video_bg.from_library(s["video"][4:], seedt, tmp, used_clips)
            else:
                clip, info = video_bg.fetch(s["video"], seedt, tmp, used_clips)
            print(f"slide {i} video '{s['video']}':", info if clip is None else f"pixabay clip {info}", flush=True)
            if clip:
                used_clips.append(info)
        if clip:
            fc = video_bg.filter_for(d) + ";[b][1]overlay=0:0,format=yuv420p[v]"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", clip, "-loop", "1", "-i", ov,
                            "-i", mp3, "-filter_complex", fc, "-map", "[v]", "-map", "2:a"] + enc, check=True)
        elif bg:  # slow push-in on the photo, text layer fixed on top
            n = int(d * 30) + 2
            zin = i % 2 == 0
            z = f"1+0.08*on/{n}" if zin else f"1.08-0.08*on/{n}"
            fc = (f"[0]scale=2160:3840,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s=1080x1920:fps=30[b];"
                  f"[b][1]overlay=0:0,format=yuv420p[v]")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", bg, "-loop", "1", "-i", ov, "-i", mp3,
                            "-filter_complex", fc, "-map", "[v]", "-map", "2:a"] + enc, check=True)
        else:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", png, "-i", mp3] + enc, check=True)
        segs.append(seg)
    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("".join(f"file '{s}'\n" for s in segs))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c", "copy", "-movflags", "+faststart", out], check=True)
    return out

if __name__ == "__main__":
    for p in sys.argv[1:]:
        t = json.load(open(p)).get("type")
        if t == "ai_backgrounds":
            import ai_bg
            print("built", ai_bg.build(p))
        elif t == "backgrounds":
            import fetch_bg
            print("built", fetch_bg.build(p))
        elif t == "video_scout":
            import video_bg
            print("built", video_bg.scout(p))
        elif t == "storytelling":
            import story_reel
            print("built", story_reel.build(p))
        elif t == "clip":
            import clip_job
            print("built", clip_job.build(p))
        else:
            print("built", build(p))
