"""Advanced-motion renderer: 2.5D parallax + dossier modules + popups.

Per scene: blurred/darkened background layer drifts one way, feather-masked
foreground subject layer drifts/scales the other way (real parallax), particle
overlay (embers/dust/snow/rain), light-leak pulse, film scratches, dossier
sepia grade, strong vignette, animated grain, torn-paper label slide-in,
mono popup tags popping on beats, stamp slams. Card/module scenes use PIL
animated clips (map route, timeline thread, quote typewriter, chapter
decode, connection board, newspaper, polaroids, case-file, intro).
Transitions are whip/flash/wipe/zoom xfade variants — no default dissolve.
"""
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from . import anim2, motion
from .config import ROOT, font_path

W, H, FPS = 1920, 1080, 30
XFADE = 0.45
# Encode budget: run 49329841911 produced 1.8 GB (superfast CRF21 +
# heavy grain). veryfast CRF21 with an 8 Mbps cap keeps 1080p30
# documentary quality (YouTube re-encodes anyway) at <600 MB / 10 min:
# (8 + 0.16) Mbps x 600 s / 8 = ~612 MB worst case, typically ~450 MB.
CLIP_ENCODE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-maxrate", "16M", "-bufsize", "32M"]
FINAL_ENCODE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                "-maxrate", "8M", "-bufsize", "16M",
                "-c:a", "aac", "-b:a", "160k"]

def lower_third_png(text, dest):
    """Legacy name: now a torn-paper dossier label, not a floating bar."""
    if not text:
        img = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
        img.save(dest)
        return dest
    return motion.torn_label_png(text, dest, size=44)

def _ease_expr(var="t", dur=10.0):
    u = f"min(max({var}/{dur:.3f},0),1)"
    return f"({u}*{u}*(3-2*{u}))"

def _pop_scale(t0, base_w):
    """Scale expression: 0 -> 110% -> 100% pop starting at t0."""
    return (f"if(lt(t,{t0:.2f}),16,"
            f"if(lt(t,{t0+0.18:.2f}),{base_w}*(t-{t0:.2f})/0.18*1.10,"
            f"if(lt(t,{t0+0.32:.2f}),{base_w}*(1.10-0.10*(t-{t0+0.18:.2f})/0.14),"
            f"{base_w})))")

