"""Render the 6-scene dossier motion sample (destruction parallax, chapter
decode, animated map, timeline, polaroids, board-style finale) with synced
narration + faster-whisper word alignment. Usage: python3 tools/make_motion_sample.py"""
import os, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
for extra in ("/home/hatch/workspace/hf-tmp/pylibs",):
    if Path(extra).exists():
        sys.path.insert(0, extra)
os.environ.setdefault("HF_HOME", "/home/hatch/workspace/hf-tmp/hf")
from gtts import gTTS
from src import align, captions, render

ROOT = Path(__file__).resolve().parent.parent
base = ROOT.parent / "files/test/real-test-1"
work = Path("/tmp/motion-sample3"); work.mkdir(exist_ok=True)
scenes = [
 {"narration":"Around 1200 BC, palace after palace burned across the Eastern Mediterranean. Nobody can prove who lit the fires.",
  "visual_type":"establishing","on_screen_text":"Burning Palaces","animation":"zoom_in","transition":"fade","sfx":"drums"},
 {"narration":"Chapter one. The fires begin in Ugarit, and the old world starts to crack.",
  "visual_type":"chapter","on_screen_text":"The Fires Begin","animation":"zoom_in","transition":"dip","sfx":"drums"},
 {"narration":"From Ugarit to Hattusa, from Mycenae to Egypt, the flames moved across a connected world.",
  "visual_type":"map","on_screen_text":"Eastern Mediterranean","animation":"pan_right","transition":"fade","sfx":"wind",
  "places":["Ugarit","Hattusa","Mycenae","Egypt","Cyprus"]},
 {"narration":"In 1400 BC the palaces stood strong. By 1200 BC they burned. By 1150 BC, an age was gone.",
  "visual_type":"timeline","on_screen_text":"Late Bronze Age","animation":"pan_left","transition":"fade","sfx":"bells",
  "timeline_dates":["1400 BC","1300 BC","1200 BC","1150 BC"]},
 {"narration":"Inside the palace archive, clay tablets recorded grain, gold, and the names of kings.",
  "visual_type":"artefact","on_screen_text":"Palace Archive","animation":"zoom_in","transition":"fade","sfx":"none"},
 {"narration":"Sea Peoples, drought, rebellion, invasion. Every clue points somewhere. None points everywhere. The case stays unsolved.",
  "visual_type":"establishing","on_screen_text":"A Web of Places","animation":"zoom_out","transition":"fade","sfx":"drums"},
]
images = [base/'scenes/scene-14.jpg', base/'scenes/scene-39.jpg', base/'scenes/scene-01.jpg',
          base/'scenes/scene-03.jpg', base/'scenes/scene-03.jpg', base/'scenes/scene-06.jpg']
durations, wavs = [], []
for i, s in enumerate(scenes):
    mp3 = work/f'v{i}.mp3'; gTTS(s['narration'], lang='en').save(str(mp3))
    d = float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(mp3)]))
    dur = round(d + 0.7, 2); durations.append(dur)
    wav = work/f'v{i}.wav'
    subprocess.run(['ffmpeg','-y','-v','error','-i',str(mp3),'-af',f'apad=whole_dur={dur}',
                    '-t',str(dur),'-ar','48000','-ac','2',str(wav)],check=True)
    wavs.append(wav)
lst = work/'list.txt'; lst.write_text(''.join(f"file '{p}'\n" for p in wavs))
subprocess.run(['ffmpeg','-y','-v','error','-f','concat','-safe','0','-i',str(lst),'-c','copy',str(work/'audio.wav')],check=True)
print('durations', durations, 'total', round(sum(durations),1))
word_times = align.align_scenes(wavs, scenes, durations)
cues = captions.scene_cues(scenes, durations)
ass = work/'captions.ass'
ass.write_text(captions.build_ass(cues, scenes, durations, word_times=word_times))
out = ROOT.parent / "files/test/motion-sample.mp4"
t0 = time.time()
render.render_video(images, scenes, durations, work/'audio.wav', ass, out, work/'clips',
                    topic={'title':'Bronze Age Collapse'}, word_times=word_times)
print('render_seconds', round(time.time()-t0,1), 'video_seconds', round(sum(durations),1))
