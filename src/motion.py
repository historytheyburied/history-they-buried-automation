"""Advanced motion layer: parallax presets, particle overlays, animated cards.

Everything is procedural + free. Heavy per-frame work runs in ffmpeg filters;
PIL is used only for small looping overlays and short card animations
(map / timeline / quote) at 720p15, upscaled by ffmpeg.
"""
import math, random, re, subprocess, textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from .config import font_path

W, H, FPS = 1920, 1080, 30

DESTRUCTION_WORDS = ("fire", "burn", "flame", "battle", "war", "siege", "destroy",
                     "collapse", "fall of", "invasion", "attack", "explosion",
                     "volcano", "earthquake", "plague", "massacre", "sack")
SNOW_WORDS = ("snow", "winter", "frozen", "ice", "arctic", "siberia")
RAIN_WORDS = ("rain", "storm", "monsoon", "flood", "sea", "ocean", "coast",
              "harbor", "harbour", "river", "ship")
DESERT_WORDS = ("desert", "sand", "dune", "ruin", "buried", "tomb", "pyramid")

# preset name -> motion parameters consumed by render.py
PRESETS = {
    "establishing": dict(particles="dust", shake=0.0, fg_drift=46, bg_drift=26,
                         fg_zoom=0.07, glow=(255, 190, 90)),
    "destruction":  dict(particles="embers", shake=5.0, fg_drift=64, bg_drift=34,
                         fg_zoom=0.12, glow=(255, 110, 30)),
    "portrait":     dict(particles="dust", shake=0.0, fg_drift=30, bg_drift=18,
                         fg_zoom=0.16, glow=(255, 205, 120)),
    "artefact":     dict(particles="dust", shake=0.0, fg_drift=88, bg_drift=22,
                         fg_zoom=0.09, glow=(255, 220, 150)),
    "map":          dict(particles="dust", shake=0.0, fg_drift=0, bg_drift=0,
                         fg_zoom=0.0, glow=(216, 164, 72)),
    "timeline":     dict(particles="dust", shake=0.0, fg_drift=0, bg_drift=0,
                         fg_zoom=0.0, glow=(216, 164, 72)),
    "quote":        dict(particles="dust", shake=0.0, fg_drift=0, bg_drift=0,
                         fg_zoom=0.0, glow=(216, 164, 72)),
    "chapter":      dict(particles="embers", shake=0.0, fg_drift=40, bg_drift=24,
                         fg_zoom=0.10, glow=(255, 170, 60)),
}

def _scene_text(scene):
    return " ".join(str(scene.get(k, "")) for k in
                    ("narration", "image_prompt", "on_screen_text")).lower()

def particle_kind(scene, preset_name):
    text = _scene_text(scene)
    if preset_name == "destruction" or any(w in text for w in DESTRUCTION_WORDS):
        return "embers"
    if any(w in text for w in SNOW_WORDS):
        return "snow"
    if any(w in text for w in RAIN_WORDS):
        return "rain"
    return "dust"

def preset_for_scene(scene, index=0):
    """Scene-type motion preset. Destruction is inferred from content words
    (the LLM schema has no destruction type) so fire/battle scenes shake and
    throw embers even when labelled establishing/artefact."""
    vt = scene.get("visual_type", "establishing")
    text = _scene_text(scene)
    if vt in ("map", "timeline", "quote", "chapter"):
        name = vt
    elif vt in ("split", "counter", "route", "verdict"):
        name = "map"  # still preset; anim2 module carries the motion
    elif any(w in text for w in DESTRUCTION_WORDS):
        name = "destruction"
    elif vt in PRESETS:
        name = vt
    else:
        name = "establishing"
    preset = dict(PRESETS[name])
    preset["name"] = name
    preset["particles"] = particle_kind(scene, name)
    # Alternate drift direction so consecutive scenes do not move identically.
    anim = scene.get("animation", "zoom_in")
    preset["direction"] = -1 if anim in ("pan_left", "zoom_out") else 1
    if index % 2 and anim not in ("pan_left", "pan_right"):
        preset["direction"] *= -1
    preset["zoom_out"] = anim == "zoom_out"
    return preset

def transition_for_scene(scene, index=0):
    """xfade transition INTO this scene, varied by type/content."""
    if scene.get("transition") == "dip":
        return "fadeblack"
    preset = preset_for_scene(scene, index)
    if preset["name"] == "destruction":
        return "zoomin" if index % 2 else "hblur"
    if preset["name"] == "map":
        return "circleopen"
    if preset["name"] == "chapter":
        return "fadeblack"
    if preset["name"] == "timeline":
        return "wipeleft"
    vt = scene.get("visual_type", "")
    if vt == "split":
        return "wipeleft"
    if vt == "counter":
        return "zoomin"
    if vt == "route":
        return "circleopen"
    if vt == "verdict":
        return "fadeblack"
    return ("smoothleft", "slideleft", "dissolve", "smoothright",
            "fade", "slideright")[index % 6]

# ---- procedural particle overlays (seamless loops, alpha) ----

def _particle_frame(kind, t, loop, w=960, h=540, seed=7):
    rnd = random.Random(seed)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if kind == "embers":
        count, color = 130, (255, 150, 45)
    elif kind == "snow":
        count, color = 170, (245, 248, 255)
    elif kind == "rain":
        count, color = 150, (180, 205, 235)
    else:  # dust
        count, color = 110, (255, 224, 165)
    for _ in range(count):
        x0 = rnd.uniform(0, w); y0 = rnd.uniform(0, h)
        size = rnd.uniform(1.2, 4.2 if kind != "rain" else 1.6)
        phase = rnd.uniform(0, 6.283)
        sway_k = rnd.choice((1, 2, 3))
        if kind == "embers":
            speed = h * rnd.choice((1, 2)) / loop          # rises, seamless wrap
            y = (y0 - speed * t) % h
            x = (x0 + 26 * math.sin(6.283 * sway_k * t / loop + phase)) % w
            flicker = 0.45 + 0.55 * abs(math.sin(3.1 * t + phase * 3))
            alpha = int(215 * flicker)
            d.ellipse([x - size, y - size, x + size, y + size],
                      fill=color + (alpha,))
            d.ellipse([x - size * 2.6, y - size * 2.6, x + size * 2.6, y + size * 2.6],
                      fill=(255, 90, 20, int(38 * flicker)))
        elif kind == "rain":
            speed = h * rnd.choice((3, 4)) / loop
            y = (y0 + speed * t) % h
            x = (x0 + 0.22 * speed * t) % w
            d.line([(x, y), (x - 5, y + 22)], fill=color + (120,), width=2)
        elif kind == "snow":
            speed = h * rnd.choice((1, 1, 2)) / loop
            y = (y0 + speed * t) % h
            x = (x0 + 34 * math.sin(6.283 * sway_k * t / loop + phase)) % w
            d.ellipse([x - size, y - size, x + size, y + size],
                      fill=color + (200,))
        else:  # dust drifts sideways/up slowly
            speed = h / loop
            y = (y0 - 0.35 * speed * t) % h
            x = (x0 + 44 * math.sin(6.283 * t / loop + phase)
                 + 18 * math.sin(12.566 * t / loop + phase)) % w
            twinkle = 0.5 + 0.5 * math.sin(1.7 * t + phase * 2)
            d.ellipse([x - size, y - size, x + size, y + size],
                      fill=color + (int(150 * twinkle) + 30,))
    return img

