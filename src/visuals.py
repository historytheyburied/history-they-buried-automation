import hashlib, io, math, os, random, textwrap, time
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
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bottom[i]-top[i]) * t) for i in range(3)))
    # sun/moon glow + silhouetted ruins skyline
    cx, cy = rnd.randint(350, 1570), rnd.randint(220, 420)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0)); gd = ImageDraw.Draw(glow)
    gd.ellipse([cx-260, cy-260, cx+260, cy+260], fill=(255, 190, 90, 90))
    img = Image.alpha_composite(img.convert("RGBA"), glow.filter(ImageFilter.GaussianBlur(90))).convert("RGB")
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

def pillow_card(scene, seed):
    """Locally generated visual so scene types genuinely mix without any API."""
    img = _gradient(seed); d = ImageDraw.Draw(img, "RGBA")
    vt = scene.get("visual_type", "establishing")
    label = scene.get("on_screen_text") or ""
    rnd = random.Random(seed * 7 + 3)
    if vt == "map":
        d.rounded_rectangle([260,140,1660,940], 28, fill=(238,226,196,235), outline=(120,84,40), width=6)
        pts = [(420,760),(700,560),(980,640),(1240,420),(1500,300)]
        d.line(pts, fill=(160,40,30), width=8)
        for i,(x,y) in enumerate(pts):
            d.ellipse([x-22,y-22,x+22,y+22], fill=(160,40,30), outline=(255,255,255), width=4)
            d.text((x, y-64), chr(65+i), font=_font(44, serif=True), anchor="mm", fill=(60,40,20))
        for _ in range(26):
            x,y = rnd.randint(320,1600), rnd.randint(200,880)
            d.line([(x,y),(x+rnd.randint(30,130),y)], fill=(170,150,110), width=3)
        _wrap_center(d, label, _font(56, serif=True), W//2, 872, fill=(90,60,25), width=34)
    elif vt == "timeline":
        d.line([(220,620),(1700,620)], fill=(255,214,130), width=10)
        years = ["1200 BC","800 BC","400 BC","1 AD","500 AD","1000 AD"]
        for i,yr in enumerate(years):
            x = 300 + i*264
            d.ellipse([x-26,594,x+26,646], fill=(255,214,130), outline=(20,16,10), width=4)
            d.text((x,690), yr, font=_font(46), anchor="ma", fill=(245,235,214))
        _wrap_center(d, label, _font(84, serif=True), W//2, 330, width=30)
    elif vt == "chart":
        vals = [92,78,64,45,28,14]
        for i,v in enumerate(vals):
            x = 360 + i*210; h = int(v*6.2)
            d.rectangle([x,850-h,x+130,850], fill=(216,164,72), outline=(20,16,10), width=3)
            d.text((x+65,862), str(v), font=_font(42), anchor="ma", fill=(245,235,214))
        _wrap_center(d, label, _font(80, serif=True), W//2, 220, width=32)
    elif vt in ("quote", "chapter"):
        d.rounded_rectangle([300,250,1620,830], 36, fill=(8,8,12,168), outline=(216,164,72), width=4)
        _wrap_center(d, label, _font(92 if vt=="chapter" else 76, serif=True), W//2, 540, width=24)
    else:  # establishing / portrait / artefact / diagram fallback illustration
        _wrap_center(d, label, _font(72, serif=True), W//2, 180, fill=(255,226,170), width=34)
    return img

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

def cloudflare_image(prompt, dest, cfg, log=print):
    acct, token = os.environ.get("CLOUDFLARE_ACCOUNT_ID"), os.environ.get("CLOUDFLARE_API_TOKEN")
    if not acct or not token:
        return False
    try:
        # FLUX.1 schnell quirk: prompt + steps ONLY. width/height returns HTTP 400.
        r = requests.post(
            f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{cfg['images']['cloudflare_model']}",
            headers={"Authorization": f"Bearer {token}"},
            json={"prompt": prompt + ", cinematic historical documentary illustration, dramatic light, no text",
                  "steps": cfg["images"]["cloudflare_steps"]}, timeout=120)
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

CARD_TYPES = {"map","timeline","chart","quote","chapter"}

def build_scene_visuals(pkg, out_dir, cfg, mock=False, log=print):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    paths, attributions, sources_used = [], [], []
    for i, scene in enumerate(pkg["scenes"]):
        dest = out_dir / f"scene-{i:02d}.jpg"
        seed = int(hashlib.md5((pkg["topic"]["id"]+str(i)).encode()).hexdigest()[:6], 16)
        used = None
        if scene.get("visual_type") in CARD_TYPES or mock:
            _save(pillow_card(scene, seed), dest); used = "pillow-card"
        else:
            attr = wikimedia_image(scene.get("image_prompt",""), dest, log)
            if attr:
                attributions.append(attr); used = "wikimedia"
            elif cloudflare_image(scene.get("image_prompt",""), dest, cfg, log):
                used = "cloudflare-flux"
            elif horde_image(scene.get("image_prompt",""), dest, log):
                used = "ai-horde"
            else:
                _save(pillow_card(scene, seed), dest); used = "pillow-fallback"
        enhancement_hooks(dest, log)
        paths.append(dest); sources_used.append(used)
        log(f"[visuals] scene {i}: {used}")
    return paths, attributions, sources_used
