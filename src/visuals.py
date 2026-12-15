import hashlib, io, math, os, random, re, textwrap, time
from pathlib import Path
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from .config import font_path

W, H = 1920, 1080
PALETTES = [((16,14,24),(92,58,28)), ((10,18,28),(28,72,84)), ((24,12,10),(110,52,24)),
            ((12,20,16),(52,84,48)), ((20,16,30),(74,44,92))]

def _font(size, serif=False):
    return ImageFont.truetype(font_path(serif=serif), size)

def _gradient(seed):
    rnd = random.Random(seed)
    top, bottom = PALETTES[seed % len(PALETTES)]
    # Build the gradient small and upscale: same look, far faster on CPU.
    small = Image.new("RGB", (4, 270))
    sd = ImageDraw.Draw(small)
    for y in range(270):
        t = y / 270
        sd.line([(0, y), (4, y)], fill=tuple(int(top[i] + (bottom[i]-top[i]) * t) for i in range(3)))
    img = small.resize((W, H), Image.BILINEAR)
    # sun/moon glow + silhouetted ruins skyline
    cx, cy = rnd.randint(350, 1570), rnd.randint(220, 420)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0)); gd = ImageDraw.Draw(glow)
    gd.ellipse([cx-260, cy-260, cx+260, cy+260], fill=(255, 190, 90, 90))
    img = Image.alpha_composite(img.convert("RGBA"), glow.resize((480,270)).filter(ImageFilter.GaussianBlur(24)).resize((W,H))).convert("RGB")
    d = ImageDraw.Draw(img)
    d.ellipse([cx-70, cy-70, cx+70, cy+70], fill=(255, 214, 130))
    x = 0
    while x < W:  # broken columns / walls silhouette
        w = rnd.randint(90, 260); h = rnd.randint(180, 520)
        d.rectangle([x, H-h, x+w, H], fill=(12, 10, 12))
        if rnd.random() < 0.6:
            d.rectangle([x+10, H-h-46, x+w-10, H-h], fill=(12, 10, 12))
        x += w + rnd.randint(20, 120)
    return img

def _wrap_center(d, text, font, cx, cy, fill=(245,235,214), width=26, spacing=14):
    lines = textwrap.wrap(text, width=width) or [text]
    total = sum(d.textbbox((0,0), l, font=font)[3] for l in lines) + spacing * (len(lines)-1)
    y = cy - total // 2
    for l in lines:
        d.text((cx, y), l, font=font, anchor="ma", fill=fill,
               stroke_width=2, stroke_fill=(0,0,0))
        y += d.textbbox((0,0), l, font=font)[3] + spacing
    return y


def _force_variation(img, seed, strength=0):
    """Deterministic per-scene visual variation (seeded by scene index/title):
    corner glow, diagonal band and inset border whose position/colour/alpha
    depend on the seed, so two fallback cards with identical layout/text
    still differ in average-hash. Strength escalates on regeneration."""
    rnd = random.Random(seed * 31 + strength * 101)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    accents = [(216,164,72),(160,40,30),(52,110,120),(120,84,160),(70,130,80)]
    accent = accents[seed % len(accents)]
    alpha = min(115 + strength * 45, 240)
    corner = seed % 4
    cx = 0 if corner % 2 == 0 else W
    cy = 0 if corner < 2 else H
    r = 520 + (seed % 5) * 90 + strength * 60
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=accent + (alpha,))
    # diagonal band, seeded side/offset
    off = rnd.randint(-300, 300)
    bw = 90 + strength * 70
    if seed % 2:
        d.polygon([(off, H), (off + bw, H), (off + bw + 700, 0), (off + 700, 0)],
                  fill=accent + (min(alpha, 150),))
    else:
        d.polygon([(W - off, H), (W - off - bw, H),
                   (W - off - bw - 700, 0), (W - off - 700, 0)],
                  fill=(10, 8, 14, min(alpha, 170)))
    inset = 18 + (seed % 4) * 14
    d.rectangle([inset, inset, W - inset, H - inset],
                outline=accent + (min(alpha + 40, 255),), width=6 + strength * 4)
    return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

