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

def kinetic_phrase(phrase, active_idx):
    """Phrase with the currently spoken word popped (scale + gold), keywords
    kept gold. Word-by-word karaoke-style emphasis."""
    out = []
    for i, w in enumerate(phrase.split()):
        clean = re.sub(r"[^a-z]", "", w.lower())
        if i == active_idx:
            out.append(r"{\c&H00D7FF&\b1\fscx122\fscy122}" + w +
                       r"{\c&HFFFFFF&\b0\fscx100\fscy100}")
        elif clean in KEYWORDS or any(ch.isdigit() for ch in w):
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
Style: Default,IBM Plex Mono,54,&H00FFFFFF,&H0000D7FF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,3,1,2,140,140,58,1
Style: Counter,Special Elite,118,&H0000D7FF,&H0000D7FF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,5,2,8,80,80,70,1
Style: Chapter,Roboto Slab,92,&H00D7F5FF,&H0000D7FF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,4,2,5,160,160,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

_NUMBER_RE = re.compile(r"\b(\d{1,3}(?:,\d{3})+|\d{3,7})\s*(BC|AD|years?|centuries)?\b", re.I)

def extract_counter(narration):
    """(value, suffix) for a big counting number, or None. Years and large
    numbers only, so counters stay meaningful."""
    for m in _NUMBER_RE.finditer(narration or ""):
        value = int(m.group(1).replace(",", ""))
        suffix = (m.group(2) or "").upper()
        if suffix in ("BC", "AD") or value >= 500:
            return value, (" " + suffix if suffix else "")
    return None

def _counter_events(start, narration):
    found = extract_counter(narration)
    if not found:
        return []
    value, suffix = found
    events, steps, dur = [], 12, 1.2
    for k in range(steps + 1):
        frac = k / steps
        eased = 1 - (1 - frac) ** 3
        shown = int(round(value * eased))
        s, e = start + 0.35 + dur * frac, start + 0.35 + dur * (k + 1) / steps
        if k == steps:
            e = start + 3.4
        pop = r"\t(0,140,\fscx112\fscy112)\t(140,300,\fscx100\fscy100)" if k == steps else ""
        events.append(
            f"Dialogue: 2,{_ass_time(s)},{_ass_time(e)},Counter,,0,0,0,,"
            rf"{{\an8\pos(960,64)\fad(60,240){pop}}}{shown:,}{suffix}")
    return events

def _chapter_events(start, dur, title):
    """Kinetic chapter title: words stagger in with scale pop, gold bar feel
    via a growing underline line of block characters is avoided; words only."""
    words = (title or "").split()
    if not words:
        return []
    events = []
    for i in range(len(words)):
        s = start + 0.25 + i * 0.22
        e = start + max(dur - 0.4, 2.2)
        shown = []
        for j, w in enumerate(words):
            if j < i:
                shown.append(w)
            elif j == i:
                shown.append(r"{\c&H00D7FF&\fscx125\fscy125}" + w +
                             r"{\c&H00D7F5FF&\fscx100\fscy100}")
            else:
                shown.append(r"{\alpha&HFF&}" + w + r"{\alpha&H00&}")
        events.append(
            f"Dialogue: 3,{_ass_time(s)},{_ass_time(e)},Chapter,,0,0,0,,"
            rf"{{\an5\pos(960,470)\fad(120,300)}}{' '.join(shown)}")
    return events

def build_ass(cues, scenes=None, durations=None, word_times=None):
    """Kinetic captions: each phrase is re-emitted per spoken word with the
    active word popped. When word_times (aligned ASR timestamps per scene)
    are given, the highlight switches at the exact spoken moment and the
    number counter starts when the year is actually spoken."""
    lines = [ASS_HEADER]
    if scenes and durations and word_times:
        t = 0.0
        for scene, dur, times in zip(scenes, durations, word_times):
            phrases = chunk_phrases(scene["narration"])
            idx = 0
            for phrase in phrases:
                words = phrase.split()
                wt = times[idx:idx + len(words)]; idx += len(words)
                if not words or not wt:
                    continue
                for i, w in enumerate(words):
                    cur = t + wt[i]["start"]
                    nxt = t + (wt[i + 1]["start"] if i + 1 < len(wt)
                               else min(wt[i]["end"] + 0.25, dur))
                    if nxt <= cur:
                        nxt = cur + 0.08
                    text = kinetic_phrase(phrase, i).replace("\n", " ")
                    entry = (r"\move(960,1046,960,1018,0,170)\fad(70,60)"
                             r"\t(0,130,\fscx104\fscy104)\t(130,260,\fscx100\fscy100)"
                             if i == 0 else r"\pos(960,1018)")
                    lines.append(
                        f"Dialogue: 0,{_ass_time(cur)},{_ass_time(nxt)},Default,,0,0,0,,"
                        rf"{{\an2{entry}}}{text}")
            # counter starts at the spoken year/number, not scene start
            found = (extract_counter(scene.get("narration", ""))
                     if scene.get("visual_type") not in ("timeline", "map", "chapter", "counter", "route")
                     else None)
            if found:
                needle = str(found[0])
                hit = next((w for w in times
                            if needle in w["word"].replace(",", "")), None)
                lines += _counter_events(t + (hit["start"] if hit else 0),
                                         scene.get("narration", ""))
            t += dur
        return "\n".join(lines) + "\n"
    for start, end, phrase in cues:
        words = phrase.split()
        if not words:
            continue
        weights = [len(w) + 2 for w in words]
        total = sum(weights)
        cur = start
        for i, w in enumerate(words):
            d = (end - start) * weights[i] / total
            nxt = end if i == len(words) - 1 else cur + d
            text = kinetic_phrase(phrase, i).replace("\n", " ")
            entry = (r"\move(960,1046,960,1018,0,170)\fad(70,60)"
                     r"\t(0,130,\fscx104\fscy104)\t(130,260,\fscx100\fscy100)"
                     if i == 0 else r"\pos(960,1018)")
            lines.append(
                f"Dialogue: 0,{_ass_time(cur)},{_ass_time(nxt)},Default,,0,0,0,,"
                rf"{{\an2{entry}}}{text}")
            cur = nxt
    if scenes and durations:
        t = 0.0
        for scene, dur in zip(scenes, durations):
            if scene.get("visual_type") not in ("timeline", "map", "chapter", "counter", "route"):
                lines += _counter_events(t, scene.get("narration", ""))
            # chapter title decode is rendered by the dossier module clip;
            # ASS chapter events would duplicate it
            t += dur
    return "\n".join(lines) + "\n"

def build_srt(cues):
    out = []
    for i, (start, end, phrase) in enumerate(cues, 1):
        out.append(f"{i}\n{_srt_time(start)} --> {_srt_time(end)}\n{phrase}\n")
    return "\n".join(out)
