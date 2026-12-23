import json, os, re
import requests

PROMPT = """You are the head writer of "History They Buried", a USA-audience history documentary
YouTube channel. Write ONE complete documentary package as STRICT JSON only (no markdown fences).

Topic: {title}
Category/playlist: {category}
Era: {era}
Region: {region}
Hook angle: {hook}

Rules:
- American English. Narration total 1050-1250 words HARD LIMIT (7-9 minutes
  spoken, ~150 wpm). Over 1250 words is REJECTED just like under 1050.
- Retention structure (mandatory): 0-5s HOOK = most shocking true fact/question
  first, no intro/logo/welcome. 5-45s SETUP who/where/when, ending on an open
  loop ("But one detail never made sense..."). Chapters of 60-90s: each answers
  one question and opens a new one. Midpoint (~50%) twist = strongest
  revelation. Theories chapter: 2-4 competing explanations, evidence for and
  against each, theories labelled as theories. Finale: verdict (what is proven
  vs still unsolved), one last unanswered question, spoken comment CTA
  ("What do YOU think happened? Tell us in the comments"), subscribe line in
  the final 5 seconds only. Curiosity gap every 30-45s. Short sentences.
  Every name/date/place/number spoken must be in on_screen_text or narration
  so it can pop up on screen at that moment.
- NEVER invent facts, dates, quotes, statistics, or sources. Separate confirmed facts
  from theories/legends IN the narration ("historians believe...", "legend says...").
- 34-40 scenes, narration 28-34 words per scene (count: 38 scenes x 31 words
  = 1178; under 1050 or over 1250 total words is REJECTED). Each scene: narration
  (3-4 sentences), visual_type with AT LEAST 6 distinct types overall and
  these minimums: establishing >=5, portrait >=4, destruction >=2,
  artefact >=3, map >=1, chapter >=3, timeline >=1, quote >=1,
  split 1-2, route 1-2, counter 1-2, verdict exactly 1 (final scene only).
  visual_type values: establishing, destruction, portrait, artefact, map,
  timeline, quote, chapter, split, route, counter, verdict.
  Animation modules: split = before/after wipe on a destruction or
  contrast beat, include split_labels: two short labels (e.g.
  ["BEFORE", "AFTER"]). route = animated route map, include places:
  2-5 place names, and every place must be named in that scene's
  narration itself. counter = full-frame date counter, include
  counter: [start_year, end_year, "BC"] and BOTH years must be stated
  in that scene's narration itself. verdict = final scene only,
  include stamp_word (e.g. "UNSOLVED") only if the narration supports
  it. Anim2 scenes (split, route, counter, verdict) total 5-7 and are
  NEVER back to back; same type at least 5 scenes apart.
  NEVER use chart or diagram scenes and never invent statistics or numbers for
  visuals. Card scenes (map, timeline, quote, chapter) total AT MOST 8 scenes;
  all other scenes are cinematic visuals. Timeline scenes must include
  timeline_dates: 2-5 date labels (e.g. "1200 BC") that are stated in the
  narration itself. Map image_prompts must say: unlabeled map, no text, no
  letters, no place names in the image.
  image_prompt (cinematic, absolutely no text/letters/labels in image,
  historically plausible), on_screen_text (short name/place/date card),
  animation (zoom_in, zoom_out, pan_left, pan_right),
  transition (crossfade or dip), sfx (wind, sea, crowd, drums, bells, paper, footsteps, none).
- chapters: 5-7 chapter titles in order.
- sources: 3-6 real, named sources (books, museums, universities, encyclopedias).
- seo: primary_keyword (the exact subject name people search for, e.g.
  "Kolmanskop" or "Machu Picchu" - the real place/person/event name from
  your narration, never a generic phrase), title (natural curiosity hook
  a human would click and MUST contain primary_keyword exactly, e.g.
  "Who Burned the Palaces? The Bronze Age Collapse, c. 1200 BC"; mystery
  framing is welcome, but do not state as fact anything the narration
  calls unknown; NOT a keyword-stuffed list; <=90 chars), hook_summary
  (2 sentences, accurate, no false certainty; FIRST sentence must name
  primary_keyword and the region), tags (12-15; FIRST tag is
  primary_keyword, then topic-specific terms like the region and
  "ghost town", channel-generic terms last),
  thumbnail_question (2-4 shocking words, usually a question, e.g.
  "WHO BURNED THEM?"), thumbnail_context (one short shocking context line,
  e.g. "THE EMPIRE THAT VANISHED IN ONE NIGHT"), thumbnail_era (short era
  badge, e.g. "c. 1200 BC"), thumbnail_variants (3 objects with question,
  context, era: three different shocking phrasings), thumbnail_text (same as
  thumbnail_question, legacy field).

JSON shape:
{{"chapters":["..."],"sources":["..."],"seo":{{"primary_keyword":"...","title":"...","hook_summary":"...",
"tags":["..."],"thumbnail_question":"...","thumbnail_context":"...",
"thumbnail_era":"...","thumbnail_variants":[{{"question":"...","context":"...","era":"..."}}],
"thumbnail_text":"..."}},
"scenes":[{{"narration":"...","visual_type":"establishing","image_prompt":"...",
"on_screen_text":"...","animation":"zoom_in","transition":"crossfade","sfx":"wind"}}]}}"""

