"""Word-level narration alignment (faster-whisper tiny.en, CPU, free).

Caption highlight + popup timing must match the spoken word, not a guess.
If faster-whisper/model is unavailable, fall back to proportional timing
and say so in the log — never silently pretend alignment happened.
"""
import difflib
import re
import subprocess

_MODEL = None

def _norm(w):
    return re.sub(r"[^a-z0-9]", "", (w or "").lower())

def proportional_times(narration, duration):
    words = (narration or "").split()
    if not words:
        return []
    weights = [len(w) + 2 for w in words]
    total = sum(weights)
    out, cur = [], 0.0
    for w, wt in zip(words, weights):
        d = duration * wt / total
        out.append({"word": w, "start": round(cur, 3), "end": round(cur + d, 3)})
        cur += d
    return out

def map_to_script(script_words, heard):
    """Map ASR word timestamps onto script words (sequence alignment).
    Unmatched script words interpolate between neighbours."""
    a = [_norm(w) for w in script_words]
    b = [_norm(h["word"]) for h in heard]
    out = [None] * len(a)
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                out[i1 + k] = (heard[j1 + k]["start"], heard[j1 + k]["end"])
        elif tag == "replace" and (i2 - i1) == (j2 - j1):
            for k in range(i2 - i1):
                out[i1 + k] = (heard[j1 + k]["start"], heard[j1 + k]["end"])
    # fill gaps by interpolation
    known = [i for i, v in enumerate(out) if v]
    if not known:
        return None
    for i in range(len(out)):
        if out[i]:
            continue
        prev = max([k for k in known if k < i], default=None)
        nxt = min([k for k in known if k > i], default=None)
        if prev is not None and nxt is not None:
            t0, t1 = out[prev][1], out[nxt][0]
            frac = (i - prev) / (nxt - prev)
            s = t0 + (t1 - t0) * frac
            out[i] = (s, s + max((t1 - t0) / (nxt - prev), 0.05))
        elif prev is not None:
            out[i] = (out[prev][1], out[prev][1] + 0.25)
        else:
            out[i] = (max(out[nxt][0] - 0.25, 0), out[nxt][0])
    return [{"word": w, "start": round(s, 3), "end": round(max(e, s + 0.04), 3)}
            for w, (s, e) in zip(script_words, out)]

def _model(log=print):
    global _MODEL
    if _MODEL is None:
        from faster_whisper import WhisperModel
        _MODEL = WhisperModel("tiny.en", device="cpu", compute_type="int8")
    return _MODEL

def align_scene(wav_path, narration, duration, log=print):
    """Word times for one scene's narration WAV. Returns (times, method)."""
    words = (narration or "").split()
    if not words:
        return [], "empty"
    try:
        import numpy as np
        raw = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", str(wav_path),
             "-ar", "16000", "-ac", "1", "-f", "f32le", "-"])
        audio = np.frombuffer(raw, dtype=np.float32)
        segments, _ = _model(log).transcribe(audio, word_timestamps=True,
                                             language="en")
        heard = [{"word": w.word.strip(), "start": w.start, "end": w.end}
                 for seg in segments for w in (seg.words or [])]
        mapped = map_to_script(words, heard) if heard else None
        if mapped:
            return mapped, "faster-whisper tiny.en"
        log("[align] ASR produced no usable words; proportional fallback")
    except Exception as e:
        log(f"[align] faster-whisper unavailable ({e}); proportional fallback")
    return proportional_times(narration, duration), "proportional-fallback"

def align_scenes(wav_paths, scenes, durations, log=print):
    all_times, methods = [], []
    for wav, scene, dur in zip(wav_paths, scenes, durations):
        times, method = align_scene(wav, scene.get("narration", ""), dur, log=log)
        all_times.append(times)
        methods.append(method)
    log(f"[align] word timing methods: {sorted(set(methods))}")
    return all_times
