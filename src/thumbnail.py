import textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from .config import font_path

W, H = 1280, 720
STYLES = [
    {"banner": (198, 24, 24), "text": (255, 255, 255), "accent": (255, 214, 64)},
    {"banner": (255, 196, 0), "text": (18, 14, 8), "accent": (198, 24, 24)},
    {"banner": (12, 12, 18), "text": (255, 214, 64), "accent": (255, 255, 255)},
]

def _fit_font(draw, text, max_w, start=104):
    size = start
    while size > 40:
        f = ImageFont.truetype(font_path(), size)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 6
    return ImageFont.truetype(font_path(), 40)

def make_thumbnail(base_image, text, dest, style=0):
    img = Image.open(base_image).convert("RGB")
    scale = max(W / img.width, H / img.height)
    img = img.resize((int(img.width*scale), int(img.height*scale)), Image.LANCZOS)
    x, y = (img.width - W)//2, (img.height - H)//2
    img = img.crop((x, y, x+W, y+H))
    img = ImageEnhance.Color(img).enhance(1.35)
    img = ImageEnhance.Contrast(img).enhance(1.12)
    st = STYLES[style % len(STYLES)]
    words = text.upper().split()
    lines = [" ".join(words[:len(words)//2 + len(words) % 2]),
             " ".join(words[len(words)//2 + len(words) % 2:])]
    lines = [l for l in lines if l] or [text.upper()]
    d = ImageDraw.Draw(img, "RGBA")
    # glow outline subject hint: bright rim rectangle bottom-left object zone
    d.rounded_rectangle([36, 36, W-36, H-36], 28, outline=st["accent"] + (200,), width=6)
    banner_h = 112 * len(lines) + 36
    d.rectangle([0, H-banner_h, W, H], fill=st["banner"] + (242,))
    cy = H - banner_h + 18
    for line in lines:
        f = _fit_font(d, line, W - 110)
        d.text((W//2, cy), line, font=f, anchor="ma", fill=st["text"],
               stroke_width=3, stroke_fill=(0, 0, 0))
        cy += 112
    img.save(dest, quality=94)
    return dest

def readability_check(path):
    """Small-size check: downscale to mobile thumbnail size, verify the banner
    strip still has strong contrast (text survives at ~168px wide)."""
    img = Image.open(path).convert("L").resize((168, 94))
    px = list(img.crop((0, 62, 168, 94)).getdata())
    lo, hi = min(px), max(px)
    return {"contrast_range": hi - lo, "readable": (hi - lo) >= 110}

def make_variants(base_image, text, out_dir, count=3):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for i in range(count):
        dest = out_dir / f"thumbnail-variant-{i+1}.jpg"
        make_thumbnail(base_image, text, dest, style=i)
        results.append({"path": str(dest), **readability_check(dest)})
    return results