def build_prompt(topic):
    return PROMPT.format(title=topic["title_angle"], category=topic["category"],
                         era=topic["era"], region=topic["region"], hook=topic["hook"])

def parse_package(text, topic):
    if not text or not str(text).strip():
        raise ValueError("LLM response was empty/None")
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("LLM response contained no JSON object")
    pkg = json.loads(text[start:end + 1])
    pkg["topic"] = topic
    return pkg

def _err_body(r):
    try:
        return r.text[:600].replace("\n", " ")
    except Exception:
        return ""

def _gemini(prompt, cfg, model=None):
    # Documented generateContent shape. NOTE: no temperature/topP/topK --
    # sampling params were removed for the current Flash family (Dec 2026
    # cutover) and sending them returns HTTP 400. Error body is surfaced
    # (never the key) so a 400 is diagnosable from CI logs.
    key = os.environ["GEMINI_API_KEY"].strip()
    model = model or cfg["llm"]["gemini_model"]
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        json={"contents": [{"role": "user", "parts": [{"text": prompt}]}],
              "generationConfig": {"responseMimeType": "application/json",
                                   "maxOutputTokens": 16384}},
        timeout=180)
    if r.status_code != 200:
        raise RuntimeError(f"gemini {model} HTTP {r.status_code}: {_err_body(r)}")
    data = r.json()
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"gemini {model} unexpected response: {str(data)[:400]}")
    if not text or not text.strip():
        raise RuntimeError(f"gemini {model} returned empty text")
    return text

# Fail fast to the next model: an empty OpenRouter attempt once held a
# run for 19 minutes. (connect, read) timeouts, 240s read ceiling.
OPENAI_COMPAT_TIMEOUT = (10, 240)

def _openai_compat(prompt, url, key, model):
    r = requests.post(url, headers={"Authorization": f"Bearer {key.strip()}"},
                      json={"model": model, "temperature": 0.8,
                            "messages": [{"role": "user", "content": prompt}]},
                      timeout=OPENAI_COMPAT_TIMEOUT)
    if r.status_code != 200:
        raise RuntimeError(f"{model} HTTP {r.status_code}: {_err_body(r)}")
    data = r.json()
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"{model} unexpected response: {str(data)[:400]}")
    if not content or not str(content).strip():
        # OpenRouter free router sometimes returns content=None (reasoning
        # only / empty completion). Treat as retryable, never crash on strip.
        raise RuntimeError(f"{model} returned empty/None content")
    return content

def _providers(prompt, cfg):
    providers = []
    if os.environ.get("GEMINI_API_KEY"):
        models = cfg["llm"].get("gemini_models") or [cfg["llm"]["gemini_model"]]
        for m in models:
            providers.append((f"gemini:{m}", (lambda m=m: _gemini(prompt, cfg, m))))
    if os.environ.get("GROQ_API_KEY"):
        providers.append(("groq", lambda: _openai_compat(
            prompt, "https://api.groq.com/openai/v1/chat/completions",
            os.environ["GROQ_API_KEY"], cfg["llm"]["groq_model"])))
    if os.environ.get("OPENROUTER_API_KEY"):
        models = cfg["llm"].get("openrouter_models") or [cfg["llm"]["openrouter_model"]]
        for m in models:
            providers.append((f"openrouter:{m}", (lambda m=m: _openai_compat(
                prompt, "https://openrouter.ai/api/v1/chat/completions",
                os.environ["OPENROUTER_API_KEY"], m))))
    return providers

def generate_text(prompt, cfg, log=print, parse=None):
    """Try each provider/model in order; parse(text) validates if given."""
    providers = _providers(prompt, cfg)
    if not providers:
        raise RuntimeError("No LLM key set: need GEMINI_API_KEY, GROQ_API_KEY, or OPENROUTER_API_KEY")
    errors = []
    for name, fn in providers:
        for attempt in range(cfg["llm"].get("max_retries", 3)):
            try:
                text = fn()
                result = parse(text) if parse else text
                log(f"[llm] generated via {name}")
                return result, name
            except Exception as e:  # noqa: BLE001 - fall through to next provider
                errors.append(f"{name} attempt {attempt+1}: {e}")
                log(f"[llm] {errors[-1]}")
                # 400/401/403/404 will not heal by retrying the same model,
                # and 429/503 (rate limit / high demand) must fail fast to
                # the next model instead of burning minutes re-asking a
                # provider that just said it is overloaded (run 50867947129
                # spent ~31 min in such retries). Parse/empty-content
                # failures still retry the same model.
                if any(c in str(e) for c in ("HTTP 400", "HTTP 401", "HTTP 403",
                                             "HTTP 404", "HTTP 429", "HTTP 503")):
                    break
    raise RuntimeError("All LLM providers failed: " + " | ".join(errors))

