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
- American English. Narration total 1050-1250 words (7-9 minutes spoken, ~150 wpm).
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
- 32-48 scenes. Each scene: narration (2-4 sentences), visual_type (mix of:
  establishing, map, timeline, portrait, artefact, quote, chapter).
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
- seo: title (natural curiosity hook a human would click, e.g. "Who Burned the
  Palaces? The Bronze Age Collapse, c. 1200 BC"; mystery framing is welcome,
  but do not state as fact anything the narration calls unknown; NOT a
  keyword-stuffed list; <=90 chars), hook_summary (2 sentences, accurate, no
  false certainty), tags (12-15, keywords live here and in the description),
  thumbnail_question (2-4 shocking words, usually a question, e.g.
  "WHO BURNED THEM?"), thumbnail_context (one short shocking context line,
  e.g. "THE EMPIRE THAT VANISHED IN ONE NIGHT"), thumbnail_era (short era
  badge, e.g. "c. 1200 BC"), thumbnail_variants (3 objects with question,
  context, era: three different shocking phrasings), thumbnail_text (same as
  thumbnail_question, legacy field).

JSON shape:
{{"chapters":["..."],"sources":["..."],"seo":{{"title":"...","hook_summary":"...",
"tags":["..."],"thumbnail_question":"...","thumbnail_context":"...",
"thumbnail_era":"...","thumbnail_variants":[{{"question":"...","context":"...","era":"..."}}],
"thumbnail_text":"..."}},
"scenes":[{{"narration":"...","visual_type":"establishing","image_prompt":"...",
"on_screen_text":"...","animation":"zoom_in","transition":"crossfade","sfx":"wind"}}]}}"""

def build_prompt(topic):
    return PROMPT.format(title=topic["title_angle"], category=topic["category"],
                         era=topic["era"], region=topic["region"], hook=topic["hook"])

def parse_package(text, topic):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("LLM response contained no JSON object")
    pkg = json.loads(text[start:end + 1])
    pkg["topic"] = topic
    return pkg

def _gemini(prompt, cfg):
    key = os.environ["GEMINI_API_KEY"]
    model = cfg["llm"]["gemini_model"]
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        json={"contents": [{"parts": [{"text": prompt}]}],
              "generationConfig": {"responseMimeType": "application/json", "temperature": 0.8}},
        timeout=180)
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]

def _openai_compat(prompt, url, key, model):
    r = requests.post(url, headers={"Authorization": f"Bearer {key}"},
                      json={"model": model, "temperature": 0.8,
                            "messages": [{"role": "user", "content": prompt}]}, timeout=180)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]

def generate_package(topic, cfg, log=print):
    """Gemini primary, Groq fallback, OpenRouter :free fallback. Raises if all fail."""
    prompt = build_prompt(topic)
    providers = []
    if os.environ.get("GEMINI_API_KEY"):
        providers.append(("gemini", lambda: _gemini(prompt, cfg)))
    if os.environ.get("GROQ_API_KEY"):
        providers.append(("groq", lambda: _openai_compat(
            prompt, "https://api.groq.com/openai/v1/chat/completions",
            os.environ["GROQ_API_KEY"], cfg["llm"]["groq_model"])))
    if os.environ.get("OPENROUTER_API_KEY"):
        providers.append(("openrouter", lambda: _openai_compat(
            prompt, "https://openrouter.ai/api/v1/chat/completions",
            os.environ["OPENROUTER_API_KEY"], cfg["llm"]["openrouter_model"])))
    if not providers:
        raise RuntimeError("No LLM key set: need GEMINI_API_KEY, GROQ_API_KEY, or OPENROUTER_API_KEY")
    errors = []
    for name, fn in providers:
        for attempt in range(cfg["llm"].get("max_retries", 3)):
            try:
                pkg = parse_package(fn(), topic)
                pkg["llm_provider"] = name
                log(f"[llm] package generated via {name}")
                return pkg
            except Exception as e:  # noqa: BLE001 - fall through to next provider
                errors.append(f"{name} attempt {attempt+1}: {e}")
                log(f"[llm] {errors[-1]}")
    raise RuntimeError("All LLM providers failed: " + " | ".join(errors))
