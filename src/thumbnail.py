"""Shocking-question thumbnails (owner-approved style, 2026-12-14).

Formula: dramatic destruction/ruins scene with a shocked historical face on
the right third, big 2-4 word shocking question on the left (white + yellow
accent, black stroke), a smaller context line under it, and a red era badge.
The base image is generated dedicated (see visuals.build_thumbnail_base) or,
as fallback, the highest-detail scene image -- never scene 0 by default.
"""
import re
import textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
from .config import font_path

W, H = 1280, 720
TEXT_X = 48
TEXT_MAX_W = 780          # keep text in the left ~60%; face owns the right
YELLOW = (255, 210, 0)
WHITE = (255, 255, 255)
BADGE_RED = (200, 0, 0)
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


def _fit_font(draw, text, max_w, start, floor=44):
    size = start
    while size > floor:
        f = ImageFont.truetype(font_path(), size)
        if draw.textlength(text, font=f) + 16 <= max_w:
            return f
        size -= 6
    return ImageFont.truetype(font_path(), floor)


def _question_lines(question):
    words = question.split()
    if len(words) <= 2:
        return [question]
    return [" ".join(words[:-1]), words[-1]]


def make_thumbnail(base_image, question, dest, context="", era="", style=0):
    img = Image.open(base_image).convert("RGB")
    scale = max(W / img.width, H / img.height)
    img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    x, y = (img.width - W) // 2, (img.height - H) // 2
    img = img.crop((x, y, x + W, y + H))
    img = ImageEnhance.Color(img).enhance(1.15)
    img = ImageEnhance.Contrast(img).enhance(1.10)
    # Dark left gradient so text reads over any scene; right side (face) clear.
    overlay = Image.new("L", (W, H), 0)
    od = ImageDraw.Draw(overlay)
    for gx in range(820):
        od.line([(gx, 0), (gx, H)], fill=int(185 * (1 - gx / 820)))
    img = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), img, overlay)
    d = ImageDraw.Draw(img)
    lines = _question_lines(question.upper())
    cy = 120 if len(lines) > 1 else 170
    boxes = []
    for i, line in enumerate(lines):
        f = _fit_font(d, line, TEXT_MAX_W, 124)
        fill = YELLOW if i == len(lines) - 1 and len(lines) > 1 else WHITE
        d.text((TEXT_X, cy), line, font=f, fill=fill,
               stroke_width=8, stroke_fill=(0, 0, 0))
        boxes.append((TEXT_X, cy, TEXT_X + d.textlength(line, font=f) + 16,
                      cy + f.size))
        cy += int(f.size * 1.12)
    if era:
        bf = ImageFont.truetype(font_path(), 42)
        bw = d.textlength(era, font=bf) + 44
        d.rectangle([TEXT_X, cy + 14, TEXT_X + bw, cy + 76], fill=BADGE_RED)
        d.text((TEXT_X + 22, cy + 22), era, font=bf, fill=WHITE)
        boxes.append((TEXT_X, cy + 14, TEXT_X + bw, cy + 76))
        cy += 96
    if context:
        cf = _fit_font(d, context.upper(), TEXT_MAX_W, 46, floor=30)
        wrapped = textwrap.wrap(context.upper(), width=34)[:2]
        if len(wrapped) > 1 or d.textlength(context.upper(), font=cf) > TEXT_MAX_W:
            cf = ImageFont.truetype(font_path(), 40)
            wrapped = textwrap.wrap(context.upper(), width=36)[:2]
        for line in wrapped:
            d.text((TEXT_X, cy + 8), line, font=cf, fill=WHITE,
                   stroke_width=5, stroke_fill=(0, 0, 0))
            boxes.append((TEXT_X, cy + 8,
                          TEXT_X + d.textlength(line, font=cf) + 10,
                          cy + 8 + cf.size))
            cy += int(cf.size * 1.25)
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
