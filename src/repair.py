"""Deterministic package repair: a small LLM formatting miss must never
kill a whole run (runs 50865027418 card cap, 50877938625
thumbnail_question > 4 words each died at the quality gate before
render). repair_package() runs in the pipeline BEFORE
visuals.normalize_scenes() and quality.script_gates(), for test and
daily modes alike. Every repair is deterministic, logged and
idempotent, and uses only words/data already in the package or topic.

Repairable here (formatting only):
  thumbnail_question / variants word count, SEO title missing/too long,
  chapters < 3 (derived from scene on-screen labels), string-vs-list
  chapters/sources/tags, empty/duplicate narration scenes, short hook
  (merge first scenes), scene count outside range (merge adjacent /
  split long scenes at sentence boundaries), over-long script (existing
  llm.trim_package), unknown/missing visual_type, missing
  image_prompt / on_screen_text / animation / transition / sfx.
Card cap, banned chart/diagram, visual variety and anim2
caps/spacing/data gates are repaired in visuals.normalize_scenes().

STAYS A HARD FAIL in quality.script_gates() — never repaired by
inventing content:
  sources < 2 (sources are never invented), script under the word
  floor (narration is never invented; llm expansion already ran),
  no usable scenes/hook, scene count that cannot be split/merged into
  range, and any factual claim (gates cannot detect those; the prompt
  and sources rules govern them).
"""
import copy
import re

from .quality import word_count

KNOWN_TYPES = {"establishing", "destruction", "portrait", "artefact",
               "map", "timeline", "quote", "chapter",
               "split", "route", "counter", "verdict"}
# chart/diagram are left for visuals.normalize_scenes to convert.
ANIMATIONS = {"zoom_in", "zoom_out", "pan_left", "pan_right"}
TRANSITIONS = {"crossfade", "dip"}
SFX = {"wind", "sea", "crowd", "drums", "bells", "paper", "footsteps", "none"}
_QUESTION_STARTERS = {"who", "what", "why", "how", "where", "when",
                      "did", "was", "were", "could", "is", "are"}
_FILLER = {"the", "a", "an", "to", "of", "in", "on", "at", "for",
           "and", "or", "really", "actually", "truly", "just", "ever",
           "did", "does", "was", "were", "is", "are", "that", "this"}


def _clean_list(value):
    """Coerce a chapters/sources/tags field to a clean list of strings.
    Accepts a list, or a string split on newlines/semicolons/bullets."""
    if isinstance(value, str):
        parts = re.split(r"[\n;•]+", value)
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        return []
    out, seen = [], set()
    for p in parts:
        s = re.sub(r"^\s*[-*\d.)]+\s*", "", str(p)).strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


def fix_thumbnail_question(question, fallbacks=()):
    """Return a 2-4 word shocking question using only supplied words.
    Over-long: drop filler/stop words first, then keep the first four
    content words (question starter preserved). Under-length: derive
    from fallback title/topic words already present."""
    q = re.sub(r"\s+", " ", str(question or "")).strip().strip("\"'")
    words = q.split()
    if len(words) > 4:
        kept = [w for i, w in enumerate(words)
                if (i == 0 and w.lower().strip("?.,!")
                    in _QUESTION_STARTERS)
                or w.lower().strip("?.,!") not in _FILLER]
        if len(kept) < 2:  # all filler: fall back to plain truncation
            kept = words
        words = kept[:4]
        while len(words) > 2 and words[-1].lower().strip("?.,!") in _FILLER:
            words.pop()
        q = " ".join(words)
    if len(q.split()) < 2:
        for fb in fallbacks:
            content = [w.strip("?:.,!\"'") for w in str(fb or "").split()]
            content = [w for w in content
                       if w and w.lower() not in _FILLER]
            if len(content) >= 2:
                q = " ".join(content[:4])
                break
    if len(q.split()) < 2:
        q = "WHAT HAPPENED"
    q = q.upper().rstrip(".!,")
    starter = q.split()[0].lower().strip("?")
    if (starter in _QUESTION_STARTERS or "?" in str(question or "")) \
            and not q.endswith("?"):
        q += "?"
    return q


