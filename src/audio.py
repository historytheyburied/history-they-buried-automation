import json, re, subprocess
from pathlib import Path

def synth_bed(dest, seconds):
    """Synthesized ambient documentary bed: low drone + slow minor pad. No copyright."""
    filt = ("[0:a][1:a][2:a]amix=inputs=3:duration=first,"
            "lowpass=f=900,volume=0.16,afade=t=in:d=2,afade=t=out:st={}:d=3[out]").format(max(seconds-3, 1))
    subprocess.run(["ffmpeg","-y","-v","error",
        "-f","lavfi","-i",f"sine=frequency=55:duration={seconds}",
        "-f","lavfi","-i",f"sine=frequency=110:duration={seconds}",
        "-f","lavfi","-i",f"sine=frequency=164.81:duration={seconds}",
        "-filter_complex",filt,"-map","[out]","-ar","24000","-ac","1",str(dest)], check=True)
    return dest

_SFX_FILTERS = {
    # kind: (lavfi source, filter) — synthesized landings, no copyright
    "stamp": ("sine=frequency=58", "volume=0.85,afade=t=out:st=0.05:d=0.5"),
    "pin": ("sine=frequency=1900", "volume=0.32,afade=t=out:st=0.01:d=0.14"),
    "shutter": ("anoisesrc=color=white:amplitude=0.5",
                "highpass=f=2500,volume=0.4,afade=t=out:st=0.02:d=0.12"),
    "whoosh": ("anoisesrc=color=pink:amplitude=0.4",
               "bandpass=f=700:w=900,volume=0.5,afade=t=in:d=0.18,afade=t=out:st=0.3:d=0.4"),
    "typewriter": ("anoisesrc=color=white:amplitude=0.3",
                   "highpass=f=1800,volume=0.3,afade=t=out:st=0.02:d=0.1"),
    "paper": ("anoisesrc=color=white:amplitude=0.16",
              "lowpass=f=3200,volume=0.4,afade=t=in:d=0.05,afade=t=out:st=0.25:d=0.45"),
    "boom": ("sine=frequency=42", "volume=0.9,afade=t=out:st=0.1:d=1.1"),
}

def synth_sfx(dest, kind="wind", seconds=2.0):
    if kind in _SFX_FILTERS:
        src, filt = _SFX_FILTERS[kind]
        dur = min(seconds, 1.4)
        subprocess.run(["ffmpeg","-y","-v","error","-f","lavfi",
            "-i",f"{src}:duration={dur}","-af",filt,
            "-ar","24000","-ac","1",str(dest)], check=True)
        return dest
    src = {"wind":"anoisesrc=color=pink:amplitude=0.25","sea":"anoisesrc=color=brown:amplitude=0.3",
           "drums":"sine=frequency=70","bells":"sine=frequency=880",
           "crowd":"anoisesrc=color=pink:amplitude=0.12",
           "footsteps":"sine=frequency=90"}.get(kind, "anoisesrc=color=pink:amplitude=0.1")
    subprocess.run(["ffmpeg","-y","-v","error","-f","lavfi","-i",f"{src}:duration={seconds}",
        "-af","lowpass=f=1400,volume=0.20,afade=t=in:d=0.4,afade=t=out:st=1.4:d=0.6",
        "-ar","24000","-ac","1",str(dest)], check=True)
    return dest

def measure_loudnorm(path):
    """First-pass loudnorm measurement -> dict or None."""
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-vn",
         "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
         "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"\{\s*\"input_i\".*?\}", r.stderr, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None

def _loudnorm_filter(measured=None):
    base = "loudnorm=I=-14:TP=-1.5:LRA=11"
    if measured:
        try:
            return (base +
                    f":measured_I={float(measured['input_i']):.2f}"
                    f":measured_TP={float(measured['input_tp']):.2f}"
                    f":measured_LRA={float(measured['input_lra']):.2f}"
                    f":measured_thresh={float(measured['input_thresh']):.2f}"
                    f":offset={float(measured.get('target_offset', 0)):.2f}"
                    ":linear=true")
        except (KeyError, TypeError, ValueError):
            pass
    return base

def mix_audio(narration, bed, dest, sfx_events=None, log=print):
    """Duck bed under narration (sidechain), add subtle SFX, then TWO-PASS
    loudnorm mastering to -14 LUFS / -1.5 dBTP. Single-pass loudnorm
    landed at -16.26 LUFS on run 49329841911 (dynamic mode undershoots);
    measured linear second pass hits the target."""
    inputs = ["-i", str(narration), "-i", str(bed)]
    sfx_events = sfx_events or []
    for path, _ in sfx_events:
        inputs += ["-i", str(path)]
    parts = ["[1:a][0:a]sidechaincompress=threshold=0.02:ratio=8:attack=80:release=600[duck]",
             "[0:a][duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[mix]"]
    labels = ["[mix]"]
    for j, (_, at) in enumerate(sfx_events):
        ms = int(at * 1000)
        parts.append(f"[{j+2}:a]adelay={ms}|{ms}[sfx{j}]")
        labels.append(f"[sfx{j}]")
    parts.append("".join(labels) +
                 f"amix=inputs={len(labels)}:duration=first:dropout_transition=0:normalize=0[out]")
    dest = Path(dest)
    premaster = dest.with_name(dest.stem + ".premaster.wav")
    subprocess.run(["ffmpeg","-y","-v","error",*inputs,"-filter_complex",";".join(parts),
                    "-map","[out]","-ar","48000","-ac","2",str(premaster)], check=True)
    measured = measure_loudnorm(premaster)
    if measured:
        log(f"[audio] premaster {measured.get('input_i')} LUFS, "
            f"TP {measured.get('input_tp')} dBTP; applying measured loudnorm")
    else:
        log("[audio] loudnorm measurement failed; single-pass fallback")
    subprocess.run(["ffmpeg","-y","-v","error","-i",str(premaster),
                    "-af",_loudnorm_filter(measured),
                    "-ar","48000","-ac","2",str(dest)], check=True)
    premaster.unlink(missing_ok=True)
    return dest