def _scene_filter(i, scene, dur, preset, beats, assets, work, topic=None):
    """Build filter_complex + extra inputs for one scene clip.
    Input 0 is the scene image or module clip; overlays appended after."""
    inputs = []
    parts = []
    label_in = "[0:v]"
    vt = scene.get("visual_type", "establishing")
    is_module = vt in ("map", "timeline", "quote", "chapter",
                       "split", "counter", "route", "verdict")
    direction = preset["direction"]
    ease = _ease_expr("t", dur + XFADE)
    if is_module:
        # Animated PIL clip: scale up, slow push, micro rotation drift
        parts.append(
            f"{label_in}scale=1980:1114:flags=fast_bilinear,fps={FPS},"
            f"crop=1920:1080:x='30+{direction*22}*({ease}-0.5)':y=17[base]")
    else:
        # 2.5D parallax: bg blurred/darkened drifts one way, fg subject
        # feather-masked drifts/scales the opposite way.
        shake = preset["shake"]
        shake_x = f"+{shake}*sin(t*37)+{shake*0.6:.1f}*sin(t*53)" if shake else "+1.6*sin(t*2.1)"
        fg_zoom = preset["fg_zoom"]
        zoom_expr = (f"1.14-{fg_zoom}*{ease}" if preset["zoom_out"]
                     else f"1.02+{fg_zoom}*{ease}")
        if vt == "portrait":
            fg_crop = "crop=1180:980:370:0"
            mask_w, mask_h = 1180, 980
        else:
            fg_crop = "crop=1420:950:250:40"
            mask_w, mask_h = 1420, 950
        mask = motion.feather_mask(work / f"mask-{mask_w}x{mask_h}.png", mask_w, mask_h)
        inputs += ["-loop", "1", "-i", str(mask)]
        mask_idx = 1
        parts.append(
            f"{label_in}split=2[bgs][fgs];"
            f"[bgs]scale=2112:1188:flags=fast_bilinear,"
            f"crop=1920:1080:x='96+{direction*preset['bg_drift']}*({ease}-0.5)':y=54,"
            f"scale=480:270:flags=fast_bilinear,gblur=sigma=3,"
            f"scale=1920:1080:flags=fast_bilinear,eq=brightness=-0.08:saturation=0.85[bg];"
            f"[fgs]{fg_crop},format=rgba[fg0];"
            f"[fg0][{mask_idx}:v]alphamerge,"
            f"scale=w='{mask_w}*({zoom_expr})':h=-2:eval=frame:flags=fast_bilinear[fg];"
            f"[bg][fg]overlay=x='(W-w)/2-{direction*preset['fg_drift']}*({ease}-0.5){shake_x}'"
            f":y='(H-h)/2+5*sin(t*2.3)':eval=frame[base]")
    cur = "[base]"
    nxt = len(inputs) // 3 + 1  # next input index (mask counted above if present)
    # particle overlay (looping alpha)
    part = motion.particle_overlay(preset["particles"],
                                   assets / f"particles-{preset['particles']}.mkv")
    inputs += ["-stream_loop", "-1", "-i", str(part)]
    parts.append(f"[{nxt}:v]scale=1920:1080:flags=fast_bilinear,fps={FPS}[part];"
                 f"{cur}[part]overlay=0:0[withpart]")
    cur = "[withpart]"; nxt += 1
    # light leak pulse (alpha overlay, fade in/out)
    leak = motion.light_leak_png(assets / "light-leak.png", preset["glow"])
    inputs += ["-loop", "1", "-i", str(leak)]
    parts.append(f"[{nxt}:v]scale=1920:1080:flags=fast_bilinear[leak];"
                 f"{cur}[leak]overlay=0:0[withleak]")
    cur = "[withleak]"; nxt += 1
    # artefact/chapter light sweep
    if vt in ("artefact", "chapter"):
        sweep = motion.sweep_png(assets / "sweep.png")
        inputs += ["-loop", "1", "-i", str(sweep)]
        parts.append(f"{cur}[{nxt}:v]overlay=x='-750+{2700}*{ease}':y=0:eval=frame[withsweep]")
        cur = "[withsweep]"; nxt += 1
    # TEXT ZONES (no overlap, user verdict): counter top-centre y<160,
    # popups top corners y=190 only, stamp right y~620, torn label
    # bottom-left y~880, captions bottom y>980. Module scenes carry their
    # own text — popups/label are suppressed there entirely.
    if is_module:
        beats = [dict(b, popup=None) for b in beats]
    for b, beat in enumerate(beats):
        if not beat.get("popup") or b == 0:
            continue
        tag = motion.mono_tag_png(beat["popup"], work / f"tag-{i:02d}-{b}.png",
                                  seed=i * 10 + b)
        with Image.open(tag) as im:
            tw = im.width
        inputs += ["-loop", "1", "-i", str(tag)]
        t0 = beat.get("popup_at", beat["start"] + 0.15)
        x = 1240 if b % 2 else 110
        parts.append(
            f"[{nxt}:v]scale=w='{_pop_scale(t0, tw)}':h=-2:eval=frame:flags=fast_bilinear[tag{b}];"
            f"{cur}[tag{b}]overlay=x='{x}-(w-{tw})/2':y=190:eval=frame"
            f":enable='between(t,{t0:.2f},{min(beat['end'], t0 + 3.2):.2f})'[withtag{b}]")
        cur = f"[withtag{b}]"; nxt += 1
    # stamp slam on destruction / mystery beats
    if not is_module and (preset["name"] == "destruction"
                          or "unsolved" in str(scene.get("narration", "")).lower()):
        word = motion.stamp_word(scene)
        stamp = motion.stamp_png(word, work / f"stamp-{i:02d}.png")
        with Image.open(stamp) as im:
            sw = im.width
        inputs += ["-loop", "1", "-i", str(stamp)]
        t0 = min(dur * 0.55, dur - 1.6)
        parts.append(
            f"[{nxt}:v]scale=w='if(lt(t,{t0:.2f}),16,"
            f"if(lt(t,{t0+0.12:.2f}),{sw}*(1.7-0.7*(t-{t0:.2f})/0.12),{sw}))'"
            f":h=-2:eval=frame:flags=fast_bilinear[stamp];"
            f"{cur}[stamp]overlay=x='1020-(w-{sw})/2':y='640-(h-190)/2':eval=frame"
            f":enable='between(t,{t0:.2f},{dur + XFADE:.2f})'[withstamp]")
        cur = "[withstamp]"; nxt += 1
    # torn-paper label slide-in (replaces lower-third bar), slides out at end
    label = scene.get("on_screen_text", "")
    if label and not is_module:
        lab = lower_third_png(label, work / f"label-{i:02d}.png")
        inputs += ["-loop", "1", "-i", str(lab)]
        slide = (f"if(lt(t,0.55),-760+820*pow(t/0.55,2),"
                 f"if(gt(t,{dur-0.35:.2f}),60-820*pow((t-{dur-0.35:.2f})/0.35,2),60))")
        parts.append(f"{cur}[{nxt}:v]overlay=x='{slide}':y=H-h-118:eval=frame[withlabel]")
        cur = "[withlabel]"; nxt += 1
    parts.append(f"{cur}format=yuv420p[v]")
    return inputs, ";".join(parts)

def _module_for_scene(i, scene, beats):
    vt = scene.get("visual_type", "establishing")
    if vt in ("map", "timeline", "quote", "chapter",
              "split", "counter", "route", "verdict"):
        return vt
    for beat in beats:
        if beat["module"] in ("intro", "polaroid", "casefile", "board", "newspaper"):
            # full-frame module only when it is a later beat; handled as overlay
            # scene instead if newspaper (keeps parallax + slam card overlay)
            if beat["module"] == "newspaper":
                return "newspaper" if i % 4 == 2 else None
            return beat["module"]
    return None