def _derive_on_screen(scene):
    text = scene.get("narration", "")
    m = re.search(r"\b(?:c\.\s*)?\d{3,4}\s*(?:BC|AD)\b", text, re.I)
    if m:
        return m.group(0)
    m = re.search(r"\b(?:[A-Z][a-z]+(?:\s+(?:of|the|de)\s+|\s+)"
                  r"[A-Z][a-z]+)\b", text)
    if m:
        return m.group(0)
    words = re.findall(r"[A-Za-z0-9'’-]+", text)
    return " ".join(words[:5]) or "The evidence"


def _split_scene(scenes, log):
    """Split the longest splittable middle scene at a sentence
    boundary. Returns True if a split happened."""
    best = None
    for i, s in enumerate(scenes):
        if i == 0 or i == len(scenes) - 1:
            continue  # never split hook or finale
        sents = re.split(r"(?<=[.!?])\s+", s.get("narration", "").strip())
        if len(sents) >= 2 and word_count(s["narration"]) >= 24:
            if best is None or word_count(s["narration"]) > \
                    word_count(scenes[best[0]]["narration"]):
                best = (i, sents)
    if best is None:
        return False
    i, sents = best
    half, acc, cut = word_count(scenes[i]["narration"]) / 2, 0, 1
    for j, sent in enumerate(sents[:-1]):
        acc += word_count(sent)
        cut = j + 1
        if acc >= half:
            break
    second = copy.deepcopy(scenes[i])
    scenes[i]["narration"] = " ".join(sents[:cut])
    second["narration"] = " ".join(sents[cut:])
    if second.get("visual_type") in ("split", "route", "counter",
                                     "verdict", "map", "timeline",
                                     "quote", "chapter"):
        # Avoid back-to-back anim2 and extra card scenes.
        second["visual_type"] = "establishing"
        for k in ("places", "counter", "split_labels", "timeline_dates"):
            second.pop(k, None)
    if second.get("image_prompt"):
        second["image_prompt"] += ", different camera angle and composition"
    second["on_screen_text"] = _derive_on_screen(second)
    scenes.insert(i + 1, second)
    log(f"[repair] scene count low: split scene {i} into two")
    return True


def _merge_pair(scenes, log):
    """Merge the smallest adjacent middle pair (never hook/finale),
    preserving every narration word. Returns True if merged."""
    counts = {}
    for s in scenes:
        counts[s.get("visual_type")] = counts.get(s.get("visual_type"), 0) + 1
    best = None
    for i in range(1, len(scenes) - 2):
        a, b = scenes[i], scenes[i + 1]
        # Prefer pairs whose visual types survive elsewhere.
        unique = sum(1 for s in (a, b)
                     if counts.get(s.get("visual_type"), 0) <= 1)
        score = (unique, word_count(a.get("narration", "")) +
                 word_count(b.get("narration", "")))
        if best is None or score < best[0]:
            best = (score, i)
    if best is None:
        return False
    i = best[1]
    scenes[i]["narration"] = (scenes[i]["narration"].rstrip() + " " +
                              scenes[i + 1]["narration"].lstrip())
    scenes.pop(i + 1)
    log(f"[repair] scene count high: merged scenes {i}+{i + 1}")
    return True


