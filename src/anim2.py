"""Animation upgrade v2 modules (2026-12-21): split wipe, date counter,
sea-route map, verdict stamp finale.

Why procedural PIL/FFmpeg and not a browser repo: HyperFrames, Motion
Canvas and Revideo all render through headless Chrome. HyperFrames
0.10.57 (Apache-2.0) was re-tested 2026-12-21 and still refuses this
sandbox's group-writable HOME/cache, so no Chrome could be installed
here; Revideo 0.11.0 (MIT) install timed out downloading its
Puppeteer browser. Both would probably run on GitHub Actions (private
HOME, Chrome present), but neither could be verified end-to-end here,
so neither is claimed as used. These modules run anywhere Python +
FFmpeg run, including Actions with no GPU, and keep the approved
dossier look. See docs/ANIMATION-UPGRADE.md for the full evaluation.

Text zones (no overlap): module title plate top-left, module labels
top corners, big counter centre, captions stay in the ASS bottom zone
(y > 980 at 1080p). Module scenes suppress corner popups/labels.
"""
import math, subprocess
from pathlib import Path
from PIL import Image, ImageDraw
from . import motion
from .motion import (CHARCOAL, INK, PAPER, PARCHMENT, RED, STRING_RED,
                     _dashed_line, _decode_text, _desk_bg, _ease, _pin,
                     _place_points, _parchment_map, _polaroid, _route_point,
                     _sepia, dossier_font, stamp_word)

CW, CH, FPS = 1280, 720, 15
MODULES = ("split", "counter", "route", "verdict")


def counter_value_at(start, end, frac):
    """Eased integer between start and end (works counting down for BC)."""
    return int(round(start + (end - start) * _ease(frac)))

def format_counter_value(value, suffix=""):
    """Counter values are years only (see visuals.counter_for_scene),
    so never a thousands separator: 1954, not 1,954."""
    return f"{int(value)} {suffix}".strip()


def wipe_x_at(width, frac, lo=0.16, hi=0.84):
    """Split-wipe divider x: sweeps lo->hi, then eases back slightly."""
    if frac < 0.78:
        return width * (lo + (hi - lo) * _ease(frac / 0.78))
    return width * (hi - 0.10 * _ease((frac - 0.78) / 0.22))


def _encode(dest, frames_iter):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{CW}x{CH}", "-r", str(FPS), "-i", "-", "-an",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
         "-pix_fmt", "yuv420p", str(dest)], stdin=subprocess.PIPE)
    try:
        for img in frames_iter:
            proc.stdin.write(img.convert("RGB").tobytes())
    finally:
        proc.stdin.close()
    proc.wait()
    return dest if proc.returncode == 0 and dest.exists() else None


def _zoom_crop(img, scale, cx=0.5, cy=0.5):
    """Centre-anchored zoom crop back to CWxCH (scale >= 1)."""
    w, h = int(CW * scale), int(CH * scale)
    big = img.resize((w, h), Image.LANCZOS)
    x = int((w - CW) * cx)
    y = int((h - CH) * cy)
    return big.crop((x, y, x + CW, y + CH))


def _label_plate(d, x, y, text, anchor="lm"):
    tw = d.textlength(text, font=dossier_font("mono", 30))
    if anchor == "mm":
        x0 = x - tw / 2 - 16
    elif anchor == "rm":
        x0 = x - tw - 32
    else:
        x0 = x
    d.rounded_rectangle([x0, y - 26, x0 + tw + 32, y + 26], 8,
                        fill=PAPER + (242,))
    d.rectangle([x0, y - 26, x0 + 10, y + 26], fill=RED + (255,))
    d.text((x0 + tw / 2 + 18, y), text, font=dossier_font("mono", 30),
           anchor="mm", fill=INK)


