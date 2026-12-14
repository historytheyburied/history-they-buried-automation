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

def run_qc(path, work_dir, mock=False, log=print, scene_images=None,
           scenes=None, durations=None):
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
    # Motion QC: frames 0.5s apart must differ (slideshow detection) +
    # dossier QA: visual change <=5s, popup at least every ~8s.
    if scenes and durations:
        from . import motion as _motion
        starts, t = [], 0.0
        for d in durations:
            starts.append(t); t += d
        sample_times = [st + d * 0.45 for st, d in zip(starts, durations)
                        if d > 2.0][:14]
        score, per_scene = _motion.frame_diff_score(path, sample_times, log)
        report["motion_score"] = score
        report["motion_per_scene"] = per_scene
        plans = [_motion.beat_plan(sc, d, i)
                 for i, (sc, d) in enumerate(zip(scenes, durations))]
        gaps = []
        for beats in plans:
            for beat in beats:
                gaps.append(beat["end"] - beat["start"])
            # beat length is the visual-change interval by construction
        # Count what actually renders: corner popups on parallax scenes +
        # module-internal evidence events (pins/cards/tags) on module
        # scenes, where corner popups are suppressed.
        corner = module_ev = 0
        for i, (sc, d) in enumerate(zip(scenes, durations)):
            c, m = _motion.popup_events(sc, d, i)
            corner += c; module_ev += m
        report["visual_change_max_s"] = round(max(gaps), 2) if gaps else None
        report["corner_popup_count"] = corner
        report["module_evidence_count"] = module_ev
        report["popup_count"] = corner + module_ev
        report["popups_per_minute"] = round(
            report["popup_count"] / max(duration / 60, 0.01), 2)
        report["modules_used"] = sorted({b["module"] for beats in plans
                                         for b in beats})
        if score is None:
            if not mock:
                errors.append("motion score could not be measured")
        elif score < 1.1:
            (errors if not mock else report.setdefault("warnings", [])).append(
                f"motion too low (slideshow?): score {score} < 1.1")
        if report["visual_change_max_s"] and report["visual_change_max_s"] > 5.5:
            errors.append(
                f"visual change gap {report['visual_change_max_s']}s > 5.5s")
        if duration > 120 and report["popups_per_minute"] < 6:
            (errors if not mock else report.setdefault("warnings", [])).append(
                f"popup frequency low: {report['popups_per_minute']}/min < 6")
    report["errors"] = errors
    report["passed"] = not errors
    log(f"[qc] {'PASS' if report['passed'] else 'FAIL'} {report}")
    return report

def whisper_verify(audio_path, script_text, log=print):
    """Optional faster-whisper transcript check. NEVER raises.

    Root cause of 'open() got an unexpected keyword argument
    metadata_errors': faster-whisper 1.2.1 passes metadata_errors to
    PyAV av.open(), removed in PyAV 19 (requirements pin av<19). Passing
    a file path triggers that decode path, so decode with ffmpeg and
    hand faster-whisper raw samples instead -- immune to the clash.
    Any failure is a skipped check, reported honestly, never masking QC.
    """
    def _log(msg):
        try:
            log(msg)
        except Exception:
            pass
    try:
        import numpy as np
        raw = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", str(audio_path),
             "-ar", "16000", "-ac", "1", "-f", "f32le", "-"],
            timeout=300)
        audio = np.frombuffer(raw, dtype=np.float32)
        from faster_whisper import WhisperModel
        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(audio, language="en")
        heard = " ".join(seg.text for seg in segments).lower()
        words = [w for w in re.findall(r"[a-z]+", (script_text or "").lower())
                 if len(w) > 3]
        hit = sum(1 for w in words if w in heard)
        ratio = hit / max(len(words), 1)
    except Exception as e:  # noqa: BLE001 - optional check, never fatal
        _log(f"[qc] transcript verification skipped: {e}")
        return {"skipped": True, "error": str(e)[:300]}
    _log(f"[qc] transcript word match ratio: {ratio:.2f}")
    return {"skipped": False, "match_ratio": ratio}