def repair_package(pkg, cfg=None, log=print, mock=False):
    """Repair formatting misses in place; returns change count.
    Idempotent: a second call makes no further changes."""
    changes = 0
    topic = pkg.get("topic") or {}
    video = (cfg or {}).get("video", {})
    scenes_min = video.get("scenes_min", 28)
    scenes_max = video.get("scenes_max", 48)
    words_max = video.get("script_words_max", 1250)

    # --- list-shaped fields (sources cleaned, never invented) ---
    for field in ("chapters", "sources"):
        cleaned = _clean_list(pkg.get(field))
        if cleaned != (pkg.get(field) or []):
            pkg[field] = cleaned
            changes += 1
            log(f"[repair] {field} cleaned to {len(cleaned)} entries")

    # --- scenes: drop unusable, de-duplicate narration ---
    raw = pkg.get("scenes") if isinstance(pkg.get("scenes"), list) else []
    scenes = []
    for s in raw:
        if isinstance(s, dict) and str(s.get("narration") or "").strip():
            s["narration"] = re.sub(r"\s+", " ", str(s["narration"])).strip()
            scenes.append(s)
        else:
            changes += 1
            log("[repair] dropped scene with no narration")
    seen, deduped = {}, []
    for i, s in enumerate(scenes):
        key = re.sub(r"\W+", " ", s["narration"].lower()).strip()
        if key in seen:
            changes += 1
            if i == len(scenes) - 1 and seen[key] != 0:
                # Keep the finale copy, drop the earlier duplicate.
                deduped[seen[key]] = None
                seen[key] = len(deduped)
                deduped.append(s)
                log("[repair] dropped earlier duplicate of finale scene")
            else:
                log(f"[repair] dropped duplicate narration scene {i}")
            continue
        seen[key] = len(deduped)
        deduped.append(s)
    scenes = [s for s in deduped if s is not None]

    # --- hook: first scene needs >= 12 words; merge forward ---
    while len(scenes) > 2 and word_count(scenes[0]["narration"]) < 12:
        scenes[0]["narration"] += " " + scenes[1]["narration"]
        scenes.pop(1)
        changes += 1
        log("[repair] short hook merged with next scene")

    if not mock:
        while len(scenes) > scenes_max and _merge_pair(scenes, log):
            changes += 1
        pkg["scenes"] = scenes
        from .llm import package_words, trim_package
        if package_words(pkg) > words_max:
            before = package_words(pkg)
            trim_package(pkg, max_words=words_max, log=log)
            scenes = pkg["scenes"]
            if package_words(pkg) != before:
                changes += 1
                log(f"[repair] script trimmed {before} -> "
                    f"{package_words(pkg)} words")
        while len(scenes) < scenes_min and _split_scene(scenes, log):
            changes += 1
    pkg["scenes"] = scenes

    # --- per-scene fields ---
    for i, s in enumerate(scenes):
        vt = str(s.get("visual_type") or "").strip().lower()
        if vt not in KNOWN_TYPES and vt not in ("chart", "diagram"):
            s["visual_type"] = "artefact" if i % 2 else "establishing"
            changes += 1
            log(f"[repair] scene {i}: unknown visual_type {vt!r} -> "
                f"{s['visual_type']}")
        elif vt != s.get("visual_type"):
            s["visual_type"] = vt
            changes += 1
        if not str(s.get("on_screen_text") or "").strip():
            s["on_screen_text"] = _derive_on_screen(s)
            changes += 1
            log(f"[repair] scene {i}: on_screen_text derived")
        if not str(s.get("image_prompt") or "").strip():
            base = s.get("on_screen_text") or _derive_on_screen(s)
            era = topic.get("era") or "ancient history"
            s["image_prompt"] = (f"{base}, {era}, cinematic historical "
                                 "scene, dramatic light, absolutely no "
                                 "text or letters in image")
            changes += 1
            log(f"[repair] scene {i}: image_prompt derived")
        if s.get("animation") not in ANIMATIONS:
            s["animation"] = "zoom_in"
            changes += 1
        if s.get("transition") not in TRANSITIONS:
            s["transition"] = "crossfade"
            changes += 1
        if s.get("sfx") not in SFX:
            s["sfx"] = "none"
            changes += 1
        if s.get("visual_type") == "split" and \
                not (isinstance(s.get("split_labels"), list) and
                     len(s["split_labels"]) == 2):
            s["split_labels"] = ["BEFORE", "AFTER"]
            changes += 1

    # --- chapters: derive from scene labels, never invent facts ---
    chapters = pkg.get("chapters") or []
    if len(chapters) < 3 and scenes:
        idxs = [0, len(scenes) // 3, 2 * len(scenes) // 3, len(scenes) - 1]
        for i in idxs:
            label = str(scenes[i].get("on_screen_text") or "").strip()[:60]
            if label and label.lower() not in [c.lower() for c in chapters]:
                chapters.append(label)
            if len(chapters) >= 3:
                break
        for generic in ("The Evidence", "The Theories", "The Verdict"):
            if len(chapters) >= 3:
                break
            if generic not in chapters:
                chapters.append(generic)
        pkg["chapters"] = chapters
        changes += 1
        log(f"[repair] chapters derived to {len(chapters)}")
    if len(pkg.get("chapters") or []) > 8:
        ch = pkg["chapters"]
        keep = [ch[round(j * (len(ch) - 1) / 7)] for j in range(8)]
        pkg["chapters"] = list(dict.fromkeys(keep))
        changes += 1
        log("[repair] chapters trimmed to 8")

    # --- SEO / thumbnail fields ---
    seo = pkg.get("seo") if isinstance(pkg.get("seo"), dict) else {}
    if seo is not pkg.get("seo"):
        pkg["seo"] = seo
        changes += 1
    title = re.sub(r"\s+", " ", str(seo.get("title") or "")).strip()
    if not title:
        title = str(topic.get("title_angle") or "Forgotten History").strip()
        changes += 1
        log("[repair] SEO title derived from topic")
    if len(title) > 95:
        cut = title[:95]
        for sep in (":", " — ", " - "):
            head = cut.rsplit(sep, 1)[0]
            if len(head) >= 30 and head != cut:
                cut = head
                break
        else:
            cut = cut.rsplit(" ", 1)[0]
        title = cut.strip(" :-—")
        changes += 1
        log("[repair] SEO title trimmed to <=95 chars")
    # SEO keyword layer (2026-12-24 channel check: "Kolmanskop" was
    # missing from title/description opening, hashtags all generic).
    from .seo import ensure_title_keyword, primary_keyword
    keyword = primary_keyword(pkg)
    if seo.get("primary_keyword") != keyword:
        seo["primary_keyword"] = keyword
        changes += 1
        log(f"[repair] SEO primary_keyword -> {keyword!r}")
    titled = ensure_title_keyword(title, keyword, limit=95)
    if titled != title:
        title = titled
        changes += 1
        log(f"[repair] SEO title keyword ensured -> {title!r}")
    if seo.get("title") != title:
        seo["title"] = title
    hook_summary = str(seo.get("hook_summary") or "").strip()
    if not hook_summary:
        hook_summary = str(topic.get("hook") or title)
        changes += 1
    if keyword.lower() not in hook_summary.lower():
        region = str(topic.get("region") or "").strip()
        where = f" in {region}" if region and \
            region.lower() not in hook_summary.lower() else ""
        hook_summary = (f"This is the story of {keyword}{where}. "
                        + hook_summary).strip()
        changes += 1
        log("[repair] SEO hook_summary keyword ensured")
    seo["hook_summary"] = hook_summary
    tags = _clean_list(seo.get("tags"))[:15]
    lead = [keyword, f"{keyword} history"]
    region = str(topic.get("region") or "").split(",")[0].strip()
    if region:
        lead.append(region)
    merged, seen_tags = [], set()
    for t in lead + tags:
        if t.lower() not in seen_tags:
            merged.append(t)
            seen_tags.add(t.lower())
    tags = merged[:15]
    if tags != (seo.get("tags") or []):
        seo["tags"] = tags
        changes += 1
    fallbacks = (title, topic.get("title_angle"), topic.get("hook"))
    question = fix_thumbnail_question(
        seo.get("thumbnail_question") or seo.get("thumbnail_text"),
        fallbacks)
    if seo.get("thumbnail_question") != question:
        changes += 1
        log(f"[repair] thumbnail_question -> {question!r}")
    seo["thumbnail_question"] = question
    seo["thumbnail_text"] = question
    if not str(seo.get("thumbnail_context") or "").strip():
        seo["thumbnail_context"] = str(
            topic.get("title_angle") or title).upper()
        changes += 1
    if not str(seo.get("thumbnail_era") or "").strip():
        seo["thumbnail_era"] = str(topic.get("era") or "")
        changes += 1
    variants = seo.get("thumbnail_variants")
    if isinstance(variants, list):
        cleaned = []
        for v in variants:
            if not isinstance(v, dict):
                continue
            v = dict(v)
            v["question"] = fix_thumbnail_question(
                v.get("question"), fallbacks)
            v["context"] = str(v.get("context") or
                               seo["thumbnail_context"]).strip()
            v["era"] = str(v.get("era") or seo["thumbnail_era"]).strip()
            cleaned.append(v)
        cleaned = cleaned[:3]
        if cleaned != variants:
            seo["thumbnail_variants"] = cleaned
            changes += 1
            log("[repair] thumbnail_variants cleaned")
    return changes
