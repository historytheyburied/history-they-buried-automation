"""Viral YouTube thumbnails (owner direction 2026-12-23: "viral youtube
style", not the old flat card look).

Formula: huge shocked historical face filling the right ~40%, subject
scene left/background, ENORMOUS condensed 2-4 word question stacked on
the left (Anton, white + yellow accent line, thick black stroke, drop shadow), red era badge, one small context strip at the
bottom only if it fits without clutter. Background left is darkened and
desaturated, face zone is saturated/sharpened with a warm rim glow, so
face + text pop at mobile size. The base image is generated dedicated
(see visuals.try_dedicated_thumbnail_base) or, as fallback, the
highest-detail scene image -- never scene 0 by default.
"""
import re
from pathlib import Path
from PIL import (Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont)
from .config import ROOT, font_path

W, H = 1280, 720
TEXT_X = 44
TEXT_MAX_W = 650          # text owns the left; face owns the right ~40%
YELLOW = (255, 214, 0)
RED_ACCENT = (255, 64, 48)
WHITE = (255, 255, 255)
BADGE_RED = (214, 0, 0)
QUESTION_STARTERS = ("who", "what", "why", "how", "where", "when", "which")


def _era_from_text(text):
    m = re.search(r"\b(?:c\.\s*)?(\d{3,4})\s*(BC|AD)\b", text or "", re.I)
    if m:
        return f"c. {m.group(1)} {m.group(2).upper()}"
    m = re.search(r"\b(\d{4})\b", text or "")
    return m.group(1) if m else ""


def thumbnail_fields(pkg):
    """Question/context/era from the package, with fallbacks for old packages
    that only carry seo.thumbnail_text / title / topic."""
    seo = (pkg or {}).get("seo", {}) or {}
    topic = (pkg or {}).get("topic", {}) or {}
    question = (seo.get("thumbnail_question") or "").strip()
    if not question:
        question = (seo.get("thumbnail_text") or "").strip()
    if not question:
        title = seo.get("title") or topic.get("title_angle") or "WHAT HAPPENED?"
        question = title.split(":")[0].strip()
    words = question.split()
    if len(words) > 4:  # big text must stay 2-4 words to read on mobile
        question = " ".join(words[:4])
    if question.split() and question.split()[0].lower().strip("?") in QUESTION_STARTERS \
            and not question.endswith("?"):
        question += "?"
    context = (seo.get("thumbnail_context") or "").strip()
    if not context:
        context = (topic.get("title_angle") or seo.get("title") or "").strip()
        if context.lower() == question.lower().rstrip("?"):
            context = ""
    era = (seo.get("thumbnail_era") or "").strip()
    if not era:
        era = _era_from_text(topic.get("hook", "")) or _era_from_text(topic.get("era", "")) \
            or (topic.get("era") or "").strip()
    return {"question": question.upper(), "context": context.upper(), "era": era}


def variant_phrasings(pkg, count=3):
    """3 (question, context, era) phrasings: LLM variants if supplied, else
    derived from the primary fields so variants genuinely differ."""
    base = thumbnail_fields(pkg)
    seo = (pkg or {}).get("seo", {}) or {}
    out = []
    for v in seo.get("thumbnail_variants") or []:
        if isinstance(v, dict) and v.get("question"):
            out.append({"question": str(v["question"]).upper(),
                        "context": str(v.get("context") or base["context"]).upper(),
                        "era": str(v.get("era") or base["era"])})
    if not out or out[0]["question"] != base["question"]:
        out.insert(0, base)
    if len(out) < 2 and base["context"]:
        ctx_words = base["context"].split()
        out.append({"question": " ".join(ctx_words[:4]),
                    "context": base["question"], "era": base["era"]})
    if len(out) < 3:
        out.append({"question": base["question"],
                    "context": (base["context"] + " — THE UNTOLD STORY").strip(" —"),
                    "era": base["era"]})
    seen, uniq = set(), []
    for v in out:
        k = (v["question"], v["context"])
        if k not in seen:
            seen.add(k); uniq.append(v)
    while len(uniq) < count:
        uniq.append(base)
    return uniq[:count]


def _anton(size):
    p = ROOT / "assets" / "fonts" / "Anton-Regular.ttf"
    if p.exists():
        return ImageFont.truetype(str(p), size)
    return ImageFont.truetype(font_path(), size)