def package_words(pkg):
    return len(re.findall(r"[A-Za-z0-9'’-]+",
                          " ".join(s.get("narration", "") for s in pkg.get("scenes", []))))

EXPAND_PROMPT = """You are expanding a history documentary script that is TOO SHORT.
Topic: {title} ({era}, {region}). Hook: {hook}
Current script: {words} words. It needs {need} MORE narration words.

Existing scene on-screen labels (do NOT repeat these beats):
{labels}

Write {n} NEW scenes as STRICT JSON only: {{"scenes":[{{"narration":"...",
"visual_type":"portrait","image_prompt":"...","on_screen_text":"...",
"animation":"zoom_in","transition":"crossfade","sfx":"wind"}}]}}
Rules: American English; each narration 35-45 words, 3-4 short sentences;
deepen evidence, daily life, competing theories (labelled as theories) and
consequences -- NEVER invent facts, dates, quotes or statistics; separate
confirmed facts from legend in the narration. visual_type mix across the new
scenes: portrait, destruction, map, route, counter, split, chapter,
timeline, quote, artefact, establishing (at least 4 distinct; route
places and counter years must be stated in the narration itself;
never verdict, these insert before the finale). image_prompt cinematic, absolutely no
text/letters/labels in image. These scenes insert before the finale, so do
NOT write a conclusion, CTA or subscribe line."""

def expand_package(pkg, topic, cfg, log=print, target=1050):
    """Expansion loop: up to 2 extra LLM calls until >= target words."""
    for round_ in range(2):
        words = package_words(pkg)
        if words >= target:
            break
        need = min(target + 80, 1250) - words
        n = max(2, min(10, -(-need // 38)))
        labels = "; ".join(s.get("on_screen_text", "") for s in pkg["scenes"])[:1200]
        prompt = EXPAND_PROMPT.format(title=topic["title_angle"], era=topic["era"],
                                      region=topic["region"], hook=topic["hook"],
                                      words=words, need=need, n=n, labels=labels)
        def _parse(text):
            data = json.loads(text[text.find("{"):text.rfind("}") + 1])
            scenes = [s for s in data.get("scenes", [])
                      if s.get("narration") and len(s["narration"].split()) >= 15]
            if not scenes:
                raise ValueError("expansion returned no usable scenes")
            return scenes
        new_scenes, provider = generate_text(prompt, cfg, log, parse=_parse)
        scenes = pkg["scenes"]
        insert_at = max(1, len(scenes) - 2)  # before finale/CTA scenes
        pkg["scenes"] = scenes[:insert_at] + new_scenes + scenes[insert_at:]
        log(f"[llm] expansion round {round_+1} via {provider}: +{len(new_scenes)} scenes, "
            f"{words} -> {package_words(pkg)} words")
    return pkg

def trim_package(pkg, max_words=1250, min_words=1000, log=print):
    """Deterministically trim an over-long script to <= max_words.
    Drops longest non-essential middle scenes first (never hook/finale,
    keeps >=6 visual types and >=28 scenes); if still long, drops
    trailing sentences from the longest narrations. Run 49329841911
    produced 1417 words / 598 s — over the 7-9 min target."""
    scenes = pkg.get("scenes", [])
    while package_words(pkg) > max_words and len(scenes) > 28:
        types = {}
        for sc in scenes:
            types[sc.get("visual_type")] = types.get(sc.get("visual_type"), 0) + 1
        candidates = [i for i in range(2, len(scenes) - 2)
                      if types.get(scenes[i].get("visual_type"), 0) > 1
                      and scenes[i].get("visual_type") not in
                      ("chapter", "map", "timeline")]
        if not candidates:
            break
        drop = max(candidates,
                   key=lambda i: len(scenes[i].get("narration", "").split()))
        if package_words(pkg) - len(scenes[drop]["narration"].split()) < min_words:
            break
        log(f"[llm] trimming scene {drop} "
            f"({len(scenes[drop]['narration'].split())} words) for length cap")
        scenes.pop(drop)
    while package_words(pkg) > max_words:
        longest = max(scenes, key=lambda sc: len(sc.get("narration", "").split()))
        sents = re.split(r"(?<=[.!?])\s+", longest["narration"].strip())
        if len(sents) <= 2:
            break
        longest["narration"] = " ".join(sents[:-1])
    pkg["scenes"] = scenes
    return pkg

def generate_package(topic, cfg, log=print):
    """Gemini (flash-lite, then flash) primary, Groq, OpenRouter :free fallback.
    Expands the script until it reaches the 1050-word floor."""
    pkg, provider = generate_text(build_prompt(topic), cfg, log,
                                  parse=lambda t: parse_package(t, topic))
    pkg["llm_provider"] = provider
    if package_words(pkg) < 1050:
        log(f"[llm] package only {package_words(pkg)} words; expanding")
        pkg = expand_package(pkg, topic, cfg, log)
    if package_words(pkg) > 1250:
        log(f"[llm] package {package_words(pkg)} words over 1250 cap; trimming")
        pkg = trim_package(pkg, log=log)
    log(f"[llm] final package {package_words(pkg)} words, {len(pkg['scenes'])} scenes")
    return pkg