def split_clip(scene, image_paths, dest, duration, log=print):
    """Before/after style wipe between two illustrations. Divider sweeps
    across with a red edge; each side slow-zooms in opposite directions;
    corner labels stay in their own top zones."""
    photos = []
    for p in image_paths:
        try:
            photos.append(Image.open(p).convert("RGB"))
        except Exception:
            pass
    if not photos:
        return None
    left = _sepia(photos[0].resize((CW, CH), Image.LANCZOS), 0.35)
    right_src = photos[1] if len(photos) > 1 else photos[0]
    right = _sepia(right_src.resize((CW, CH), Image.LANCZOS), 0.62)
    labels = scene.get("split_labels") or ["BEFORE", "AFTER"]
    frames = max(int(duration * FPS), FPS)

    def gen():
        for i in range(frames):
            t = i / FPS
            frac = min(t / max(duration * 0.92, 0.1), 1.0)
            img = _zoom_crop(left, 1.0 + 0.07 * frac, cx=0.38)
            rimg = _zoom_crop(right, 1.07 - 0.07 * frac, cx=0.62)
            x = int(wipe_x_at(CW, frac))
            img.paste(rimg.crop((x, 0, CW, CH)), (x, 0))
            d = ImageDraw.Draw(img, "RGBA")
            d.rectangle([x - 4, 0, x + 4, CH], fill=RED + (255,))
            for yy in range(0, CH, 46):  # film-perforation ticks on divider
                d.rectangle([x - 13, yy + 8, x - 6, yy + 30],
                            fill=(240, 235, 220, 200))
                d.rectangle([x + 6, yy + 8, x + 13, yy + 30],
                            fill=(240, 235, 220, 200))
            _pin(d, x, 92)
            _label_plate(d, 44, 62, str(labels[0]).upper()[:20])
            _label_plate(d, CW - 44, 62, str(labels[1]).upper()[:20],
                         anchor="rm")
            yield img

    return _encode(dest, gen())