def particle_overlay(kind, dest, loop_s=8.0, fps=15, log=print):
    """Render one seamless alpha particle loop (ffv1 yuva) for ffmpeg overlay."""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 10000:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    frames = int(loop_s * fps)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
         "-s", "960x540", "-r", str(fps), "-i", "-", "-an",
         "-c:v", "ffv1", "-pix_fmt", "yuva420p", str(dest)],
        stdin=subprocess.PIPE)
    try:
        for i in range(frames):
            proc.stdin.write(_particle_frame(kind, i / fps, loop_s).tobytes())
    finally:
        proc.stdin.close()
    proc.wait()
    if proc.returncode != 0 or not dest.exists():
        raise RuntimeError(f"particle overlay render failed: {kind}")
    log(f"[motion] particle overlay {kind}: {dest.name} ({dest.stat().st_size//1024} KB)")
    return dest

def feather_mask(dest, w=1420, h=950):
    dest = Path(dest)
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).ellipse([30, 10, w - 30, h - 10], fill=238)
        m.filter(ImageFilter.GaussianBlur(55)).save(dest)
    return dest

def light_leak_png(dest, color=(255, 150, 50)):
    dest = Path(dest)
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGBA", (960, 540), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse([560, -260, 1160, 320], fill=color + (95,))
        d.ellipse([-220, 300, 320, 760], fill=color + (55,))
        img.filter(ImageFilter.GaussianBlur(90)).save(dest)
    return dest

def sweep_png(dest):
    """Diagonal light-sweep strip for artefact/chapter scenes."""
    dest = Path(dest)
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGBA", (700, 1080), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.polygon([(300, 0), (470, 0), (240, 1080), (70, 1080)],
                  fill=(255, 235, 190, 70))
        img.filter(ImageFilter.GaussianBlur(45)).save(dest)
    return dest

# ---- animated cards (map / timeline / quote) ----

def _font(size, serif=False):
    return ImageFont.truetype(font_path(serif=serif), size)

def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)

MAP_PTS = [(420, 640), (700, 470), (980, 540), (1240, 350), (1500, 240)]

def _route_point(pts, frac):
    segs = [math.hypot(pts[i+1][0]-pts[i][0], pts[i+1][1]-pts[i][1])
            for i in range(len(pts) - 1)]
    target = frac * sum(segs)
    for i, seg in enumerate(segs):
        if target <= seg:
            r = target / seg if seg else 0
            return (pts[i][0] + (pts[i+1][0]-pts[i][0]) * r,
                    pts[i][1] + (pts[i+1][1]-pts[i][1]) * r), i
        target -= seg
    return pts[-1], len(pts) - 2


# Ancient-place geo positions (lon, lat) for real map pin placement.
_PLACE_GEO = {
    "ugarit": (35.8, 35.6), "hattusa": (34.6, 40.0), "mycenae": (22.8, 37.7),
    "egypt": (31.2, 29.9), "cyprus": (33.0, 35.1), "athens": (23.7, 38.0),
    "sparta": (22.4, 37.1), "troy": (26.2, 39.9), "babylon": (44.4, 32.5),
    "nineveh": (43.2, 36.4), "jerusalem": (35.2, 31.8), "tyre": (35.2, 33.3),
    "byblos": (35.6, 34.1), "crete": (24.9, 35.2), "knossos": (25.2, 35.3),
    "thebes": (32.6, 25.7), "memphis": (31.3, 29.8), "rome": (12.5, 41.9),
    "carthage": (10.3, 36.9), "sardis": (28.0, 38.5), "ephesus": (27.3, 37.9),
    "persepolis": (52.9, 29.9), "susa": (48.3, 32.2), "assur": (43.3, 35.5),
    "mari": (40.9, 34.6), "aleppo": (37.2, 36.2), "damascus": (36.3, 33.5),
}

def _place_points(places, cw, ch):
    """Project known places geo-true into the map frame; unknown places
    spread along the route band. Frame keeps clear of title/caption zones."""
    pts = []
    known = [_PLACE_GEO.get(str(p).strip().lower()) for p in places]
    geos = [g for g in known if g]
    if len(geos) >= 2:
        lons = [g[0] for g in geos]; lats = [g[1] for g in geos]
        lo_x, hi_x = min(lons) - 3, max(lons) + 3
        lo_y, hi_y = min(lats) - 2.5, max(lats) + 2.5
        for j, g in enumerate(known):
            if g:
                x = 150 + (g[0] - lo_x) / (hi_x - lo_x) * (cw - 300)
                y = 150 + (hi_y - g[1]) / (hi_y - lo_y) * (ch - 300)
            else:
                x = 180 + j * (cw - 360) / max(len(places) - 1, 1)
                y = ch * 0.55
            pts.append((x, y))
        return pts
    n = max(len(places), 4)
    return [(180 + j * (cw - 360) / (n - 1),
             ch * (0.62 - 0.28 * math.sin(j * 1.7))) for j in range(n)]

