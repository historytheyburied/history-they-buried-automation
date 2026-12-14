import re

KEYWORDS = {"empire","king","queen","city","gold","war","death","dead","buried","lost","secret",
            "mystery","ancient","ruins","treasure","army","battle","fall","fell","vanished","curse",
            "tomb","temple","volcano","plague","legend","historians","evidence","century","years"}

def chunk_phrases(text, max_words=7):
    words = text.split()
    phrases, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or w.endswith((".", "!", "?", ";", ":")):
            phrases.append(" ".join(cur)); cur = []
    if cur:
        phrases.append(" ".join(cur))
    return phrases

def scene_cues(scenes, durations):
    """[(start, end, phrase)] splitting each scene's time across its phrases by word count."""
    cues, t = [], 0.0
    for scene, dur in zip(scenes, durations):
        phrases = chunk_phrases(scene["narration"])
        total = sum(len(p.split()) for p in phrases) or 1
        cur = t
        for p in phrases:
            d = dur * len(p.split()) / total
            cues.append((cur, cur + d, p)); cur += d
        t += dur
    return cues

def _ass_time(s):
    cs = int(round((s - int(s)) * 100)); s = int(s)
    return f"{s//3600}:{s%3600//60:02d}:{s%60:02d}.{cs:02d}"

def _srt_time(s):
    ms = int(round((s - int(s)) * 1000)); s = int(s)
    return f"{s//3600:02d}:{s%3600//60:02d}:{s%60:02d},{ms:03d}"

def highlight_ass(phrase):
    out = []
    for w in phrase.split():
        clean = re.sub(r"[^a-z]", "", w.lower())
        if clean in KEYWORDS or any(ch.isdigit() for ch in w):
            out.append(r"{\c&H00D7FF&\b1}" + w + r"{\c&HFFFFFF&\b0}")
        else:
            out.append(w)
    return " ".join(out)

ASS_HEADER = """[Script Info]
Title: History They Buried captions
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,54,&H00FFFFFF,&H0000D7FF,&H00000000,&H96000000,0,0,0,0,100,100,0,0,1,3,1,2,140,140,64,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

def build_ass(cues):
    lines = [ASS_HEADER]
    for start, end, phrase in cues:
        text = highlight_ass(phrase).replace("\n", " ")
        lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{{\\fad(90,90)}}{text}")
    return "\n".join(lines) + "\n"

def build_srt(cues):
    out = []
    for i, (start, end, phrase) in enumerate(cues, 1):
        out.append(f"{i}\n{_srt_time(start)} --> {_srt_time(end)}\n{phrase}\n")
    return "\n".join(out)
