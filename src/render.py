import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from .config import font_path

W, H, FPS = 1920, 1080, 30
XFADE = 0.6

def lower_third_png(text, dest):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if text:
        d = ImageDraw.Draw(img)
        # Safe zone: card titles end by y=760, lower-third y=800-880,
        # captions sit below y=950. Nothing overlaps.
        size = 44
        f = ImageFont.truetype(font_path(), size)
        while d.textlength(text, font=f) > W - 260 and size > 28:
            size -= 4
            f = ImageFont.truetype(font_path(), size)
        tw = d.textlength(text, font=f)
        d.rounded_rectangle([64, H-280, 64+tw+56, H-200], 14, fill=(6,6,10,190))
        d.rectangle([64, H-280, 78, H-200], fill=(216,164,72,255))
        d.text((104, H-262), text, font=f, fill=(245,235,214,255))
    img.save(dest)
    return dest

def _zoompan(anim, frames):
    z = "min(zoom+0.0009,1.16)" if anim == "zoom_in" else "if(eq(on,1),1.16,max(zoom-0.0009,1.0))"
    x = {"pan_left": "iw/2-(iw/zoom/2)-on*0.6", "pan_right": "iw/2-(iw/zoom/2)+on*0.6"}.get(
        anim, "iw/2-(iw/zoom/2)")
    return (f"scale=2400:1350,zoompan=z='{z}':x='{x}':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={W}x{H}:fps={FPS}")

def render_video(scene_images, scenes, durations, audio_path, ass_path, dest, work_dir, log=print):
    work = Path(work_dir); work.mkdir(parents=True, exist_ok=True)
    clips = []
    for i, (img, scene, dur) in enumerate(zip(scene_images, scenes, durations)):
        clip = work / f"clip-{i:02d}.mp4"
        overlay = lower_third_png(scene.get("on_screen_text", ""), work / f"lt-{i:02d}.png")
        frames = max(int((dur + XFADE) * FPS), FPS)
        fc = (f"[0:v]{_zoompan(scene.get('animation','zoom_in'), frames)}[bg];"
              f"[bg][1:v]overlay=0:0,format=yuv420p[v]")
        subprocess.run(["ffmpeg","-y","-v","error","-loop","1","-i",str(img),
                        "-loop","1","-i",str(overlay),"-filter_complex",fc,
                        "-map","[v]","-t",str(dur + XFADE),"-r",str(FPS),
                        "-c:v","libx264","-preset","veryfast","-crf","20",str(clip)], check=True)
        clips.append(clip)
        log(f"[render] clip {i} done ({dur:.1f}s)")
    # xfade chain
    inputs = []
    for c in clips:
        inputs += ["-i", str(c)]
    inputs += ["-i", str(audio_path)]
    parts, label, offset = [], "[0:v]", 0.0
    for i in range(1, len(clips)):
        offset += durations[i-1]
        trans = "fadeblack" if scenes[i].get("transition") == "dip" else "fade"
        parts.append(f"{label}[{i}:v]xfade=transition={trans}:duration={XFADE}:offset={offset:.3f}[x{i}]")
        label = f"[x{i}]"
    ass = str(ass_path).replace("\\", "/").replace(":", "\\:")
    parts.append(f"{label}eq=contrast=1.06:saturation=1.12,vignette=PI/5,"
                 f"noise=alls=6:allf=t,ass='{ass}'[vout]")
    total = sum(durations)
    subprocess.run(["ffmpeg","-y","-v","error",*inputs,"-filter_complex",";".join(parts),
                    "-map","[vout]","-map",f"{len(clips)}:a","-t",str(total),
                    "-c:v","libx264","-preset","veryfast","-crf","20","-r",str(FPS),
                    "-c:a","aac","-b:a","192k","-movflags","+faststart",str(dest)], check=True)
    log(f"[render] final video: {dest} ({total:.1f}s)")
    return dest
