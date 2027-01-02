"""Natural voice-over for the Reels (Kokoro-82M, Apache-2.0 licence; runs on the GitHub runner's CPU).

Presets (job key "voice"):
  "host"          warm, upbeat British-English male, closest to a South African ear
  "storyteller"   DEFAULT (chosen by Ryan, 28 Dec 2026): deeper, expressive British-English male
  "presenter"     energetic American-English male
Optional job key "pace" (default 1.0; 0.95 = calmer, 1.05 = livelier).
Local names and terms are respelled phonetically in SAY_AS so they are pronounced correctly.
"""
import os, re, subprocess, urllib.request, hashlib

MODEL_DIR = os.environ.get("KOKORO_DIR", "/tmp/kokoro")
BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {"kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5", "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"}
PRESETS = {  # voice blend, accent, base speed
    "host": ({"bm_george": 0.65, "am_fenrir": 0.35}, "en-gb", 1.04),
    "storyteller": ({"bm_fable": 1.0}, "en-gb", 1.04),
    "presenter": ({"am_fenrir": 0.6, "am_michael": 0.4}, "en-us", 1.02),
}
# word -> phonemes (IPA), used for both accents
SAY_AS = {
    "geyser": "ɡˈiːzə", "geysers": "ɡˈiːzəz",
    "Pacaltsdorp": "pˈakəltsdˌɔːp", "Denneoord": "dˈɛnəˌʊət", "Loerie": "lˈʊəɹi",
    "Dormehls": "dˈɔːməlz", "braai": "bɹˈaɪ", "WeconnectU": "wiː kənˈɛkt jˈuː",
    "Blanco": "blˈaŋkəʊ", "Outeniqua": "ˌəʊtənˈiːkwə", "Outeniquas": "ˌəʊtənˈiːkwəz", "Fancourt": "fˈankɔːt",
    "Montagu": "mˈɒntəɡjˌuː", "Whitesville": "wˈaɪtsvɪl", "Kaaimans": "kˈaɪmənz", "Desré": "dˈɛzɹeɪ", "VAT": "vˈat",
}
# gentle studio finish: remove rumble, add clarity, even out level, Instagram loudness
MASTER = ("highpass=f=75,equalizer=f=220:t=q:w=1:g=1.2,equalizer=f=3500:t=q:w=1:g=2,"
          "acompressor=threshold=-20dB:ratio=2.5:attack=8:release=120:makeup=2,"
          "loudnorm=I=-15:TP=-1.5:LRA=7,aresample=44100")
_k = None


def _load():
    global _k
    if _k is None:
        os.makedirs(MODEL_DIR, exist_ok=True)
        for f, sha in FILES.items():
            p = os.path.join(MODEL_DIR, f)
            if not (os.path.exists(p) and _sha(p) == sha):
                urllib.request.urlretrieve(BASE + f, p)
                if _sha(p) != sha:
                    os.remove(p)
                    raise RuntimeError(f"voice model {f}: checksum mismatch")
        from kokoro_onnx import Kokoro
        _k = Kokoro(os.path.join(MODEL_DIR, "kokoro-v1.0.onnx"), os.path.join(MODEL_DIR, "voices-v1.0.bin"))
    return _k


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def phonemes(text, lang):
    k = _load()
    pat = re.compile(r"\b(" + "|".join(map(re.escape, SAY_AS)) + r")\b", re.I)
    low = {w.lower(): p for w, p in SAY_AS.items()}
    out = []
    for part in pat.split(text):
        if part.lower() in low:
            out.append(low[part.lower()])
        elif part.strip():
            ph = k.tokenizer.phonemize(part.strip(), lang)
            out.append(ph)
    s = " ".join(out)
    return re.sub(r"\s+([,.!?;:])", r"\1", s)


def speak(text, path, voice="storyteller", pace=1.0):
    """Write a finished voice-over WAV/MP3 to `path`."""
    import soundfile as sf
    k = _load()
    mix, lang, speed = PRESETS.get(voice, PRESETS["storyteller"])
    style = sum(k.get_voice_style(v) * w for v, w in mix.items())
    a, sr = k.create(phonemes(text, lang), voice=style, speed=speed * float(pace), lang=lang, is_phonemes=True)
    raw = path + ".raw.wav"
    sf.write(raw, a, sr)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af", MASTER, path], check=True)
    os.remove(raw)