def _fit_font(draw, text, max_w, start, floor=44):
    size = start
    while size > floor:
        f = _anton(size)
        if draw.textlength(text, font=f) + 16 <= max_w:
            return f
        size -= 6
    return _anton(floor)


def _question_lines(question):
    """Stack words for maximum size: 2-3 words = one word per line,
    4 words = 2+2. A single huge line beats two medium lines on mobile."""
    words = question.split()
    if len(words) <= 1:
        return [question]
    if len(words) <= 3:
        return words
    return [" ".join(words[:2]), " ".join(words[2:])]


def _question_font(draw, lines, max_w=TEXT_MAX_W, max_h=440):
    """Largest Anton size where every line fits width and the whole
    stack fits the height budget."""
    size = 156
    while size > 56:
        f = _anton(size)
        if all(draw.textlength(ln, font=f) + 28 <= max_w for ln in lines) \
                and int(size * 1.04) * len(lines) <= max_h:
            return f
        size -= 6
    return _anton(56)


def _pop_face_zone(img):
    """Saturate/sharpen/contrast the right ~42% (face zone) through a
    feathered mask, plus a warm rim glow along its left edge, so the
    face reads as a cutout against the darker background."""
    zone = img.crop((int(W * 0.52), 0, W, H))
    zone = ImageEnhance.Color(zone).enhance(1.16)
    zone = ImageEnhance.Contrast(zone).enhance(1.07)
    zone = ImageEnhance.Sharpness(zone).enhance(1.35)
    zone = ImageEnhance.Brightness(zone).enhance(1.02)
    mask = Image.new("L", zone.size, 0)
    md = ImageDraw.Draw(mask)
    feather = 300
    for gx in range(zone.width):
        md.line([(gx, 0), (gx, H)],
                fill=int(255 * min(1.0, gx / feather)))
    img.paste(zone, (int(W * 0.52), 0), mask)
    # Warm rim glow bleeding from the face side into the background.
    glow = Image.new("RGB", (W, H), (255, 150, 40))
    gmask = Image.new("L", (W, H), 0)
    gd = ImageDraw.Draw(gmask)
    for gx in range(int(W * 0.42), int(W * 0.78)):
        t = (gx - W * 0.42) / (W * 0.36)
        gd.line([(gx, 0), (gx, H)],
                fill=int(34 * (1 - abs(2 * t - 1)) ** 2))
    return Image.composite(glow, img, gmask)


def _darken_background(img):
    """Desaturate + darken the left/background, vignette the corners,
    so white/yellow text and the face carry the frame."""
    grey = ImageEnhance.Color(img).enhance(0.72)
    dark = ImageEnhance.Brightness(grey).enhance(0.62)
    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    for gx in range(W):
        # full dark on the far left, gone by the face zone
        md.line([(gx, 0), (gx, H)],
                fill=int(255 * max(0.0, 1 - gx / (W * 0.62))))
    img = Image.composite(dark, img, mask)
    # Top + bottom vignette bands
    vig = Image.new("L", (W, H), 0)
    vd = ImageDraw.Draw(vig)
    for gy in range(H):
        edge = min(gy, H - gy)
        if edge < 130:
            vd.line([(0, gy), (W, gy)], fill=int(120 * (1 - edge / 130)))
    return Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), img, vig)