def render_video(scene_images, scenes, durations, audio_path, ass_path, dest,
                 work_dir, log=print, topic=None, word_times=None):
    work = Path(work_dir); work.mkdir(parents=True, exist_ok=True)
    assets = work / "assets"; assets.mkdir(exist_ok=True)
    # pre-generate particle loops once per run
    kinds = {motion.preset_for_scene(s, i)["particles"]
             for i, s in enumerate(scenes)}
    for kind in kinds:
        motion.particle_overlay(kind, assets / f"particles-{kind}.mkv", log=log)
    entities = []
    clips = []
    for i, (img, scene, dur) in enumerate(zip(scene_images, scenes, durations)):
        clip = work / f"clip-{i:02d}.mp4"
        preset = motion.preset_for_scene(scene, i)
        beats = motion.beat_plan(scene, dur, i,
                                 word_times[i] if word_times else None)
        for pop in motion.extract_popups(scene):
            if pop not in entities:
                entities.append(pop)
        module = _module_for_scene(i, scene, beats)
        base_input = None
        clip_dur = dur + XFADE
        if module in ("map", "timeline", "quote"):
            base_input = motion.animated_card_clip(
                scene, img, work / f"card-{i:02d}.mp4", clip_dur,
                topic=topic, log=log)
        elif module in ("split", "counter", "route", "verdict"):
            # split's right side is the NEXT illustration, not itself
            neighbours = [img, scene_images[min(i+1, len(scene_images)-1)],
                          scene_images[max(i-1, 0)]]
            base_input = anim2.module_clip(
                module, scene, neighbours, work / f"anim2-{i:02d}.mp4",
                clip_dur, log=log)
        elif module in ("chapter", "board", "newspaper", "polaroid",
                        "casefile", "intro"):
            neighbours = [img, scene_images[max(i-1, 0)],
                          scene_images[min(i+1, len(scene_images)-1)]]
            nodes = entities[-6:] + (["?"] if module == "board" else [])
            base_input = motion.module_clip(
                module, scene, neighbours, work / f"module-{i:02d}.mp4",
                clip_dur, entities=nodes, topic=topic, log=log)
        is_clip = base_input is not None
        if not is_clip:
            base_input = img
            module = None
        # module clips already carry their own text; treat as module base
        eff_scene = dict(scene)
        if is_clip and module not in ("map", "timeline", "quote", "chapter",
                                      "split", "counter", "route", "verdict"):
            eff_scene["visual_type"] = "chapter"  # reuse module-base path, no label
            eff_scene["on_screen_text"] = ""
        extra_inputs, fc = _scene_filter(i, eff_scene, dur, preset, beats,
                                         assets, work, topic=topic)
        first = (["-stream_loop", "-1", "-i", str(base_input)] if is_clip
                 else ["-loop", "1", "-i", str(base_input)])
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", *first, *extra_inputs,
             "-filter_complex", fc, "-map", "[v]", "-t", str(clip_dur),
             "-r", str(FPS), *CLIP_ENCODE, str(clip)], check=True)
        clips.append(clip)
        log(f"[render] clip {i} {preset['name']}/{module or 'parallax'} "
            f"beats={len(beats)} ({dur:.1f}s)")
    # xfade chain: whip/flash/wipe/zoom variants, no default dissolve
    inputs = []
    for c in clips:
        inputs += ["-i", str(c)]
    inputs += ["-i", str(audio_path)]
    parts, label, offset = [], "[0:v]", 0.0
    for i in range(1, len(clips)):
        offset += durations[i-1]
        trans = motion.transition_for_scene(scenes[i], i)
        parts.append(f"{label}[{i}:v]xfade=transition={trans}:duration={XFADE}"
                     f":offset={offset:.3f}[x{i}]")
        label = f"[x{i}]"
    ass = str(ass_path).replace("\\", "/").replace(":", "\\:")
    fontsdir = str(ROOT / "assets" / "fonts").replace(":", "\\:")
    scratch = motion.scratches_png(assets / "scratches.png")
    # inputs = [clip0, clip1, ..., audio]; insert scratches before audio
    inputs = inputs[:-2] + ["-loop", "1", "-i", str(scratch)] + inputs[-2:]
    # audio input index shifts by one (scratches inserted before it)
    parts.append(
        f"{label}hue=s=0.58,colorbalance=rs=0.14:gs=0.03:bs=-0.14:rm=0.08:bm=-0.08,"
        f"eq=contrast=1.07:brightness=0.01:gamma=1.04,"
        f"vignette=angle='PI/4.3+0.025*sin(2*PI*t/7)':eval=frame,"
        f"noise=alls=2:allf=t[graded];"
        f"[graded][{len(clips)}:v]overlay=x='-140+mod(t*26,280)':y=0:eval=frame[scratched];"
        f"[scratched]ass='{ass}':fontsdir='{fontsdir}'[vout]")
    total = sum(durations)
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs,
                    "-filter_complex", ";".join(parts),
                    "-map", "[vout]", "-map", f"{len(clips)+1}:a",
                    "-t", str(total), *FINAL_ENCODE, "-r", str(FPS),
                    "-movflags", "+faststart", str(dest)], check=True)
    log(f"[render] final video: {dest} ({total:.1f}s)")
    return dest
