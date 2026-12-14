import json, re, subprocess
from pathlib import Path

def probe(path):
    r = subprocess.run(["ffprobe","-v","error","-show_format","-show_streams",
                        "-of","json",str(path)], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)

def _detect(path, vf=None, af=None):
    cmd = ["ffmpeg","-hide_banner","-i",str(path)]
    if vf: cmd += ["-vf", vf, "-an"]
    if af: cmd += ["-af", af, "-vn"]
    cmd += ["-f","null","-"]
    return subprocess.run(cmd, capture_output=True, text=True).stderr

def contact_sheet(path, dest, frames=12):
    subprocess.run(["ffmpeg","-y","-v","error","-i",str(path),
                    "-vf",f"fps=1/8,scale=480:270,tile=4x3", "-frames:v","1",str(dest)],
                   check=False)
    return dest if Path(dest).exists() else None

def run_qc(path, work_dir, mock=False, log=print, scene_images=None):
    info = probe(path)
    v = next((s for s in info["streams"] if s["codec_type"]=="video"), {})
    a = next((s for s in info["streams"] if s["codec_type"]=="audio"), {})
    duration = float(info["format"]["duration"])
    fps = eval(v.get("avg_frame_rate","0/1")) if "/" in str(v.get("avg_frame_rate")) else 0
    black = _detect(path, vf="blackdetect=d=1.2:pix_th=0.10")
    freeze = _detect(path, vf="freezedetect=n=0.003:d=4")
    silence = _detect(path, af="silencedetect=noise=-42dB:d=2.5")
    loud = _detect(path, af="loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json")
    m = re.search(r'"input_i"\s*:\s*"(-?[\d.]+)"', loud)
    sheet = contact_sheet(path, Path(work_dir)/"contact-sheet.jpg")
    report = {
        "file": str(path), "duration_s": round(duration,2),
        "width": v.get("width"), "height": v.get("height"), "fps": round(fps,2),
        "video_codec": v.get("codec_name"), "audio_codec": a.get("codec_name"),
        "size_bytes": int(info["format"]["size"]),
        "black_segments": black.count("black_start"),
        "freeze_segments": freeze.count("freeze_start"),
        "long_silences": silence.count("silence_start"),
        "integrated_lufs": float(m.group(1)) if m else None,
        "contact_sheet": str(sheet) if sheet else None,
        "mock": mock,
    }
    errors = []
    if (v.get("width"), v.get("height")) != (1920, 1080):
        errors.append(f"resolution {v.get('width')}x{v.get('height')} != 1920x1080")
    if not a:
        errors.append("no audio stream")
    if duration < 20:
        errors.append(f"duration too short: {duration:.1f}s")
    if report["black_segments"] > 2:
        errors.append(f"too many black segments: {report['black_segments']}")
    if report["long_silences"] > 3 and not mock:
        errors.append(f"too many long silences: {report['long_silences']}")
    lufs = report["integrated_lufs"]
    if lufs is None:
        if not mock:
            errors.append("loudness could not be measured")
    elif not (-15.5 <= lufs <= -12.5):
        # Target -14 LUFS (YouTube normalisation point).
        (errors if not mock else report.setdefault("warnings", [])).append(
            f"loudness {lufs} LUFS outside -15.5..-12.5 (target -14)")
    if scene_images:
        from .visuals import consecutive_duplicates
        dups = consecutive_duplicates(scene_images)
        report["consecutive_duplicate_scenes"] = dups
        if dups:
            errors.append(f"consecutive duplicate visuals at scenes {dups}")
    report["errors"] = errors
    report["passed"] = not errors
    log(f"[qc] {'PASS' if report['passed'] else 'FAIL'} {report}")
    return report

def whisper_verify(audio_path, script_text, log=print):
    """Optional faster-whisper transcript check. Graceful skip if not installed."""
    try:
        from faster_whisper import WhisperModel
    except Exception:
        log("[qc] faster-whisper not installed; skipping transcript verification")
        return {"skipped": True}
    model = WhisperModel("base", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(audio_path), language="en")
    heard = " ".join(s.text for s in segments).lower()
    words = [w for w in re.findall(r"[a-z]+", script_text.lower()) if len(w) > 3]
    hit = sum(1 for w in words if w in heard)
    ratio = hit / max(len(words), 1)
    log(f"[qc] transcript word match ratio: {ratio:.2f}")
    return {"skipped": False, "match_ratio": ratio}
