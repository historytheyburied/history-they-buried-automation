"""Render the 45-60s animation-upgrade sample (2026-12-21).

Real Kokoro am_adam narration via ONNX runtime (no gTTS demo voice),
faster-whisper word alignment, kinetic captions, two-pass loudnorm
mastering to -14 LUFS, master + light 720p preview. No upload.

Env: KOKORO_ONNX_MODEL / KOKORO_ONNX_VOICES point at the model files.
Usage: python3 tools/make_motion_upgrade_sample.py
"""
import os, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
for extra in ("/home/hatch/workspace/hf-tmp/pylibs",):
    if Path(extra).exists():
        sys.path.insert(0, extra)
os.environ.setdefault("HF_HOME", "/home/hatch/workspace/hf-tmp/hf")
os.environ.setdefault(
    "KOKORO_ONNX_MODEL",
    "/home/hatch/workspace/htb-eval/kokoro/kokoro-v1.0.onnx")
os.environ.setdefault(
    "KOKORO_ONNX_VOICES",
    "/home/hatch/workspace/htb-eval/kokoro/voices-v1.0.bin")

from src import align, audio, captions, render, voice

ROOT = Path(__file__).resolve().parent.parent
base = ROOT.parent / "files/test/real-test-1"
work = Path("/home/hatch/workspace/htb-eval/upgrade-sample")
work.mkdir(parents=True, exist_ok=True)

# Factual excerpt only (existing Bronze Age material, no invented numbers).
scenes = [
    {"narration": "For centuries, kings traded grain, gold, and letters "
                  "across this sea. Around 1200 BC, palace after palace "
                  "burned. Nobody can prove who lit the fires.",
     "visual_type": "split", "on_screen_text": "Burning Palaces",
     "split_labels": ["THE FIRES", "THE PALACES"],
     "animation": "zoom_in", "transition": "fade", "sfx": "drums"},
    {"narration": "Chapter one. The fires begin in Ugarit, and the old "
                  "world starts to crack.",
     "visual_type": "chapter", "on_screen_text": "The Fires Begin",
     "animation": "zoom_in", "transition": "dip", "sfx": "drums"},
    {"narration": "From Ugarit to Hattusa, from Mycenae to Egypt, the "
                  "flames moved across a connected world.",
     "visual_type": "route", "on_screen_text": "Eastern Mediterranean",
     "animation": "pan_right", "transition": "fade", "sfx": "wind",
     "places": ["Ugarit", "Hattusa", "Mycenae", "Egypt", "Cyprus"]},
    {"narration": "In 1400 BC the palaces stood strong. By 1200 BC they "
                  "burned. By 1150 BC, an age was gone.",
     "visual_type": "counter", "on_screen_text": "Late Bronze Age",
     "counter": [1400, 1150, "BC"],
     "animation": "pan_left", "transition": "fade", "sfx": "bells"},
    {"narration": "Inside the palace archive, clay tablets recorded "
                  "grain, gold, and the names of kings.",
     "visual_type": "artefact", "on_screen_text": "Palace Archive",
     "animation": "zoom_in", "transition": "fade", "sfx": "none"},
    {"narration": "Sea Peoples, drought, rebellion, invasion. Every clue "
                  "points somewhere. None points everywhere. Historians "
                  "still argue over the cause. The case stays unsolved.",
     "visual_type": "verdict", "on_screen_text": "A Web of Places",
     "stamp_word": "UNSOLVED",
     "animation": "zoom_out", "transition": "fade", "sfx": "drums"},
]
images = [base / "scenes/scene-14.jpg", base / "scenes/scene-39.jpg",
          base / "scenes/scene-01.jpg", base / "scenes/scene-03.jpg",
          base / "scenes/scene-03.jpg", base / "scenes/scene-06.jpg"]
# split: wipe reveals left/final fires (scene-14) over right/initial palaces (scene-39),
# matching narration order: traded for centuries -> palace after palace burned

durations, wavs = [], []
for i, scene in enumerate(scenes):
    raw = work / f"v{i}-raw.wav"
    used = voice.kokoro_onnx_tts(scene["narration"], raw, voice="am_adam")
    print(f"[sample] scene {i} voice={used}")
    spoken = voice.wav_duration(raw)
    dur = round(spoken + 0.55, 2)
    durations.append(dur)
    wav = work / f"v{i}.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(raw),
         "-af", f"apad=whole_dur={dur}", "-t", str(dur),
         "-ar", "48000", "-ac", "2", str(wav)], check=True)
    wavs.append(wav)
print("durations", durations, "total", round(sum(durations), 1))

lst = work / "list.txt"
lst.write_text("".join(f"file '{p}'\n" for p in wavs))
narration = work / "narration.wav"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
                "-i", str(lst), "-c", "copy", str(narration)], check=True)

total = sum(durations)
bed = audio.synth_bed(work / "bed.wav", total)
sfx_events = []
starts, acc = [], 0.0
for d in durations:
    starts.append(acc)
    acc += d
for kind, at in (("boom", 0.3), ("paper", starts[1] + 0.2),
                 ("whoosh", starts[2] + 0.4), ("typewriter", starts[3] + 0.4),
                 ("shutter", starts[4] + 0.5),
                 ("stamp", starts[5] + durations[5] * 0.42)):
    sfx_events.append((audio.synth_sfx(work / f"sfx-{kind}.wav", kind), at))
mixed = audio.mix_audio(narration, bed, work / "audio.wav",
                        sfx_events=sfx_events)
print("[sample] loudness after mastering:",
      audio.measure_loudnorm(mixed))

word_times = align.align_scenes(wavs, scenes, durations)
cues = captions.scene_cues(scenes, durations)
ass = work / "captions.ass"
ass.write_text(captions.build_ass(cues, scenes, durations,
                                  word_times=word_times))

out_dir = ROOT.parent / "files/test"
master = out_dir / "motion-upgrade-sample.mp4"
preview = out_dir / "motion-upgrade-sample-720p.mp4"
t0 = time.time()
render.render_video(images, scenes, durations, mixed, ass, master,
                    work / "clips", topic={"title": "Bronze Age Collapse"},
                    word_times=word_times)
subprocess.run(
    ["ffmpeg", "-y", "-v", "error", "-i", str(master),
     "-vf", "scale=1280:720:flags=lanczos", "-c:v", "libx264",
     "-preset", "veryfast", "-crf", "23", "-maxrate", "4M",
     "-bufsize", "8M", "-c:a", "aac", "-b:a", "128k",
     "-movflags", "+faststart", str(preview)], check=True)
print("render_seconds", round(time.time() - t0, 1))
for p in (master, preview):
    print(p, p.stat().st_size)
