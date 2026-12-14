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
- American English. Narration total 1150-1400 words (8-10 minutes spoken).
- Structure: 30-second shocking-but-true hook, context, rising story in chapters,
  turning point, aftermath, "what it means today" ending, one soft subscribe line.
- NEVER invent facts, dates, quotes, statistics, or sources. Separate confirmed facts
  from theories/legends IN the narration ("historians believe...", "legend says...").
- 32-48 scenes. Each scene: narration (2-4 sentences), visual_type (mix of:
  establishing, map, timeline, portrait, artefact, diagram, chart, quote, chapter),
  image_prompt (cinematic, no text in image, historically plausible), on_screen_text
  (short name/place/date card), animation (zoom_in, zoom_out, pan_left, pan_right),
  transition (crossfade or dip), sfx (wind, sea, crowd, drums, bells, paper, footsteps, none).
- chapters: 5-7 chapter titles in order.
- sources: 3-6 real, named sources (books, museums, universities, encyclopedias).
- seo: title (curiosity + searchable keywords, no lies, <=95 chars), hook_summary
  (2 sentences), tags (12-15), thumbnail_text (2-5 bold words, NOT repeating the title).

JSON shape:
{{"chapters":["..."],"sources":["..."],"seo":{{"title":"...","hook_summary":"...",
"tags":["..."],"thumbnail_text":"..."}},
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