def counter_clip(scene, image_paths, dest, duration, log=print):
    """Full-frame date counter: big year counts (down for BC) over a
    darkened illustration, tick ruler draws underneath, era label
    decodes cleanly. Numbers come from the scene, never invented here:
    scene['counter'] = [start, end, suffix]."""
    try:
        start, end, suffix = scene["counter"]
        start, end = int(start), int(end)
    except Exception:
        return None
    base = None
    for p in image_paths:
        try:
            base = Image.open(p).convert("RGB").resize((CW, CH), Image.LANCZOS)
            break
        except Exception:
            continue
    if base is None:
        base = _desk_bg(seed=7)
    base = _sepia(base, 0.5)
    dark = Image.new("RGB", (CW, CH), (18, 16, 14))
    base = Image.blend(base, dark, 0.45)
    label = (scene.get("on_screen_text") or "").upper()
    frames = max(int(duration * FPS), FPS)

    def gen():
        for i in range(frames):
            t = i / FPS
            frac = min(t / max(duration * 0.8, 0.1), 1.0)
            img = _zoom_crop(base, 1.02 + 0.05 * frac).convert("RGBA")
            d = ImageDraw.Draw(img, "RGBA")
            value = counter_value_at(start, end, frac)
            pop = 1.0 + (0.06 * math.sin(min(frac, 1.0) * math.pi))
            size = int(168 * pop)
            d.text((CW // 2, 292), format_counter_value(value, suffix),
                   font=dossier_font("anton", size), anchor="mm",
                   fill=(245, 220, 170, 255), stroke_width=4,
                   stroke_fill=(0, 0, 0, 255))
            # tick ruler draws left->right under the number
            x0, x1, y = 240, CW - 240, 452
            d.line([(x0, y), (x1, y)], fill=(214, 206, 194, 120), width=3)
            n_ticks = 25
            for k in range(n_ticks + 1):
                tx = x0 + (x1 - x0) * k / n_ticks
                done = k / n_ticks <= frac
                h = 34 if k % 5 == 0 else 18
                d.line([(tx, y - h // 2), (tx, y + h // 2)],
                       fill=(RED if done else (150, 140, 125)) + (255,),
                       width=4 if k % 5 == 0 else 2)
            mx = x0 + (x1 - x0) * frac
            _pin(d, mx, y)
            if label:
                d.text((CW // 2, 540), _decode_text(label, frac),
                       font=dossier_font("slab", 46), anchor="mm",
                       fill=(241, 239, 233, 255), stroke_width=2,
                       stroke_fill=(0, 0, 0, 255))
            yield img

    return _encode(dest, gen())


def route_clip(scene, image_paths, dest, duration, log=print):
    """Sea-route map: parchment chart, dashed red route draws place to
    place, a glowing marker travels it, pins + label plates appear as
    each place is reached. Geo-true pin order via motion._place_points."""
    places = [str(p) for p in (scene.get("places") or [])][:5]
    if len(places) < 2:
        return None
    label = scene.get("on_screen_text") or ""
    pts = _place_points(places, CW, CH)
    frames = max(int(duration * FPS), FPS)

    def gen():
        for i in range(frames):
            t = i / FPS
            frac = _ease(min(t / max(duration * 0.82, 0.1), 1.0))
            img = _parchment_map(CW, CH, label).convert("RGBA")
            d = ImageDraw.Draw(img, "RGBA")
            steps = 70
            path = [_route_point(pts, frac * k / steps)[0]
                    for k in range(steps + 1)]
            if len(path) > 1:
                d.line(path, fill=(255, 90, 40, 55), width=14, joint="curve")
                _dashed_line(d, pts, STRING_RED + (255,), width=5, frac=frac)
            for j, (x, y) in enumerate(pts):
                reached = frac >= j / max(len(pts) - 1, 1)
                if not reached:
                    d.ellipse([x - 9, y - 9, x + 9, y + 9],
                              fill=(120, 95, 70, 255),
                              outline=(255, 255, 255, 255), width=3)
                    continue
                pulse = 1 + 0.25 * math.sin(t * 4 + j)
                d.ellipse([x - 24 * pulse, y - 24 * pulse,
                           x + 24 * pulse, y + 24 * pulse],
                          fill=(255, 170, 60, 60))
                _pin(d, x, y, r=14)
                ly = y - 48 if j % 2 == 0 else y + 34
                tw = d.textlength(places[j], font=motion._font(29))
                d.rounded_rectangle([x - tw / 2 - 10, ly - 6,
                                     x + tw / 2 + 10, ly + 36], 6,
                                    fill=(241, 233, 210, 238),
                                    outline=(120, 84, 40, 255), width=2)
                d.text((x, ly + 15), places[j], font=motion._font(29),
                       anchor="mm", fill=(70, 45, 20))
            dx, dy = _route_point(pts, frac)[0]
            for r, a in ((30, 40), (18, 90), (10, 255)):
                d.ellipse([dx - r, dy - r, dx + r, dy + r],
                          fill=(255, 190, 60, a))
            yield img

    return _encode(dest, gen())


def verdict_clip(scene, image_paths, dest, duration, log=print):
    """Finale: polaroid on the desk, evidence stamp slams in with shake,
    verdict line decodes underneath. Stamp word from spoken content."""
    photos = []
    for p in image_paths:
        try:
            photos.append(Image.open(p).convert("RGB"))
        except Exception:
            pass
    if not photos:
        return None
    label = scene.get("on_screen_text") or "The Verdict"
    word = scene.get("stamp_word") or stamp_word(scene)
    desk = _desk_bg(seed=len(label) + 3)
    stamp_path = Path(dest).with_suffix(".stamp.png")
    motion.stamp_png(word, stamp_path)
    stamp = Image.open(stamp_path).convert("RGBA")
    frames = max(int(duration * FPS), FPS)
    slam_at = duration * 0.42

    def gen():
        for i in range(frames):
            t = i / FPS
            img = desk.copy().convert("RGBA")
            d = ImageDraw.Draw(img, "RGBA")
            drop = _ease(min(t / 0.6, 1.0))
            pol = _polaroid(photos[0], label, w=460)
            pol = pol.rotate(-3, expand=True, resample=Image.BICUBIC)
            img.alpha_composite(
                pol, ((CW - pol.width) // 2 - 190,
                      int(-pol.height + (86 + pol.height) * drop)))
            if t >= slam_at:
                k = min((t - slam_at) / 0.16, 1.0)
                scale = 1.75 - 0.75 * _ease(k)
                st = stamp.resize((int(stamp.width * scale),
                                   int(stamp.height * scale)), Image.LANCZOS)
                shake = int(7 * math.sin(t * 70)) if t < slam_at + 0.3 else 0
                img.alpha_composite(st, (CW // 2 + 60 + shake,
                                         CH // 2 - st.height // 2))
            if t > slam_at + 0.35:
                frac = _ease(min((t - slam_at - 0.35) / 1.2, 1.0))
                d.text((CW // 2 + 250, 592),
                       _decode_text("THE CASE STAYS OPEN", frac),
                       font=dossier_font("typewriter", 40), anchor="mm",
                       fill=(241, 239, 233, 255), stroke_width=2,
                       stroke_fill=(0, 0, 0, 255))
            yield img

    out = _encode(dest, gen())
    stamp_path.unlink(missing_ok=True)
    return out


_BUILDERS = {"split": split_clip, "counter": counter_clip,
             "route": route_clip, "verdict": verdict_clip}


def module_clip(kind, scene, image_paths, dest, duration, log=print):
    builder = _BUILDERS.get(kind)
    if builder is None:
        return None
    try:
        return builder(scene, image_paths, dest, duration, log=log)
    except Exception as e:  # never break a render on an upgrade module
        log(f"[anim2] {kind} module failed ({e}); falling back")
        return None