def _parchment_map(cw, ch, title):
    """Parchment map base: sea, landmass coastline, graticule, compass."""
    img = Image.new("RGB", (cw, ch), (196, 172, 128))
    d = ImageDraw.Draw(img, "RGBA")
    # sea
    d.rectangle([0, 0, cw, ch], fill=(138, 122, 88))
    for y in range(0, ch, 6):
        d.line([(0, y), (cw, y)], fill=(176, 160, 120, 60), width=3)
    # landmass (stylised coastline, north + east + south shores)
    land = [(0, 0), (cw, 0), (cw, 150), (cw*0.86, 210), (cw*0.80, 330),
            (cw*0.88, 470), (cw, 560), (cw, ch), (0, ch), (0, 600),
            (cw*0.16, 540), (cw*0.10, 430), (cw*0.22, 350), (cw*0.14, 240),
            (0, 190)]
    d.polygon(land, fill=(226, 204, 158))
    d.line(land + [land[0]], fill=(120, 92, 58), width=5)
    # graticule
    for x in range(80, cw, 110):
        d.line([(x, 0), (x, ch)], fill=(140, 116, 80, 70), width=2)
    for y in range(70, ch, 100):
        d.line([(0, y), (cw, y)], fill=(140, 116, 80, 70), width=2)
    # compass rose top-right, clear of title plate
    cx, cy, r = cw - 105, 105, 52
    for ang in range(0, 360, 45):
        a = math.radians(ang)
        d.line([(cx, cy), (cx + r * math.cos(a), cy + r * math.sin(a))],
               fill=(90, 64, 36), width=4)
    d.ellipse([cx-10, cy-10, cx+10, cy+10], fill=(176, 31, 38),
              outline=(90, 64, 36), width=3)
    d.text((cx, cy - r - 26), "N", font=_font(30), anchor="mm", fill=(70, 45, 20))
    # title plate top-left (its own zone; no other text goes here)
    if title:
        tw = d.textlength(title, font=dossier_font("slab", 40))
        d.rounded_rectangle([36, 30, 36 + tw + 56, 104], 10,
                            fill=(241, 233, 210, 240), outline=(120, 84, 40), width=3)
        d.text((64, 67), title, font=dossier_font("slab", 40), anchor="lm",
               fill=(70, 45, 20))
    # vignette edges
    for i in range(26):
        d.rectangle([i, i, cw - i, ch - i], outline=(60, 44, 26, 14))
    return img

def animated_card_clip(scene, image_path, dest, duration, topic=None, log=print):
    """PIL-frame animation for map/timeline/quote scenes at 1280x720/15fps.
    Returns dest (mp4, no audio) or None if the type is not a card."""
    vt = scene.get("visual_type")
    if vt not in ("map", "timeline", "quote"):
        return None
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    cw, ch, fps = 1280, 720, 15
    base = Image.open(image_path).convert("RGB").resize((cw, ch), Image.LANCZOS)
    sx, sy = cw / W, ch / H
    label = scene.get("on_screen_text") or ""
    places = [str(p) for p in (scene.get("places") or [])][:5]
    dates = []
    if vt == "timeline":
        from .visuals import timeline_dates
        dates = timeline_dates(scene, topic)
    frames = max(int(duration * fps), fps)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{cw}x{ch}", "-r", str(fps), "-i", "-", "-an",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
         "-pix_fmt", "yuv420p", str(dest)], stdin=subprocess.PIPE)
    try:
        for i in range(frames):
            t = i / fps
            frac = _ease(min(t / max(duration * 0.72, 0.1), 1.0))
            img = base.copy()
            d = ImageDraw.Draw(img, "RGBA")
            if vt == "map":
                # REAL MAP LOOK: parchment sea + landmass coastline, graticule,
                # compass rose, geo-positioned pins, dashed red route.
                # Never a line chart, never invented letter points.
                img = _parchment_map(cw, ch, label)
                d = ImageDraw.Draw(img, "RGBA")
                pts = _place_points(places, cw, ch)
                steps = 60
                path = [_route_point(pts, frac * k / steps)[0] for k in range(steps + 1)]
                if len(path) > 1:
                    d.line(path, fill=(255, 90, 40, 60), width=12, joint="curve")
                    _dashed_line(d, pts, STRING_RED + (255,), width=5, frac=frac)
                for j, (x, y) in enumerate(pts):
                    reached = frac >= (j / max(len(pts) - 1, 1))
                    pulse = 1 + 0.3 * math.sin(t * 4 + j)
                    r = (15 if reached else 10) * pulse
                    d.ellipse([x-r-6, y-r-6, x+r+6, y+r+6],
                              fill=(255, 170, 60, 65 if reached else 20))
                    if reached:
                        _pin(d, x, y, r=int(r))
                    else:
                        d.ellipse([x-r, y-r, x+r, y+r], fill=(120, 95, 70, 255),
                                  outline=(255, 255, 255, 255), width=3)
                    if j < len(places) and reached:
                        # label plate offset alternates above/below pin:
                        # labels never sit on the route or on each other
                        ly = y - 46 if j % 2 == 0 else y + 30
                        tw = d.textlength(places[j], font=_font(29))
                        d.rounded_rectangle([x-tw/2-10, ly-6, x+tw/2+10, ly+36],
                                            6, fill=(241, 233, 210, 235),
                                            outline=(120, 84, 40, 255), width=2)
                        d.text((x, ly + 15), places[j], font=_font(29),
                               anchor="mm", fill=(70, 45, 20))
                dx, dy = _route_point(pts, frac)[0]
                for r, a in ((26, 45), (16, 90), (9, 255)):
                    d.ellipse([dx-r, dy-r, dx+r, dy+r], fill=(255, 190, 60, a))
            elif vt == "timeline" and len(dates) >= 2:
                # Film strip + red thread, kraft cards alternate, camera tracks
                wide = Image.new("RGBA", (2560, ch), (0, 0, 0, 0))
                wd = ImageDraw.Draw(wide, "RGBA")
                strip = _film_strip(2560, 130)
                wide.alpha_composite(strip, (0, 16))
                wide.alpha_composite(strip, (0, ch - 235))
                y = ch // 2
                n = len(dates)
                xs = [340 + j * (1880 / max(n - 1, 1)) for j in range(n)]
                _dashed_line(wd, [(xs[0], y), (xs[-1], y)], STRING_RED + (255,),
                             width=6, frac=frac)
                for j, yr in enumerate(dates):
                    x = xs[j]
                    appear = _ease((t - 0.4 - j * (duration * 0.6 / max(n, 1))) / 0.45)
                    if appear <= 0:
                        continue
                    above = j % 2 == 0
                    card = Image.new("RGBA", (360, 170), (0, 0, 0, 0))
                    _shadow(card, [14, 14, 346, 156], radius=8)
                    cd2 = ImageDraw.Draw(card)
                    _torn_rect(cd2, [14, 14, 346, 156], PARCHMENT + (255,), seed=j + 3)
                    cd2.text((180, 62), yr, font=dossier_font("typewriter", 46),
                             anchor="mm", fill=INK)
                    cd2.line([(90, 118), (270, 118)], fill=RED + (255,), width=4)
                    card = card.rotate(-3 if above else 3, expand=True,
                                       resample=Image.BICUBIC)
                    cy = y - 238 if above else y + 74
                    wide.alpha_composite(card, (int(x - card.width / 2),
                                                int(cy + (1 - appear) * (30 if above else -30))))
                    wd.line([(x, y), (x, cy + (170 if above else 0))],
                            fill=STRING_RED + (200,), width=4)
                    _pin(wd, x, y, r=int(15 * appear) + 4)
                cam = int((2560 - cw) * _ease(min(t / max(duration * 0.85, 0.1), 1.0)))
                img = Image.alpha_composite(
                    img.convert("RGBA"),
                    wide.crop((cam, 0, cam + cw, ch))).convert("RGB")
                d = ImageDraw.Draw(img, "RGBA")
            elif vt == "quote":
                # typewriter reveal over the card
                text = label or scene.get("narration", "")[:90]
                _words = text.split()
                _n = max(1, int(len(_words) * min(t / max(duration * 0.6, 0.1), 1.0)))
                shown = " ".join(_words[:_n])
                lines = textwrap.wrap(shown, width=24) or [shown]
                full_lines = textwrap.wrap(text, width=24) or [text]
                font = _font(58, serif=True)
                total_h = len(full_lines) * 74
                y = ch // 2 - total_h // 2
                d.rectangle([cw//2 - 190, y - 58, cw//2 - 190 + 380 * frac, y - 46],
                            fill=(216, 164, 72, 255))
                for line in lines:
                    d.text((cw // 2, y), line, font=font, anchor="ma",
                           fill=(245, 235, 214), stroke_width=2, stroke_fill=(0, 0, 0))
                    y += 74
                if int(t * 2) % 2 == 0:  # blinking cursor
                    last = lines[-1]
                    cx = cw // 2 + d.textlength(last, font=font) / 2 + 14
                    d.rectangle([cx, y - 66, cx + 8, y - 8], fill=(255, 214, 130, 255))
            proc.stdin.write(img.tobytes())
    finally:
        proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        log(f"[motion] animated card failed for {vt}; falling back to still")
        return None
    return dest

# ---- motion QC ----

def frame_diff_score(path, sample_times, log=print):
    """Mean abs grayscale diff between frames 0.5s apart at sample times.
    A slideshow scores near 0; real motion scores well above 1."""
    scores = []
    for t in sample_times:
        frames = []
        for tt in (t, t + 0.5):
            r = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", f"{tt:.2f}", "-i", str(path),
                 "-frames:v", "1", "-vf", "scale=320:180,format=gray",
                 "-f", "rawvideo", "-"], capture_output=True)
            if len(r.stdout) >= 320 * 180:
                frames.append(r.stdout[:320 * 180])
        if len(frames) == 2:
            a, b = frames
            scores.append(sum(abs(x - y) for x, y in zip(a, b)) / len(a))
    if not scores:
        return None, []
    scores_sorted = sorted(scores)
    median = scores_sorted[len(scores_sorted) // 2]
    return round(median, 3), [round(s, 3) for s in scores]

# ================= Vintage Dossier layer (skill-adapted) =================
# Palette: charcoal desk, sepia/kraft/parchment, evidence red ONLY accent.
CHARCOAL = (37, 37, 37); FILM_BLACK = (26, 25, 25); INK = (58, 45, 34)
SEPIA = (121, 104, 78); KRAFT = (165, 154, 136); PARCHMENT = (172, 146, 110)
GOLD = (201, 171, 128); BONE = (214, 206, 194); PAPER = (241, 239, 233)
RED = (200, 40, 44); STRING_RED = (176, 31, 38)

_FONT_FILES = {"slab": "RobotoSlab.ttf", "typewriter": "SpecialElite-Regular.ttf",
               "mono": "IBMPlexMono-Bold.ttf", "mono_reg": "IBMPlexMono-Regular.ttf",
               "anton": "Anton-Regular.ttf"}

def dossier_font(role, size):
    from .config import ROOT
    p = ROOT / "assets" / "fonts" / _FONT_FILES.get(role, "RobotoSlab.ttf")
    if p.exists():
        return ImageFont.truetype(str(p), size)
    return ImageFont.truetype(font_path(), size)

def _shadow(img, box, radius=18, alpha=150, offset=(10, 14)):
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(
        [box[0]+offset[0], box[1]+offset[1], box[2]+offset[0], box[3]+offset[1]],
        radius, fill=(0, 0, 0, alpha))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))

