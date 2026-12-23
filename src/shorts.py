"""Shorts funnel (owner-approved 2026-12-24): 1-2 vertical Shorts
cut from the long documentary's hook segments, SEO metadata linking
back to the long video. Generation + metadata always run; auto-upload
is config-gated (shorts.auto_upload, default off) because 2 long
uploads + 4 Shorts/day would approach the 10,000-unit API quota.
100% free: ffmpeg only.
"""
import json
import re
import subprocess
from pathlib import Path

from . import seo

_HOOK_WORDS = re.compile(
    r"\b(diamond|gold|treasure|vanished|disappeared|secret|mystery|"
    r"buried|swallowed|nobody|never|million|richest|ghost)\b", re.I)


def plan_shorts(pkg, durations, count=2):
    """Pick hook segments: scene 0 (the hook) + the most curiosity-
    dense later scene, each expanded to 30-50s of narration."""
    scenes = pkg.get("scenes") or []
    starts, t = [], 0.0
    for d in durations:
        starts.append(t)
        t += d
    total = t
    scored = []
    for i, s in enumerate(scenes):
        text = s.get("narration", "")
        score = len(_HOOK_WORDS.findall(text)) * 2
        score += len(re.findall(r"\d", text))
        if i == 0:
            score += 100  # the hook always ships
        scored.append((score, i))
    picks = []
    for _score, i in sorted(scored, reverse=True):
        start = starts[i]
        if any(abs(start - p["start"]) < 45 for p in picks):
            continue
        end = min(start + 42, total)
        if end - start < 25:
            start = max(0.0, end - 42)
        picks.append({"scene": i, "start": round(start, 2),
                      "end": round(end, 2),
                      "hook_text": scenes[i].get("on_screen_text")
                      or scenes[i].get("narration", "")[:60]})
        if len(picks) >= count:
            break
    return sorted(picks, key=lambda p: p["start"])


def shorts_metadata(pkg, config, long_video_url="", index=0):
    keyword = seo.primary_keyword(pkg)
    topic = pkg.get("topic") or {}
    region = str(topic.get("region") or "").split(",")[0].strip()
    angles = [f"{keyword}: The Town the Desert Swallowed",
              f"Why Did Everyone Leave {keyword}?"]
    title = angles[index % len(angles)]
    if len(title) + len(" #Shorts") > 60:
        title = title[:60 - len(" #Shorts")].rsplit(" ", 1)[0]
    title += " #Shorts"
    hashtags = ["#Shorts"] + seo.build_hashtags(pkg, config)[:5]
    lines = [f"{keyword} — the full documentary tells the whole story."]
    if long_video_url:
        lines.append(f"Watch the full video: {long_video_url}")
    lines += ["", " ".join(dict.fromkeys(hashtags))]
    tags = [keyword, f"{keyword} shorts", region, "ghost town",
            "history documentary", "history shorts", "forgotten history"]
    return {"title": title, "description": "\n".join(lines),
            "tags": [t for t in dict.fromkeys(tags) if t]}


def make_short(video_path, start, end, hook_text, out_path,
               font_path=None):
    """Vertical 1080x1920: blurred fill background, sharp 16:9 centre,
    big hook text in the top safe zone, loudness normalised."""
    dur = max(5.0, end - start)
    hook = re.sub(r"[^A-Za-z0-9 ?!:'-]", "", str(hook_text or ""))[:48]
    font = font_path or "assets/fonts/Anton-Regular.ttf"
    draw = (f"drawtext=fontfile='{font}':text='{hook}':fontsize=64:"
            "fontcolor=white:borderw=4:bordercolor=black:"
            "x=(w-text_w)/2:y=140")
    vf = ("[0:v]split[a][b];"
          "[a]scale=1080:1920:force_original_aspect_ratio=increase,"
          "crop=1080:1920,boxblur=40:2,eq=brightness=-0.25[bg];"
          "[b]scale=1080:-2[fg];"
          f"[bg][fg]overlay=(W-w)/2:(H-h)/2,{draw}[v]")
    cmd = ["ffmpeg", "-y", "-ss", str(start), "-t", str(dur),
           "-i", str(video_path), "-filter_complex", vf,
           "-map", "[v]", "-map", "0:a?",
           "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20",
           "-r", "30", "-c:a", "aac", "-b:a", "160k",
           "-movflags", "+faststart", str(out_path)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return Path(out_path)


def generate_shorts(video_path, pkg, durations, config, out_dir,
                    long_video_url="", log=print):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    made = []
    for i, plan in enumerate(plan_shorts(pkg, durations)):
        meta = shorts_metadata(pkg, config, long_video_url, i)
        path = out_dir / f"short-{i + 1}.mp4"
        make_short(video_path, plan["start"], plan["end"],
                   plan["hook_text"], path)
        (out_dir / f"short-{i + 1}.json").write_text(
            json.dumps({**meta, **plan}, indent=2, ensure_ascii=False))
        log(f"[shorts] {path.name} {plan['start']}-{plan['end']}s "
            f"title={meta['title']!r}")
        made.append({"path": str(path), **meta, **plan})
    return made
