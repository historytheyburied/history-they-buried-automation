import subprocess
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

def mix_audio(narration, bed, dest, sfx_events=None):
    """Duck bed under narration (sidechain), add subtle SFX, loudnorm to -14 LUFS."""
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
                 f"amix=inputs={len(labels)}:duration=first:dropout_transition=0:normalize=0,"
                 "loudnorm=I=-14:TP=-1.5:LRA=11[out]")
    subprocess.run(["ffmpeg","-y","-v","error",*inputs,"-filter_complex",";".join(parts),
                    "-map","[out]","-ar","48000","-ac","2",str(dest)], check=True)
    return dest
