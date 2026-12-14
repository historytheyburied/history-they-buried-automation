import re

class QualityGateError(RuntimeError):
    pass

def word_count(text):
    return len(re.findall(r"[A-Za-z0-9'’-]+", text or ""))

def script_gates(pkg, config, mock=False):
    """Fail loudly instead of producing a weak/wrong video. Returns list of warnings."""
    errors, warnings = [], []
    scenes = pkg.get("scenes") or []
    narration = "\n\n".join(s.get("narration", "") for s in scenes)
    wc = word_count(narration)
    v = config["video"]
    if not mock:
        if wc < v["script_words_min"]:
            errors.append(f"script too short: {wc} words < {v['script_words_min']} (7-9 min needs 1050-1250)")
        if wc > v["script_words_max"]:
            warnings.append(f"script long: {wc} words > {v['script_words_max']} cap")
        if not (v["scenes_min"] <= len(scenes) <= v["scenes_max"]):
            errors.append(f"scene count {len(scenes)} outside {v['scenes_min']}-{v['scenes_max']}")
    else:
        if wc < 80:
            errors.append(f"mock script too short: {wc} words")
    if not scenes or word_count(scenes[0].get("narration", "")) < 12:
        errors.append("hook missing: first scene narration is too short")
    chapters = pkg.get("chapters") or []
    if len(chapters) < 3:
        errors.append("chapters missing: need at least 3 chapter titles")
    sources = pkg.get("sources") or []
    if len(sources) < 2:
        errors.append("sources missing: need at least 2 named sources")
    paras = [re.sub(r"\W+", " ", s.get("narration", "").lower()).strip() for s in scenes]
    if len(paras) != len(set(paras)):
        errors.append("repeated narration paragraphs detected")
    types = {s.get("visual_type", "") for s in scenes}
    if len(types) < (4 if mock else 6):
        errors.append(f"visual variety too low: only {sorted(types)}")
    for i, s in enumerate(scenes):
        if not s.get("image_prompt") and s.get("visual_type") not in ("map", "timeline", "quote", "chapter"):
            errors.append(f"scene {i} has no image prompt")
        if not s.get("on_screen_text"):
            warnings.append(f"scene {i} has no on-screen text")
    # Visual rules from the real-test defects: no invented numeric charts,
    # Pillow cards capped (pipeline normalizes first; this is the hard gate).
    banned = [i for i, s in enumerate(scenes) if s.get("visual_type") in ("chart", "diagram")]
    if banned:
        errors.append(f"banned chart/diagram scenes present: {banned}")
    cards = [s for s in scenes if s.get("visual_type") in ("map", "timeline", "quote", "chapter")]
    cap = max(2, min(8, round(len(scenes) * 0.2))) if scenes else 8
    if len(cards) > cap and not mock:
        errors.append(f"too many card scenes: {len(cards)} > cap {cap}")
    seo = pkg.get("seo", {})
    if not seo.get("title"):
        errors.append("SEO title missing")
    elif len(seo["title"]) > 95:
        warnings.append("title long / possibly keyword-stuffed")
    question = seo.get("thumbnail_question") or seo.get("thumbnail_text") or ""
    if not (2 <= len(question.split()) <= 4):
        errors.append("thumbnail_question must be 2-4 shocking words")
    if errors:
        raise QualityGateError("; ".join(errors))
    return warnings
