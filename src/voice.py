import math, os, shutil, struct, subprocess, wave
from pathlib import Path

def wav_duration(path):
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()

def _to_wav(src, dest):
    subprocess.run(["ffmpeg","-y","-v","error","-i",str(src),"-ar","24000","-ac","1",str(dest)],
                   check=True)
    return dest

_KOKORO_PIPE = None
_KOKORO_ONNX_PIPE = None

def kokoro_tts(text, dest, voice="am_adam"):
    global _KOKORO_PIPE
    from kokoro import KPipeline  # optional dep
    import soundfile as sf
    if _KOKORO_PIPE is None:
        _KOKORO_PIPE = KPipeline(lang_code="a")
    pipe = _KOKORO_PIPE
    chunks = [audio for _, _, audio in pipe(text, voice=voice, speed=0.95)]
    import numpy as np
    sf.write(str(dest), np.concatenate(chunks), 24000)
    return f"kokoro:{voice}"

def kokoro_onnx_tts(text, dest, voice="am_adam"):
    """Real Kokoro voice via ONNX runtime (no torch). Model files come
    from KOKORO_ONNX_MODEL / KOKORO_ONNX_VOICES env paths (cache them in
    Actions); raises if unset so the caller falls through honestly."""
    model = os.environ.get("KOKORO_ONNX_MODEL", "")
    voices = os.environ.get("KOKORO_ONNX_VOICES", "")
    if not (model and voices and Path(model).exists() and Path(voices).exists()):
        raise RuntimeError("kokoro-onnx model files not configured")
    global _KOKORO_ONNX_PIPE
    from kokoro_onnx import Kokoro
    import soundfile as sf
    if _KOKORO_ONNX_PIPE is None:
        _KOKORO_ONNX_PIPE = Kokoro(model, voices)
    pipe = _KOKORO_ONNX_PIPE
    if voice not in pipe.get_voices():
        raise RuntimeError(f"kokoro-onnx voice unavailable: {voice}")
    samples, sr = pipe.create(text, voice=voice, speed=0.95, lang="en-us")
    sf.write(str(dest), samples, sr)
    return f"kokoro-onnx:{voice}"

def edge_tts(text, dest, voice="en-US-ChristopherNeural"):
    import asyncio, edge_tts
    mp3 = str(dest) + ".mp3"
    asyncio.run(edge_tts.Communicate(text, voice).save(mp3))
    _to_wav(mp3, dest)
    return f"edge-tts:{voice}"

def gtts_tts(text, dest):
    from gtts import gTTS
    mp3 = str(dest) + ".mp3"
    gTTS(text, lang="en", tld="com").save(mp3)
    _to_wav(mp3, dest)
    return "gtts:en-US"

def espeak_tts(text, dest):
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        raise RuntimeError("espeak not installed")
    subprocess.run([exe, "-v", "en-us", "-s", "150", "-w", str(dest), text], check=True)
    return "espeak-ng:en-us"

def mock_placeholder(text, dest, seconds=None):
    """Spoken-LIKE placeholder for offline mock only: harmonic buzz with syllable
    envelopes and pitch contour. Clearly NOT speech; mock QC relaxes the
    narration-content gate and logs it. Never used outside --mock."""
    words = max(len(text.split()), 8)
    seconds = seconds or max(4.0, words / 2.6)
    sr = 24000; frames = []
    syllables = max(int(words * 1.4), 10)
    per = seconds / syllables
    for s in range(syllables):
        f0 = 105 + 35 * math.sin(s / 3.1)
        for n in range(int(per * sr)):
            t = n / sr
            env = math.sin(math.pi * min(t / per, 1.0)) ** 1.5
            v = env * (0.55*math.sin(2*math.pi*f0*t) + 0.28*math.sin(2*math.pi*f0*2*t)
                       + 0.14*math.sin(2*math.pi*f0*3.01*t))
            frames.append(struct.pack("<h", int(max(-1, min(1, v)) * 12000)))
    with wave.open(str(dest), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b"".join(frames))
    return "MOCK-PLACEHOLDER (not speech)"