def _draw_question(img, lines, font, accent, top):
    """Draw the stacked question on its own layer (drop shadow, thick stroke), composite, return boxes."""
    line_h = int(font.size * 1.04)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    stroke = max(8, font.size // 11)
    boxes = []
    cy = top
    for i, line in enumerate(lines):
        fill = accent if i == len(lines) - 1 else WHITE
        # drop shadow
        d.text((TEXT_X + 7, cy + 9), line, font=font, fill=(0, 0, 0, 210),
               stroke_width=stroke, stroke_fill=(0, 0, 0, 210))
        d.text((TEXT_X, cy), line, font=font, fill=fill + (255,),
               stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
        boxes.append([TEXT_X, cy,
                      int(TEXT_X + d.textlength(line, font=font) + stroke),
                      cy + line_h])
        cy += line_h
    img.paste(Image.alpha_composite(img.convert("RGBA"), layer
                                    ).convert("RGB"), (0, 0))
    return boxes, cy


def make_thumbnail(base_image, question, dest, context="", era="", style=0):
    img = Image.open(base_image).convert("RGB")
    scale = max(W / img.width, H / img.height)
    img = img.resize((int(img.width * scale), int(img.height * scale)),
                     Image.LANCZOS)
    x, y = (img.width - W) // 2, (img.height - H) // 2
    img = img.crop((x, y, x + W, y + H))
    img = ImageEnhance.Color(img).enhance(1.12)
    img = ImageEnhance.Contrast(img).enhance(1.10)
    img = _darken_background(img)
    img = _pop_face_zone(img)
    d = ImageDraw.Draw(img)
    boxes = []
    cy = 40
    if era:
        bf = _anton(44)
        bw = int(d.textlength(era, font=bf)) + 40
        d.rounded_rectangle([TEXT_X, cy, TEXT_X + bw, cy + 58], 10,
                            fill=BADGE_RED)
        d.text((TEXT_X + 20, cy + 5), era, font=bf, fill=WHITE)
        boxes.append([TEXT_X, cy, TEXT_X + bw, cy + 58])
        cy += 76
    lines = _question_lines(question.upper())
    # Reserve room for the context strip so text never collides with it.
    qfont = _question_font(d, lines, max_h=H - cy - 118)
    accent = RED_ACCENT if style == 1 else YELLOW
    qboxes, cy = _draw_question(img, lines, qfont, accent, cy)
    boxes += qboxes
    d = ImageDraw.Draw(img)
    # Red punch bar under the question.
    bar_w = min(TEXT_MAX_W, max(b[2] for b in qboxes) - TEXT_X)
    d.rectangle([TEXT_X + 2, cy + 10, TEXT_X + 2 + bar_w, cy + 24],
                fill=BADGE_RED)
    boxes.append([TEXT_X + 2, cy + 10, TEXT_X + 2 + bar_w, cy + 24])
    cy += 40
    if context:
        # One line only, on a dark strip, only if it fits the text zone;
        # clutter kills CTR more than a missing context line.
        ctx = context.upper()
        cf = _fit_font(d, ctx, TEXT_MAX_W - 24, 42, floor=30)
        strip_y = max(cy + 6, H - 92)
        if d.textlength(ctx, font=cf) + 24 <= TEXT_MAX_W \
                and strip_y + 58 <= H - 20:
            tw = int(d.textlength(ctx, font=cf)) + 28
            strip = Image.new("RGBA", (tw, 58), (0, 0, 0, 178))
            img.paste(Image.alpha_composite(
                img.crop((TEXT_X, strip_y, TEXT_X + tw, strip_y + 58)
                         ).convert("RGBA"), strip).convert("RGB"),
                (TEXT_X, strip_y))
            d = ImageDraw.Draw(img)
            d.text((TEXT_X + 14, strip_y + 7), ctx, font=cf, fill=WHITE)
            boxes.append([TEXT_X, strip_y, TEXT_X + tw, strip_y + 58])
    img.save(dest, quality=92)
    return {"path": str(dest), "question": question.upper(),
            "context": context.upper(), "era": era,
            "text_boxes": [list(map(int, b)) for b in boxes]}


def readability_check(path):
    """Small-size check: at mobile size (~168px) the left text zone must keep
    strong contrast, and the frame must not be a near-empty sky (subject
    check: luminance spread across the right half)."""
    img = Image.open(path).convert("L").resize((168, 94))
    left = list(img.crop((0, 8, 105, 86)).getdata())
    right = list(img.crop((105, 0, 168, 94)).getdata())
    contrast = max(left) - min(left)
    subject_spread = max(right) - min(right)
    return {"contrast_range": contrast, "subject_spread": subject_spread,
            "readable": contrast >= 110 and subject_spread >= 60}


def make_variants(base_image, pkg_or_text, out_dir, count=3):
    """pkg_or_text: full package dict (preferred) or legacy plain text."""
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    if isinstance(pkg_or_text, dict):
        phrasings = variant_phrasings(pkg_or_text, count)
    else:
        phrasings = [{"question": str(pkg_or_text).upper(), "context": "", "era": ""}] * count
    results = []
    for i, ph in enumerate(phrasings):
        dest = out_dir / f"thumbnail-variant-{i+1}.jpg"
        meta = make_thumbnail(base_image, ph["question"], dest,
                              context=ph["context"], era=ph["era"], style=i)
        results.append({**meta, **readability_check(dest)})
    return results