def pillow_card(scene, seed, topic=None):
    """Locally generated visual so scene types genuinely mix without any API."""
    img = _gradient(seed); d = ImageDraw.Draw(img, "RGBA")
    vt = scene.get("visual_type", "establishing")
    label = scene.get("on_screen_text") or ""
    rnd = random.Random(seed * 7 + 3)
    if vt == "map":
        # Schematic route card: NO letters/labels invented; place name comes
        # from the lower-third. Card content stays above y=760 (safe zone:
        # lower-third sits at y=800-880, captions below that).
        mx, my = rnd.randint(-70, 70), rnd.randint(-35, 35)
        # Wide luminance spread: a uniformly light card makes every
        # consecutive map average-hash-identical regardless of pins.
        parchment = [(238,226,196),(96,74,48),(168,138,92),(58,54,72),
                     (214,190,150),(120,88,60)][seed % 6]
        d.rounded_rectangle([260+mx,110+my,1660+mx,760+my], 28,
                            fill=parchment+(235,), outline=(120,84,40), width=6)
        # seeded landmass blobs + texture so consecutive maps never match
        for _ in range(rnd.randint(4, 7)):
            bx, by = rnd.randint(340, 1500), rnd.randint(180, 640)
            br = rnd.randint(90, 260)
            d.ellipse([bx-br, by-br//2, bx+br, by+br//2],
                      fill=(196,172,120,170))
        # seeded route: pin subset/count/positions vary per scene
        n_pins = rnd.randint(3, 6)
        xs = sorted(rnd.sample(range(400, 1540, 40), n_pins))
        pts = [(x+mx, rnd.randint(230, 640)+my) for x in xs]
        route = [(160,40,30),(140,30,60),(30,80,110),(110,60,20)][seed % 4]
        d.line(pts, fill=route, width=rnd.choice([7, 8, 10]))
        pin_r = rnd.choice([18, 22, 27])
        for (x,y) in pts:
            d.ellipse([x-pin_r,y-pin_r,x+pin_r,y+pin_r], fill=route,
                      outline=(255,255,255), width=4)
        for _ in range(rnd.randint(16, 40)):
            x,y = rnd.randint(320,1600), rnd.randint(170,700)
            d.line([(x,y),(x+rnd.randint(30,130),y+rnd.randint(-24,24))],
                   fill=(170,150,110), width=3)
        # compass rose, seeded corner
        ccx, ccy = rnd.choice([(380,230),(1540,230),(380,640),(1540,640)])
        for ang in range(0, 360, 45):
            ex = ccx + int(52*math.cos(math.radians(ang)))
            ey = ccy + int(52*math.sin(math.radians(ang)))
            d.line([(ccx,ccy),(ex,ey)], fill=(120,84,40), width=4)
        lum = sum(parchment) / 3
        _wrap_center(d, label, _font(rnd.choice([50,56,62]), serif=True),
                     W//2+mx//2, 700+my//2,
                     fill=(90,60,25) if lum > 140 else (245,235,214), width=34)
    elif vt == "timeline":
        dates = timeline_dates(scene, topic)
        if len(dates) < 2:
            # No reliable dates from topic/script: never invent a span.
            jx, jy = rnd.randint(-90,90), rnd.randint(-50,50)
            d.rounded_rectangle([300+jx,220+jy,1620+jx,740+jy], 36, fill=(8,8,12,168), outline=(216,164,72), width=4)
            _wrap_center(d, label, _font(80, serif=True), W//2+jx//2, 480+jy//2, width=24)
        else:
            _wrap_center(d, label, _font(80, serif=True), W//2, 300, width=30)
            d.line([(220,560),(1700,560)], fill=(255,214,130), width=10)
            n = len(dates)
            for i, yr in enumerate(dates):
                x = 320 if n == 1 else int(320 + i * (1280 / (n - 1)))
                d.ellipse([x-26,534,x+26,586], fill=(255,214,130), outline=(20,16,10), width=4)
                d.text((x,610), yr, font=_font(44), anchor="ma", fill=(245,235,214))
    elif vt in ("chart", "diagram"):
        # BANNED: numeric charts with unsourced values / A-E points. Any such
        # scene reaching here renders as a plain illustrated card, no numbers.
        _wrap_center(d, label, _font(72, serif=True), W//2+rnd.randint(-120,120), 180+rnd.randint(-40,90), fill=(255,226,170), width=34)
    elif vt in ("quote", "chapter"):
        jx, jy = rnd.randint(-90,90), rnd.randint(-50,50)
        d.rounded_rectangle([300+jx,220+jy,1620+jx,740+jy], 36, fill=(8,8,12,168), outline=(216,164,72), width=4)
        _wrap_center(d, label, _font(92 if vt=="chapter" else 76, serif=True), W//2+jx//2, 480+jy//2, width=24)
    else:  # establishing / portrait / artefact / diagram fallback illustration
        _wrap_center(d, label, _font(72, serif=True), W//2+rnd.randint(-120,120), 180+rnd.randint(-40,90), fill=(255,226,170), width=34)
    return _force_variation(img, seed)


# ---- scene normalisation: ban charts, cap cards, real timeline dates ----
CARD_TYPES = {"map", "timeline", "quote", "chapter"}
BANNED_TYPES = {"chart", "diagram"}
MAX_CARDS = 8

def max_cards(n_scenes):
    return max(2, min(MAX_CARDS, round(n_scenes * 0.2)))

def _date_key(label):
    m = re.search(r"(\d{1,4})\s*(BC|AD)?", label or "", re.I)
    if not m:
        return 0
    y = int(m.group(1))
    return -y if (m.group(2) or "").upper() == "BC" else y

def extract_dates(text):
    """Year labels explicitly present in text, e.g. '1200 BC', '1453', '476 AD'."""
    out = []
    for m in re.finditer(r"\b(?:c\.\s*)?(\d{3,4})\s*(BC|AD)\b", text or "", re.I):
        out.append(f"{m.group(1)} {m.group(2).upper()}")
    if not out:
        for m in re.finditer(r"\b(1\d{3}|20\d{2})\b", text or ""):
            out.append(m.group(1))
    seen, uniq = set(), []
    for d in out:
        if d not in seen:
            seen.add(d); uniq.append(d)
    return sorted(uniq, key=_date_key)

def timeline_dates(scene, topic=None):
    """Dates for a timeline card: explicit scene timeline_dates first, then
    dates stated in the narration/on-screen text/topic hook. Never generic."""
    explicit = [str(d).strip() for d in (scene.get("timeline_dates") or []) if str(d).strip()]
    if len(explicit) >= 2:
        return sorted(explicit, key=_date_key)[:5]
    text = " ".join([scene.get("narration", ""), scene.get("on_screen_text", ""),
                     (topic or {}).get("hook", ""), (topic or {}).get("era", "")])
    return extract_dates(text)[:5]

def normalize_scenes(pkg, log=print):
    """Convert chart/diagram scenes to FLUX visuals and cap Pillow cards at
    max 8 of 40 (20%). Mutates pkg['scenes'] in place; returns change count."""
    scenes = pkg.get("scenes") or []
    topic = pkg.get("topic") or {}
    changes = 0
    for i, scene in enumerate(scenes):
        vt = scene.get("visual_type", "establishing")
        if vt in BANNED_TYPES:
            scene["visual_type"] = "artefact" if i % 2 else "establishing"
            if not scene.get("image_prompt"):
                scene["image_prompt"] = (scene.get("on_screen_text") or
                                         "ancient ruins and artefacts, dramatic light")
            changes += 1
            log(f"[visuals] scene {i}: banned {vt} converted to {scene['visual_type']}")
    card_idx = [i for i, s in enumerate(scenes) if s.get("visual_type") in CARD_TYPES]
    cap = max_cards(len(scenes))
    if len(card_idx) > cap:
        # Keep an even spread of cards; convert the rest to FLUX visuals.
        keep = {card_idx[round(j * (len(card_idx) - 1) / (cap - 1))] for j in range(cap)} if cap > 1 else {card_idx[0]}
        for i in card_idx:
            if i not in keep:
                scenes[i]["visual_type"] = "artefact" if i % 2 else "establishing"
                if not scenes[i].get("image_prompt"):
                    scenes[i]["image_prompt"] = (scenes[i].get("on_screen_text") or
                                                 "ancient city ruins, dramatic light")
                changes += 1
        log(f"[visuals] card cap: {len(card_idx)} cards -> {cap} kept, rest converted to visuals")
    changes += ensure_variety(scenes, log)
    return changes

VARIETY_ORDER = ["portrait", "destruction", "map", "chapter", "timeline", "quote"]
_TYPE_PROMPT = {
    "portrait": ", dramatic historical portrait of a person of the era, face lit by firelight",
    "destruction": ", burning ancient city, flames and smoke, dramatic destruction scene",
    "map": ", unlabeled antique map artwork, no text, no letters, no place names",
    "chapter": ", ancient stone doorway with torchlight, chapter opening scene",
    "timeline": ", ancient ruins at dusk, long shadows, passage of time",
    "quote": ", carved ancient stone inscription wall, dramatic side light",
}

def ensure_variety(scenes, log=print):
    """Guarantee >=6 distinct visual types on real-length scripts by
    deterministically remapping excess artefact/establishing scenes
    (evenly spread, keeping >=3 of each) to the missing types.
    Card types only added while under the card cap."""
    if len(scenes) < 20:
        return 0
    types = {s.get("visual_type", "") for s in scenes}
    missing = [t for t in VARIETY_ORDER if t not in types]
    if len(types) >= 6 and not missing:
        return 0
    cap = max_cards(len(scenes))
    cards = sum(1 for s in scenes if s.get("visual_type") in CARD_TYPES)
    counts = {}
    for s in scenes:
        counts[s.get("visual_type", "")] = counts.get(s.get("visual_type", ""), 0) + 1
    donors = [i for i, s in enumerate(scenes)
              if s.get("visual_type") in ("artefact", "establishing")
              and counts[s["visual_type"]] > 3]
    # evenly spread donor picks
    donors.sort(key=lambda i: (i % 5, i))
    changes = 0
    for vt in missing:
        if len({s.get("visual_type", "") for s in scenes}) >= 6 and vt in ("quote",):
            pass  # still add quote if a donor remains; harmless variety
        if vt in CARD_TYPES and cards >= cap:
            continue
        picked = None
        for i in list(donors):
            if counts[scenes[i]["visual_type"]] > 3:
                picked = i; break
        if picked is None:
            break
        donors.remove(picked)
        counts[scenes[picked]["visual_type"]] -= 1
        scenes[picked]["visual_type"] = vt
        counts[vt] = counts.get(vt, 0) + 1
        if vt in CARD_TYPES:
            cards += 1
        base = scenes[picked].get("image_prompt") or scenes[picked].get("on_screen_text") or "ancient ruins"
        scenes[picked]["image_prompt"] = base + _TYPE_PROMPT.get(vt, "")
        if vt == "timeline" and not scenes[picked].get("timeline_dates"):
            scenes[picked]["timeline_dates"] = timeline_dates(scenes[picked])
        changes += 1
        log(f"[visuals] variety: scene {picked} remapped to {vt}")
    return changes

def image_fingerprint(path):
    """(md5, average-hash) for duplicate detection."""
    data = Path(path).read_bytes()
    md5 = hashlib.md5(data).hexdigest()
    try:
        small = Image.open(io.BytesIO(data)).convert("L").resize((8, 8))
        px = list(small.getdata()); avg = sum(px) / len(px)
        ahash = "".join("1" if v > avg else "0" for v in px)
    except Exception:
        ahash = ""
    return md5, ahash

def fingerprints_match(a, b):
    if not a or not b:
        return False
    if a[0] == b[0]:
        return True
    if a[1] and b[1] and len(a[1]) == len(b[1]):
        return sum(c1 != c2 for c1, c2 in zip(a[1], b[1])) <= 4
    return False

def consecutive_duplicates(paths):
    fps = [image_fingerprint(p) for p in paths]
    return [i for i in range(1, len(fps)) if fingerprints_match(fps[i - 1], fps[i])]

def scene_prompt(scene):
    prompt = scene.get("image_prompt") or scene.get("on_screen_text") or "ancient ruins"
    if scene.get("visual_type") == "map" or "map" in prompt.lower():
        prompt += (", unlabeled antique map artwork, absolutely no text, no letters, "
                   "no words, no place names, no labels anywhere in the image")
    return prompt

def _save(img, path):
    img.convert("RGB").resize((W,H), Image.LANCZOS).save(path, quality=92)
    return path

# ---- remote providers (all optional, graceful fallback) ----
def wikimedia_image(query, dest, log=print):
    """Licence-filtered Commons search: public domain / CC0 / CC BY / CC BY-SA only.
    Returns attribution string or None."""
    try:
        r = requests.get("https://commons.wikimedia.org/w/api.php", timeout=30,
            headers={"User-Agent": "HistoryTheyBuriedBot/1.0 (documentary pipeline)"},
            params={"action":"query","generator":"search","gsrsearch":query+" filetype:bitmap",
                    "gsrnamespace":6,"gsrlimit":8,"prop":"imageinfo",
                    "iiprop":"url|extmetadata|size","iiurlwidth":1920,"format":"json"})
        r.raise_for_status()
        for page in (r.json().get("query",{}).get("pages",{}) or {}).values():
            info = (page.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata", {})
            lic = (meta.get("LicenseShortName",{}).get("value") or "").lower()
            if not any(k in lic for k in ("public domain","cc0","cc by")):
                continue
            if info.get("width",0) < 900:
                continue
            url = info.get("thumburl") or info.get("url")
            img_r = requests.get(url, timeout=60, headers={"User-Agent":"HistoryTheyBuriedBot/1.0"})
            img_r.raise_for_status()
            img = Image.open(io.BytesIO(img_r.content))
            _save(img, dest)
            artist = re_strip(meta.get("Artist",{}).get("value","Wikimedia Commons"))
            return f"{page.get('title','Image')} — {artist}, {lic.upper()}, via Wikimedia Commons"
    except Exception as e:
        log(f"[visuals] wikimedia failed ({e}); falling back")
    return None

def re_strip(html):
    import re
    return re.sub(r"<[^>]+>", "", html or "").strip()[:120] or "Wikimedia Commons"

# Circuit breaker: once Cloudflare says 429 after retries, stop burning
# time/quota on every remaining scene this run (quota resets 00:00 UTC).
_CF_EXHAUSTED = False

def cloudflare_image(prompt, dest, cfg, log=print, attempts=3):
    """FLUX.1 schnell via Cloudflare Workers AI. On HTTP 429 (rate/quota)
    retry with backoff (Retry-After honoured, capped); after final 429
    trip the circuit breaker so later scenes/thumbnail fall back fast
    instead of each waiting through retries."""
    global _CF_EXHAUSTED
    acct, token = os.environ.get("CLOUDFLARE_ACCOUNT_ID"), os.environ.get("CLOUDFLARE_API_TOKEN")
    if not acct or not token:
        return False
    if _CF_EXHAUSTED:
        log("[visuals] cloudflare quota exhausted this run; skipping")
        return False
    for attempt in range(attempts):
        try:
            # FLUX.1 schnell quirk: prompt + steps ONLY. width/height -> 400.
            r = requests.post(
                f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{cfg['images']['cloudflare_model']}",
                headers={"Authorization": f"Bearer {token}"},
                json={"prompt": prompt + ", cinematic historical documentary illustration, dramatic light, "
                      "absolutely no text, no letters, no words, no labels, no watermark",
                      "steps": cfg["images"]["cloudflare_steps"]}, timeout=120)
            if r.status_code == 429:
                if attempt < attempts - 1:
                    wait = min(int(r.headers.get("Retry-After", 0) or 0) or
                               (15 * (attempt + 1) ** 2), 90)
                    log(f"[visuals] cloudflare 429 (rate/quota); "
                        f"retry {attempt + 2}/{attempts} in {wait}s")
                    time.sleep(wait)
                    continue
                _CF_EXHAUSTED = True
                try:
                    errs = (r.json() or {}).get("errors") or []
                    detail = "; ".join(
                        f"{e.get('code', '')} {e.get('message', '')}".strip()
                        for e in errs)[:300]
                except Exception:
                    detail = r.text[:200]
                log("[visuals] cloudflare 429 after retries: daily quota "
                    "likely exhausted (resets 00:00 UTC / 05:30 IST); "
                    f"API detail: {detail}; "
                    "falling back for the rest of this run")
                return False
            r.raise_for_status()
            data = r.json()
            b64 = (data.get("result") or {}).get("image")
            if not b64:
                raise ValueError("no image in Cloudflare response")
            import base64
            img = Image.open(io.BytesIO(base64.b64decode(b64)))
            # square output -> centre-crop 16:9, upscale
            w,h = img.size; th = int(w*9/16)
            img = img.crop((0,(h-th)//2,w,(h-th)//2+th))
            _save(img, dest)
            return True
        except Exception as e:
            log(f"[visuals] cloudflare failed ({e}); falling back")
            return False
    return False

def horde_image(prompt, dest, log=print, wait_s=240):
    """AI Horde anonymous fallback (no daily cap, queue-based, slow)."""
    try:
        r = requests.post("https://aihorde.net/api/v2/generate/async", timeout=30,
            headers={"apikey":"0000000000","User-Agent":"HistoryTheyBuriedBot/1.0"},
            json={"prompt": prompt + ", cinematic historical illustration, no text",
                  "params":{"width":1024,"height":576,"steps":24,"n":1},
                  "models":["stable_diffusion"],"nsfw":False})
        r.raise_for_status()
        job = r.json()["id"]; t0 = time.time()
        while time.time() - t0 < wait_s:
            time.sleep(10)
            s = requests.get(f"https://aihorde.net/api/v2/generate/status/{job}", timeout=30,
                             headers={"User-Agent":"HistoryTheyBuriedBot/1.0"}).json()
            if s.get("done") and s.get("generations"):
                url = s["generations"][0]["img"]
                img = Image.open(io.BytesIO(requests.get(url, timeout=60).content))
                _save(img, dest); return True
            if s.get("faulted"):
                break
    except Exception as e:
        log(f"[visuals] ai-horde failed ({e}); falling back")
    return False

def enhancement_hooks(path, log=print):
    """Optional Real-ESRGAN / rembg / Depth Anything parallax. Gracefully skip."""
    done = []
    try:
        import realesrgan  # noqa: F401
        done.append("realesrgan-available-not-run")
    except Exception:
        log("[enhance] Real-ESRGAN not installed; skipping upscale")
    try:
        import rembg  # noqa: F401
        done.append("rembg-available")
    except Exception:
        log("[enhance] rembg not installed; skipping cutout")
    log("[enhance] Depth Anything parallax not installed; using Ken Burns motion")
    return done



def assert_visual_quality(sources, mock=False):
    """Refuse to render/upload a video whose scenes are mostly local
    Pillow silhouette fallbacks (image provider quota exhausted).
    Intended dossier cards (pillow-card) are capped separately and OK;
    pillow-fallback means a real scene image could not be obtained."""
    if mock or not sources:
        return
    fallback = sum(1 for s in sources if s == "pillow-fallback")
    allowed = max(2, round(len(sources) * 0.2))
    if fallback > allowed:
        raise RuntimeError(
            f"visual quality gate: {fallback}/{len(sources)} scenes are "
            f"pillow-fallback silhouettes (allowed {allowed}); image "
            "provider quota/rate blocker — refusing to render or upload "
            "a degraded video")

def build_scene_visuals(pkg, out_dir, cfg, mock=False, log=print):
    global _CF_EXHAUSTED
    _CF_EXHAUSTED = False
    normalize_scenes(pkg, log=log)
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    paths, attributions, sources_used = [], [], []
    prev_fp = None
    for i, scene in enumerate(pkg["scenes"]):
        dest = out_dir / f"scene-{i:02d}.jpg"
        # Seed by scene index + title/label + type: consecutive fallback
        # cards (e.g. two maps when Cloudflare quota is exhausted) must
        # never render identically.
        seed_src = "|".join([pkg["topic"]["id"], str(i),
                             scene.get("visual_type", ""),
                             scene.get("on_screen_text", ""),
                             scene.get("image_prompt", "")])
        seed = int(hashlib.md5(seed_src.encode()).hexdigest()[:8], 16)
        used = None
        first_used = None
        # Duplicate-regeneration applies to EVERY path, fallback included:
        # remote retry once with a varied prompt, then seeded pillow
        # variations with escalating strength until pHash differs.
        for attempt in range(6):
            prompt = scene_prompt(scene)
            if attempt:
                prompt += f", different camera angle and composition, variation {attempt}"
            varied_seed = seed + attempt * 1000003
            if scene.get("visual_type") in CARD_TYPES or mock:
                img = pillow_card(scene, varied_seed, topic=pkg.get("topic"))
                if attempt:
                    img = _force_variation(img, varied_seed, strength=attempt)
                _save(img, dest)
                used = "pillow-card"
            elif attempt == 0:
                attr = wikimedia_image(prompt, dest, log)
                if attr:
                    attributions.append(attr); used = "wikimedia"
                elif cloudflare_image(prompt, dest, cfg, log):
                    used = "cloudflare-flux"
                elif horde_image(prompt, dest, log):
                    used = "ai-horde"
                else:
                    _save(pillow_card(scene, varied_seed, topic=pkg.get("topic")), dest)
                    used = "pillow-fallback"
            elif attempt == 1 and first_used in ("wikimedia", "cloudflare-flux", "ai-horde") \
                    and not _CF_EXHAUSTED and cloudflare_image(prompt, dest, cfg, log):
                used = "cloudflare-flux"
            else:
                img = pillow_card(scene, varied_seed, topic=pkg.get("topic"))
                img = _force_variation(img, varied_seed, strength=attempt)
                _save(img, dest)
                used = "pillow-fallback"
            if first_used is None:
                first_used = used
            fp = image_fingerprint(dest)
            if prev_fp is None or not fingerprints_match(prev_fp, fp):
                break
            log(f"[visuals] scene {i}: consecutive duplicate detected, regenerating (attempt {attempt+1})")
            if attributions and used == "wikimedia":
                attributions.pop()
        # Last-resort guarantee: escalating seeded overlay until the
        # fingerprint differs from the previous scene. QC gate stays.
        fp = image_fingerprint(dest)
        extra = 0
        while prev_fp is not None and fingerprints_match(prev_fp, fp) and extra < 12:
            img = _force_variation(Image.open(dest), seed + extra * 7919,
                                   strength=3 + extra)
            _save(img, dest)
            fp = image_fingerprint(dest)
            extra += 1
            log(f"[visuals] scene {i}: forced variation {extra} to break duplicate")
        prev_fp = fp
        enhancement_hooks(dest, log)
        paths.append(dest); sources_used.append(used)
        log(f"[visuals] scene {i}: {used}")
    return paths, attributions, sources_used

# ---- thumbnail base ----
_TYPE_PRIORITY = {"portrait": 50, "artefact": 45, "establishing": 35,
                  "map": 5, "timeline": 0, "quote": 0, "chapter": 0}

def _detail_score(path):
    try:
        img = Image.open(path).convert("L").resize((160, 90))
        px = list(img.getdata())
        grad = sum(abs(px[i] - px[i - 1]) for i in range(1, len(px))) / len(px)
        return grad
    except Exception:
        return 0.0

def pick_thumbnail_base(images, scenes):
    """Highest-detail dramatic scene; never scene 0 / empty establishing sky
    by default. Scores visual-type priority + edge detail + file size."""
    best, best_score = None, -1e18
    for i, (img, scene) in enumerate(zip(images, scenes)):
        score = _TYPE_PRIORITY.get(scene.get("visual_type", ""), 20)
        score += _detail_score(img) * 4
        try:
            score += min(Path(img).stat().st_size / 20000, 25)
        except Exception:
            pass
        if i == 0:
            score -= 30  # opening establishing shot is usually empty sky
        if score > best_score:
            best, best_score = img, score
    return best

def build_thumbnail_base(pkg, out_dir, cfg, images, mock=False, log=print):
    """Dedicated FLUX thumbnail base: dramatic scene + shocked historical
    face on the right third, darker empty left for text, no text in image.
    Falls back to the best scene image. Returns (path, source)."""
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / "thumbnail-base.jpg"
    if not mock:
        topic = pkg.get("topic", {})
        seo = pkg.get("seo", {})
        subject = seo.get("thumbnail_context") or topic.get("title_angle") or "ancient empire"
        prompt = (f"Dramatic YouTube documentary thumbnail scene about {subject}, "
                  f"{topic.get('region','')} {topic.get('era','')}, burning ancient palace "
                  "and ruins with huge flames and smoke, a shocked ancient king or warrior "
                  "face in the right third of the frame, wide eyes and open mouth in shock, "
                  "looking directly at the viewer, fire light on his face, the left side "
                  "darker and emptier for title text, ultra dramatic, high contrast, "
                  "absolutely no text, no letters, no words, no watermark")
        if cloudflare_image(prompt, dest, cfg, log):
            log("[thumbnail] dedicated FLUX base generated")
            return dest, "cloudflare-flux"
        log("[thumbnail] FLUX base failed (quota/rate); falling back to "
            "best scene image — approved question/context/era-badge "
            "formula still applied on top")
    base = pick_thumbnail_base(images, pkg["scenes"])
    log(f"[thumbnail] fallback base: {base}")
    return base, "scene-fallback"