def synthesize_scenes(scenes, out_dir, cfg, mock=False, log=print):
    """Per-scene narration WAVs. Returns (paths, durations, voice_used)."""
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    paths, durations, voice_used = [], [], None
    chosen_provider = None
    failed_providers = set()
    for i, scene in enumerate(scenes):
        dest = out_dir / f"voice-{i:02d}.wav"
        text = scene["narration"]
        if mock:
            try:
                voice_used = espeak_tts(text, dest)
            except Exception:
                voice_used = mock_placeholder(text, dest)
                log("[voice] MOCK placeholder narration (espeak unavailable); "
                    "narration-content gate relaxed for mock only")
        else:
            attempts = [("kokoro", lambda: kokoro_tts(text, dest, cfg["voice"]["kokoro_voice"])),
                        ("kokoro-onnx", lambda: kokoro_onnx_tts(text, dest, cfg["voice"]["kokoro_voice"])),
                        ("edge-tts", lambda: edge_tts(text, dest, cfg["voice"]["edge_voice"])),
                        ("gtts", lambda: gtts_tts(text, dest))]
            # Stick to the first provider that worked so one video never
            # mixes voices mid-way; remember failures so a dead provider
            # is not retried (and its model reloaded) on every scene.
            if chosen_provider:
                attempts.sort(key=lambda a: a[0] != chosen_provider)
            last = None
            for name, fn in attempts:
                if name in failed_providers:
                    continue
                try:
                    voice_used = fn()
                    chosen_provider = name
                    break
                except Exception as e:
                    last = e
                    failed_providers.add(name)
                    if chosen_provider == name:
                        chosen_provider = None
                    log(f"[voice] {name} failed ({e}); trying next")
            else:
                raise RuntimeError(f"All TTS providers failed: {last}")
        dur = wav_duration(dest)
        if dur < 0.8:
            raise RuntimeError(f"Scene {i} narration suspiciously short: {dur:.2f}s")
        paths.append(dest); durations.append(dur)
    log(f"[voice] actual voice used: {voice_used}")
    return paths, durations, voice_used

def concat_wavs(paths, dest):
    inputs, filt = [], []
    for i, p in enumerate(paths):
        inputs += ["-i", str(p)]; filt.append(f"[{i}:a]")
    filt.append(f"concat=n={len(paths)}:v=0:a=1[out]")
    subprocess.run(["ffmpeg","-y","-v","error",*inputs,"-filter_complex","".join(filt),
                    "-map","[out]","-ar","24000","-ac","1",str(dest)], check=True)
    return dest


ALLOWED_REAL_VOICES = ("kokoro:", "kokoro-onnx:", "edge-tts:", "gtts:")

def narration_gate(voice_used, durations, scenes, mock=False):
    """Real runs must FAIL without real narration. Placeholder/mock/espeak
    voice, missing audio, or implausibly short narration = hard failure."""
    if mock:
        return True
    v = (voice_used or "").lower()
    if not v or "mock" in v or "placeholder" in v or "espeak" in v:
        raise RuntimeError(f"Narration gate: unacceptable voice for real run: {voice_used!r}")
    if not v.startswith(ALLOWED_REAL_VOICES):
        raise RuntimeError(f"Narration gate: unknown voice provider: {voice_used!r}")
    if not durations or any(d < 0.8 for d in durations):
        raise RuntimeError("Narration gate: missing/short scene narration")
    words = sum(len(s.get("narration", "").split()) for s in scenes)
    total = sum(durations)
    # >205 wpm sustained is not real documentary narration.
    if words and total < words / 3.4:
        raise RuntimeError(
            f"Narration gate: {total:.0f}s for {words} words is implausibly short")
    return True