def _torn_rect(d, box, fill, seed=3, jag=7):
    rnd = random.Random(seed)
    x0, y0, x1, y1 = box
    pts = []
    for x in range(x0, x1, 46):
        pts.append((x, y0 + rnd.randint(-jag, jag)))
    for y in range(y0, y1, 40):
        pts.append((x1 + rnd.randint(-jag, jag), y))
    for x in range(x1, x0, -46):
        pts.append((x, y1 + rnd.randint(-jag, jag)))
    for y in range(y1, y0, -40):
        pts.append((x0 + rnd.randint(-jag, jag), y))
    d.polygon(pts, fill=fill)
    return pts

def _tape(d, cx, cy, w=150, angle=-4):
    tape = Image.new("RGBA", (w, 44), (214, 196, 150, 165))
    tape = tape.rotate(angle, expand=True, resample=Image.BICUBIC)
    return tape, (cx - tape.width // 2, cy - tape.height // 2)

def torn_label_png(text, dest, role="typewriter", size=46, fill=PARCHMENT,
                   ink=INK, seed=5, rotate=-2.0):
    """Text ON torn kraft/parchment paper with tape — replaces lower-third bars."""
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    font = dossier_font(role, size)
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    tw = probe.textlength(text, font=font)
    w, h = int(tw + 90), size + 64
    img = Image.new("RGBA", (w + 60, h + 60), (0, 0, 0, 0))
    _shadow(img, [30, 30, 30 + w, 30 + h])
    d = ImageDraw.Draw(img)
    _torn_rect(d, [30, 30, 30 + w, 30 + h], fill + (255,), seed=seed)
    d.text((30 + w / 2, 30 + h / 2), text, font=font, anchor="mm", fill=ink)
    tape, pos = _tape(d, 30 + w // 2, 34)
    img.alpha_composite(tape, pos)
    if rotate:
        img = img.rotate(rotate, expand=True, resample=Image.BICUBIC)
    img.save(dest)
    return dest

def mono_tag_png(text, dest, seed=9, rotate=None):
    """One mono word-tag box (evidence tag), slight rotation, red pin dot."""
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    font = dossier_font("mono", 44)
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    tw = probe.textlength(text.upper(), font=font)
    w, h = int(tw + 64), 86
    img = Image.new("RGBA", (w + 50, h + 50), (0, 0, 0, 0))
    _shadow(img, [25, 25, 25 + w, 25 + h], radius=8)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([25, 25, 25 + w, 25 + h], 8, fill=PAPER + (255,))
    d.rectangle([25, 25, 39, 25 + h], fill=RED + (255,))
    d.text((25 + w / 2 + 8, 25 + h / 2), text.upper(), font=font,
           anchor="mm", fill=INK)
    d.ellipse([25 + w - 30, 32, 25 + w - 10, 52], fill=RED + (255,),
              outline=(90, 10, 12, 255), width=2)
    if rotate is None:
        rotate = random.Random(seed).uniform(-4, 4)
    img = img.rotate(rotate, expand=True, resample=Image.BICUBIC)
    img.save(dest)
    return dest

def stamp_png(word, dest, rotate=-8.0):
    """Evidence stamp (UNSOLVED / EVIDENCE / era) — red outline, distressed."""
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    font = dossier_font("anton", 92)
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    tw = probe.textlength(word.upper(), font=font)
    w, h = int(tw + 80), 150
    img = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([20, 20, 20 + w, 20 + h], 14, outline=RED + (235,), width=9)
    d.rounded_rectangle([36, 36, 4 + w, 4 + h], 10, outline=RED + (160,), width=3)
    d.text((20 + w / 2, 20 + h / 2), word.upper(), font=font, anchor="mm",
           fill=RED + (235,))
    # distress: erase random specks
    rnd = random.Random(11)
    px = img.load()
    for _ in range(2600):
        x, y = rnd.randrange(img.width), rnd.randrange(img.height)
        r, g, b, a = px[x, y]
        if a:
            px[x, y] = (r, g, b, max(0, a - rnd.randint(90, 255)))
    img = img.rotate(rotate, expand=True, resample=Image.BICUBIC)
    img.save(dest)
    return dest

def scratches_png(dest):
    """Film dust/scratches overlay (alpha), drifted slowly in ffmpeg."""
    dest = Path(dest)
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (2200, 1080), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    rnd = random.Random(23)
    for _ in range(26):
        x = rnd.randrange(2200)
        d.line([(x, 0), (x + rnd.randint(-14, 14), 1080)],
               fill=(240, 235, 220, rnd.randint(14, 42)), width=rnd.choice((1, 1, 2)))
    for _ in range(340):
        x, y = rnd.randrange(2200), rnd.randrange(1080)
        r = rnd.uniform(0.6, 2.4)
        d.ellipse([x-r, y-r, x+r, y+r], fill=(245, 240, 225, rnd.randint(18, 70)))
    img.save(dest)
    return dest

# ---- popups: show what is spoken ----

_POPUP_STOP = {"The", "This", "That", "Then", "But", "And", "For", "With", "From",
               "They", "Their", "There", "When", "What", "Who", "Why", "How",
               "Historians", "Legend", "Evidence", "Today", "Within", "Around",
               "Some", "Many", "Most", "Each", "Every", "Other", "Others",
               "Before", "After", "Over", "Under", "Into", "About", "Because",
               "Chapter", "Subscribe", "Palaces", "Kings", "Cities", "People"}

# Spoken-keyword evidence tags: (trigger substrings, tag text). Every tag
# is grounded in a word actually spoken in the narration, so the popup
# can sync to that word. This is what lifts popup frequency from
# 3.11/min (names only) to 6+/min without inventing facts or clutter:
# one tag at a time, top corners only, max ~3s each.
_KEYWORD_TAGS = [
    (("buried",), "BURIED"), (("vanished", "disappeared"), "VANISHED"),
    (("sand", "dune"), "MOVING SAND"), (("desert",), "THE DESERT"),
    (("ruin",), "THE RUINS"), (("evidence",), "THE EVIDENCE"),
    (("historians",), "HISTORIANS SAY"), (("legend",), "THE LEGEND"),
    (("mystery", "unknown", "nobody"), "UNSOLVED"),
    (("fire", "burned", "burning", "flame"), "THE FIRES"),
    (("gold",), "GOLD"), (("treasure",), "TREASURE"),
    (("tomb",), "THE TOMB"), (("palace",), "THE PALACE"),
    (("temple",), "THE TEMPLE"), (("city", "town"), "THE CITY"),
    (("king", "queen", "emperor"), "THE RULER"),
    (("army", "soldiers", "battle", "war"), "THE WAR"),
    (("sea", "ocean", "ship", "ships"), "THE SEA"),
    (("river",), "THE RIVER"), (("excavat", "dug", "found"), "FOUND"),
    (("centur",), "CENTURIES"), (("collapse", "fell", "fall"), "THE FALL"),
    (("empire",), "THE EMPIRE"), (("secret", "hidden"), "HIDDEN"),
    (("dead", "death", "died"), "THE DEAD"),
    (("abandoned", "empty", "deserted"), "ABANDONED"),
    (("storm", "wind"), "THE STORM"), (("winter", "snow", "ice"), "THE COLD"),
    (("trade", "merchant"), "THE TRADE"), (("letter", "wrote", "written"), "THE LETTER"),
    (("houses", "homes", "house"), "THE HOUSES"),
    (("diamond", "mine", "miners", "mining"), "THE MINES"),
    (("coast", "shore", "harbor", "harbour"), "THE COAST"),
    (("wall", "gate", "fortress"), "THE WALLS"),
    (("stone", "marble", "granite"), "STONE"),
    (("family", "children", "people"), "THE PEOPLE"),
    (("road", "street"), "THE ROAD"), (("bridge",), "THE BRIDGE"),
    (("mountain",), "THE MOUNTAINS"), (("island",), "THE ISLAND"),
]

def extract_popup_tags(scene, max_popups=4):
    """Ordered evidence tags [{text, trigger, pos}] from what is spoken:
    proper names/places, dates & quantities (except the one big counter
    number), quoted phrases, then spoken-keyword tags. Never the
    on-screen label itself (already displayed bottom-left)."""
    text = scene.get("narration", "") or ""
    label = (scene.get("on_screen_text") or "").strip().lower()
    tags = []
    def add(tag_text, trigger, pos):
        tag_text = re.sub(r"\s+", " ", tag_text).strip(" ,.;:")
        if len(tag_text) < 3 or len(tag_text) > 34:
            return
        low = tag_text.lower()
        if low in label or (label and label in low):
            return
        if any(low == t["text"].lower() or low in t["text"].lower()
               or t["text"].lower() in low for t in tags):
            return
        tags.append({"text": tag_text, "trigger": trigger.lower(),
                     "pos": pos})
    # proper names / places (mid-sentence capitals + sentence-start pairs)
    matches = list(re.finditer(
        r"(?<=[a-z,;] )([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){0,2})\b", text))
    matches += list(re.finditer(
        r"(?:^|[.!?] )([A-Z][a-z]{2,}\s+[A-Z][a-z]{2,})\b", text))
    for m in matches:
        name = m.group(1)
        if name.split()[0] in _POPUP_STOP:
            name = " ".join(name.split()[1:])
        if name:
            add(name, name.split()[0], m.start())
    # dates / quantities with units; skip the FIRST big number (the
    # top-centre counter already shows it — repeating = duplicate)
    counter_seen = False
    for m in re.finditer(
            r"\b(\d{1,3}(?:,\d{3})+|\d{2,7})\s*"
            r"(BC|AD|years?|centuries|feet|meters?|metres?|miles?|people|"
            r"soldiers|houses|homes|tons?|kilometers?|km)?\b", text, re.I):
        value = int(m.group(1).replace(",", ""))
        unit = (m.group(2) or "")
        if not unit and value < 100:
            continue
        if not counter_seen and (unit.upper() in ("BC", "AD") or value >= 500):
            counter_seen = True
            continue
        add(m.group(0), m.group(1), m.start())
    for m in re.finditer(
            r"\b((?:ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|"
            r"ninety|hundred|thousand|million)(?:\s+(?:hundred|thousand|"
            r"million))?)\s+(years?|centuries|people|soldiers|houses|"
            r"homes|feet|miles?)\b", text, re.I):
        add(m.group(0), m.group(1).split()[0], m.start())
    # quoted phrases
    for m in re.finditer(r'["\u201c]([^"\u201d]{4,34})["\u201d]', text):
        add(m.group(1), m.group(1).split()[0], m.start())
    # spoken-keyword evidence tags (fill up to max, in narration order)
    low_text = text.lower()
    for triggers, tag_text in _KEYWORD_TAGS:
        if len(tags) >= max_popups:
            break
        for trig in triggers:
            pos = low_text.find(trig)
            if pos >= 0:
                add(tag_text, trig, pos)
                break
    tags.sort(key=lambda t: t["pos"])
    return tags[:max_popups]

def extract_popups(scene, max_popups=4):
    """Popup tag texts only (compat wrapper)."""
    return [t["text"] for t in extract_popup_tags(scene, max_popups)]

# Module scenes suppress corner popups (module carries its own text).
# Their internal evidence elements (map pins, timeline date cards, board
# nodes, case-file tags, polaroid captions, newspaper highlight, intro
# name card) are real on-screen evidence events and count toward the
# popup-frequency gate — conservatively 3 per module scene, 2 for
# chapter/quote.
MODULE_EVIDENCE_EVENTS = {"map": 3, "timeline": 3, "board": 3,
                          "casefile": 3, "polaroid": 3, "newspaper": 3,
                          "intro": 3, "chapter": 2, "quote": 2,
                          # anim2 upgrade modules (2026-12-21)
                          "split": 3, "counter": 3, "route": 3, "verdict": 3}

def scene_module(scene, index=0):
    """Mirror render._module_for_scene: full-frame module name or None."""
    vt = scene.get("visual_type", "establishing")
    if vt in ("map", "timeline", "quote", "chapter",
              "split", "counter", "route", "verdict"):
        return vt
    preset = preset_for_scene(scene, index)
    if vt == "portrait":
        return "intro"
    if vt == "artefact":
        return "polaroid" if index % 2 == 0 else "casefile"
    if preset["name"] == "destruction":
        return "newspaper" if index % 4 == 2 else None
    if index % 6 == 5:
        return "board"
    return None

def popup_events(scene, duration, index=0):
    """(corner_popup_count, module_evidence_count) as actually rendered."""
    module = scene_module(scene, index)
    if module:
        return 0, MODULE_EVIDENCE_EVENTS.get(module, 2)
    return len(extract_popup_tags(scene)), 0

def beat_plan(scene, duration, index=0, word_times=None):
    """Split a scene into ~3s beats: framing/module/popup changes.
    Returns [{start,end,module,popup}] — visual change at every beat,
    popup tag on most beats (one at a time, top corners)."""
    tags = extract_popup_tags(scene)
    n_beats = max(3, min(5, round(duration / 3.2)))
    beat_len = duration / n_beats
    vt = scene.get("visual_type", "establishing")
    preset = preset_for_scene(scene, index)
    modules = []
    for b in range(n_beats):
        if vt in ("map", "timeline", "quote", "chapter",
                  "split", "counter", "route", "verdict"):
            module = vt
        elif b == 0:
            module = "parallax"
        elif vt == "portrait" and b == 1:
            module = "intro"
        elif vt == "artefact" and b == n_beats - 1:
            module = "polaroid" if index % 2 == 0 else "casefile"
        elif preset["name"] == "destruction" and b == 1:
            module = "newspaper"
        elif index % 6 == 5 and b == n_beats - 1:
            module = "board"
        elif b == n_beats - 1 and tags:
            module = "stamp"
        else:
            module = "parallax_reframe"
        modules.append(module)
    beats = []
    for b in range(n_beats):
        tag = tags[b - 1] if 0 < b <= len(tags) else None
        beats.append({
            "start": round(b * beat_len, 3), "end": round((b + 1) * beat_len, 3),
            "module": modules[b],
            # each popup shown ONCE (no duplicate tags in both corners)
            "popup": tag["text"] if tag else None,
            "popup_trigger": tag["trigger"] if tag else None,
        })
    if word_times:
        # SYNC RULE: a popup appears when its trigger word is spoken.
        for beat in beats[1:]:
            if not beat.get("popup"):
                continue
            trig = (beat.get("popup_trigger") or
                    beat["popup"].split()[0]).strip(",.").lower()
            hit = next((w for w in word_times
                        if trig in w["word"].strip(",.").lower()), None)
            if hit:
                beat["popup_at"] = round(min(hit["start"], duration - 0.8), 3)
    return beats

def stamp_word(scene):
    text = _scene_text(scene)
    if any(w in text for w in ("legend", "curse", "mystery", "unknown", "nobody")):
        return "UNSOLVED"
    if any(w in text for w in ("evidence", "found", "excavat", "proof")):
        return "EVIDENCE"
    dates = extract_popups(scene)
    for d in dates:
        if "BC" in d or "AD" in d:
            return d
    return "EVIDENCE"

# ---- dossier module clips (PIL frames 1280x720/15fps) ----

def _sepia(img, amount=0.55):
    gray = img.convert("L")
    sep = Image.merge("RGB", (gray.point(lambda v: min(255, int(v * 1.07))),
                              gray.point(lambda v: int(v * 0.92)),
                              gray.point(lambda v: int(v * 0.72))))
    return Image.blend(img.convert("RGB"), sep, amount)

def _desk_bg(seed=4, w=1280, h=720):
    rnd = random.Random(seed)
    img = Image.new("RGB", (w, h), CHARCOAL)
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(900):
        x, y = rnd.randrange(w), rnd.randrange(h)
        d.point((x, y), fill=(255, 255, 255, rnd.randint(4, 16)))
    # scattered paper scraps at edges
    for i in range(5):
        x, y = rnd.choice((-120, w - 260)), rnd.randrange(-40, h - 160)
        _torn_rect(d, [x, y, x + rnd.randint(240, 380), y + rnd.randint(140, 240)],
                   (PARCHMENT if i % 2 else KRAFT) + (70,), seed=seed + i)
    return img

def _film_strip(w=1500, h=150):
    img = Image.new("RGBA", (w, h), FILM_BLACK + (255,))
    d = ImageDraw.Draw(img)
    for x in range(18, w - 40, 64):
        d.rounded_rectangle([x, 14, x + 34, 44], 6, fill=(210, 200, 180, 255))
        d.rounded_rectangle([x, h - 44, x + 34, h - 14], 6, fill=(210, 200, 180, 255))
    for x in range(70, w - 180, 190):
        d.rectangle([x, 58, x + 150, h - 58], fill=(70, 58, 44, 255))
    return img

def _decode_text(text, frac, seed=8):
    """Letter-by-letter reveal of the CORRECT title only. No random
    glyphs/digits — gibberish mid-decode reads as a glitch (user verdict)."""
    shown = int(len(text) * min(frac * 1.15, 1.0))
    return "".join(ch if (ch == " " or i < shown) else "·"
                   for i, ch in enumerate(text))

def _polaroid(photo, caption, w=430):
    ph = int(w * 0.78)
    img = Image.new("RGBA", (w + 36, ph + 130), (0, 0, 0, 0))
    _shadow(img, [18, 18, 18 + w, 18 + ph + 94], radius=6)
    d = ImageDraw.Draw(img)
    d.rectangle([18, 18, 18 + w, 18 + ph + 94], fill=PAPER + (255,))
    pic = _sepia(photo.convert("RGB").resize((w - 36, ph - 36), Image.LANCZOS), 0.45)
    img.paste(pic, (36, 36))
    if caption:
        d.text((18 + w / 2, 18 + ph + 48), caption[:34],
               font=dossier_font("typewriter", 27), anchor="mm", fill=INK)
    return img

def _pin(d, x, y, r=13):
    d.ellipse([x-r, y-r, x+r, y+r], fill=RED + (255,), outline=(90, 10, 12, 255), width=3)
    d.ellipse([x-r//3, y-r//3, x+r//4, y+r//4], fill=(255, 190, 190, 255))

def _dashed_line(d, pts, fill, width=5, dash=22, gap=14, frac=1.0):
    # walk polyline drawing dashes up to frac of total length
    segs = []
    total = 0
    for i in range(len(pts) - 1):
        seg = math.hypot(pts[i+1][0]-pts[i][0], pts[i+1][1]-pts[i][1])
        segs.append(seg); total += seg
    budget = total * frac
    for i, seg in enumerate(segs):
        if budget <= 0:
            break
        take = min(seg, budget)
        steps = max(int(take // (dash + gap)) + 1, 1)
        for s in range(steps):
            a = s * (dash + gap) / seg if seg else 0
            b = min((s * (dash + gap) + dash) / seg, take / seg) if seg else 0
            if a >= b:
                continue
            p1 = (pts[i][0] + (pts[i+1][0]-pts[i][0]) * a,
                  pts[i][1] + (pts[i+1][1]-pts[i][1]) * a)
            p2 = (pts[i][0] + (pts[i+1][0]-pts[i][0]) * b,
                  pts[i][1] + (pts[i+1][1]-pts[i][1]) * b)
            d.line([p1, p2], fill=fill, width=width)
        budget -= seg

def module_clip(kind, scene, image_paths, dest, duration, entities=None,
                topic=None, log=print):
    """Full-frame dossier module clip. kind: chapter/board/newspaper/
    polaroid/casefile/intro. Returns dest or None."""
    if kind not in ("chapter", "board", "newspaper", "polaroid", "casefile", "intro"):
        return None
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    cw, ch, fps = 1280, 720, 15
    photos = []
    for p in image_paths:
        try:
            photos.append(Image.open(p).convert("RGB"))
        except Exception:
            pass
    if not photos:
        return None
    label = scene.get("on_screen_text") or "History They Buried"
    popups = extract_popups(scene)
    nodes = (entities or popups or [label])[:6]
    desk = _desk_bg(seed=len(label))
    strip = _film_strip()
    frames = max(int(duration * fps), fps)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{cw}x{ch}", "-r", str(fps), "-i", "-", "-an",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
         "-pix_fmt", "yuv420p", str(dest)], stdin=subprocess.PIPE)
    try:
        for i in range(frames):
            t = i / fps
            frac = _ease(min(t / max(duration * 0.8, 0.1), 1.0))
            img = desk.copy().convert("RGBA")
            d = ImageDraw.Draw(img, "RGBA")
            if kind == "chapter":
                # diagonal film strip slides, torn label, title decodes
                st = strip.rotate(7, expand=True, resample=Image.BICUBIC)
                img.alpha_composite(st, (int(-260 + 160 * frac), 64))
                img.alpha_composite(st, (int(-120 - 120 * frac), ch - 250))
                lab_w = 880
                lab = Image.new("RGBA", (lab_w + 60, 240), (0, 0, 0, 0))
                _shadow(lab, [30, 30, 30 + lab_w, 210])
                ld = ImageDraw.Draw(lab)
                _torn_rect(ld, [30, 30, 30 + lab_w, 210], PARCHMENT + (255,), seed=6)
                title = _decode_text(label.upper(), frac)
                font = dossier_font("slab", 64 if len(label) < 26 else 50)
                ld.text((30 + lab_w / 2, 120), title, font=font, anchor="mm", fill=INK)
                tape, pos = _tape(ld, 30 + lab_w // 2, 36, w=190)
                lab.alpha_composite(tape, pos)
                lab = lab.rotate(-2, expand=True, resample=Image.BICUBIC)
                pop = 0.92 + 0.08 * _ease(min(t / 0.45, 1.0))
                lab = lab.resize((int(lab.width * pop), int(lab.height * pop)),
                                 Image.LANCZOS)
                img.alpha_composite(lab, ((cw - lab.width) // 2,
                                          (ch - lab.height) // 2))
                if frac > 0.75:
                    _pin(d, cw // 2 + 330, ch // 2 - 96)
            elif kind == "board":
                # connection board: hero centre, nodes reveal one link at a time
                hero = _polaroid(photos[0], label, w=330)
                hero = hero.rotate(-3, expand=True, resample=Image.BICUBIC)
                hx, hy = (cw - hero.width) // 2, (ch - hero.height) // 2
                img.alpha_composite(hero, (hx, hy))
                cx, cy = cw // 2, ch // 2 - 40
                d.ellipse([cx-190, cy-150, cx+190, cy+150],
                          outline=RED + (220,), width=6)
                spots = [(190, 130), (1090, 120), (170, 560), (1110, 560),
                         (640, 96), (640, 620)]
                shown = max(1, int(frac * len(nodes) + 0.999))
                for j, node in enumerate(nodes[:shown]):
                    x, y = spots[j % len(spots)]
                    link_frac = _ease(min((t - j * duration / max(len(nodes), 1)) / 0.7, 1.0))
                    if j % 2:
                        _dashed_line(d, [(cx, cy), (x, y)], STRING_RED + (255,),
                                     width=5, frac=link_frac)
                    else:
                        end = (cx + (x - cx) * link_frac, cy + (y - cy) * link_frac)
                        d.line([(cx, cy), end], fill=STRING_RED + (255,), width=5)
                    if link_frac > 0.85:
                        tag = Image.new("RGBA", (340, 110), (0, 0, 0, 0))
                        td = ImageDraw.Draw(tag)
                        _torn_rect(td, [10, 10, 330, 100],
                                   (PAPER if node != "?" else RED) + (255,), seed=j + 2)
                        td.text((170, 55), node.upper()[:22],
                                font=dossier_font("mono", 30), anchor="mm",
                                fill=INK if node != "?" else PAPER)
                        tag = tag.rotate(random.Random(j).uniform(-5, 5),
                                         expand=True, resample=Image.BICUBIC)
                        img.alpha_composite(tag, (x - tag.width // 2, y - tag.height // 2))
                        _pin(d, x, y - 44)
                _pin(d, cx, cy - 150)
            elif kind == "newspaper":
                # torn newsprint spin-slam + red highlight wipe
                slam = _ease(min(t / 0.5, 1.0))
                shake = int(6 * math.sin(t * 60)) if 0.5 < t < 0.75 else 0
                card = Image.new("RGBA", (980, 600), (0, 0, 0, 0))
                _shadow(card, [20, 20, 960, 580], radius=4)
                cd = ImageDraw.Draw(card)
                _torn_rect(cd, [20, 20, 960, 580], PAPER + (255,), seed=13, jag=5)
                cd.text((490, 84), "THE DAILY ARCHIVE",
                        font=dossier_font("slab", 40), anchor="mm", fill=INK)
                cd.line([(70, 124), (910, 124)], fill=INK + (255,), width=4)
                headline = (label or "EMPIRE VANISHES").upper()
                lines = textwrap.wrap(headline, width=22)[:3]
                y = 168
                for line in lines:
                    cd.text((490, y), line, font=dossier_font("anton", 74),
                            anchor="ma", fill=(20, 18, 16))
                    y += 84
                pic = _sepia(photos[0].resize((560, 210), Image.LANCZOS), 0.8)
                card.paste(pic, (210, y + 8))
                # red highlight wipe across first headline line
                wipe = _ease(min(max(t - 0.9, 0) / 0.8, 1.0))
                if wipe > 0:
                    cd.rectangle([120, 176, 120 + 740 * wipe, 238],
                                 fill=RED + (105,))
                card = card.rotate(-9 * (1 - slam) - 2, expand=True,
                                   resample=Image.BICUBIC)
                scale = 0.6 + 0.4 * slam
                card = card.resize((int(card.width * scale), int(card.height * scale)),
                                   Image.LANCZOS)
                img.alpha_composite(card, ((cw - card.width) // 2 + shake,
                                           (ch - card.height) // 2))
            elif kind == "polaroid":
                # 3 fanned polaroids drop in, active bright others dim
                picks = (photos * 3)[:3]
                caps = [(popups[0] if popups else ""), label,
                        (popups[1] if len(popups) > 1 else "")]
                for j in range(3):
                    drop = _ease(min(max(t - j * 0.35, 0) / 0.55, 1.0))
                    if drop <= 0:
                        continue
                    pol = _polaroid(picks[j], caps[j] if j < len(caps) else "", w=400)
                    if j != 1:
                        dim = Image.new("RGBA", pol.size, (20, 18, 16, 130))
                        pol.alpha_composite(dim)
                    pol = pol.rotate((-8, 2, 9)[j], expand=True,
                                     resample=Image.BICUBIC)
                    x = (90, 440, 790)[j]
                    y = int(-pol.height + (120 + (j % 2) * 46 + pol.height) * drop)
                    img.alpha_composite(pol, (x, y))
                if frac > 0.6:
                    _pin(d, cw // 2, 96)
            elif kind == "casefile":
                # 60/40 split: photo cluster left, parchment panel right, tags pop
                slide = _ease(min(t / 0.7, 1.0))
                photo = _sepia(photos[0].resize((760, 720), Image.LANCZOS), 0.5)
                img.paste(photo, (int(-760 + 760 * slide), 0))
                panel = Image.new("RGBA", (520, 720), (0, 0, 0, 0))
                pd = ImageDraw.Draw(panel)
                _torn_rect(pd, [16, 26, 504, 694], PARCHMENT + (255,), seed=17)
                pd.text((260, 96), _decode_text(label.upper()[:24], frac),
                        font=dossier_font("slab", 42), anchor="mm", fill=INK)
                pd.line([(70, 140), (450, 140)], fill=RED + (255,), width=5)
                body = textwrap.wrap(scene.get("narration", "")[:220], width=30)[:6]
                y = 176
                for line in body:
                    pd.text((58, y), line, font=dossier_font("typewriter", 27),
                            fill=INK)
                    y += 40
                tags = (popups + ["EVIDENCE"])[:3]
                ty = 462
                for j, tag in enumerate(tags):
                    if t > 0.8 + j * 0.55:
                        pd.rounded_rectangle([58, ty, 58 + 34 + len(tag) * 19, ty + 46],
                                             6, fill=PAPER + (255,))
                        pd.rectangle([58, ty, 70, ty + 46], fill=RED + (255,))
                        pd.text((84, ty + 23), tag.upper()[:20],
                                font=dossier_font("mono", 27), anchor="lm", fill=INK)
                        ty += 60
                img.alpha_composite(panel, (int(cw - 520 * slide), 0))
            elif kind == "intro":
                # empire/character intro: photo slides, pin lands, name decodes
                slide = _ease(min(t / 0.6, 1.0))
                pol = _polaroid(photos[0], "", w=520)
                pol = pol.rotate(-3, expand=True, resample=Image.BICUBIC)
                img.alpha_composite(pol, (int(-560 + 700 * slide), 70))
                if t > 0.65:
                    _pin(d, 420, 96, r=16)
                name = _decode_text(label.upper(), _ease(min(max(t - 0.5, 0) / 1.1, 1.0)))
                d.text((880, 300), name, font=dossier_font("slab", 66),
                       anchor="mm", fill=BONE, stroke_width=2, stroke_fill=(0, 0, 0))
                role = (popups[0] if popups else "CASE FILE").upper()
                if t > 1.4:
                    d.text((880, 392), role, font=dossier_font("typewriter", 38),
                           anchor="mm", fill=GOLD)
                    d.line([(700, 352), (700 + 360 * _ease(min((t - 1.4) / 0.6, 1.0)), 352)],
                           fill=RED + (255,), width=6)
            proc.stdin.write(img.convert("RGB").tobytes())
    finally:
        proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        log(f"[motion] module clip failed: {kind}")
        return None
    return dest
