# Animation upgrade evaluation — 2026-12-21

Goal: more animation in the posted videos, from a free repo, on
GitHub Actions (no GPU). One 45–60s sample first; daily pipeline only
after the user approves the sample. No upload from this work.

## Repos actually tested

| Repo | Version | Licence | Render method | Result here |
|---|---|---|---|---|
| HyperFrames (heygen-com) | 0.10.57 | Apache-2.0 | HTML/CSS/GSAP in headless Chrome, FFmpeg encode | CLI + `init` work. Render FAILS in this sandbox: it refuses the group-writable HOME/`~/.cache` and will not install Chrome (same blocker as 2026-12-14; a private `HYPERFRAMES_CACHE_DIR` still fails because parent dirs are group-writable). NOT used. On GitHub Actions (private HOME, Chrome preinstalled on ubuntu runners) it would likely work, but that is unverified — do not claim it until an Actions run renders a clip. |
| Revideo (@revideo/core/2d/renderer) | 0.11.0 | MIT | TypeScript scenes, Vite + Puppeteer headless Chrome | Install timed out at 240s downloading its browser (Puppeteer/Playwright payloads). NOT used. Actions-compatible in principle; heavy install + browser cache needed. |
| Motion Canvas (@motion-canvas/core) | 3.17.2 | MIT | TypeScript scenes, Vite editor, browser/FFmpeg export | Metadata checked only (core deps are light); rendering still needs a browser export step. Not integrated: it would duplicate the dossier modules we already have, in a second language/toolchain. |
| Manim | 0.22.1 | MIT | Python, Cairo/Pango, FFmpeg | Not installed: maths/diagram style does not match the approved vintage-dossier look, and system deps are heavy for Actions. |

Honest summary: no browser repo could be verified end-to-end in this
sandbox, so none is claimed as used. The upgrade below is procedural
PIL/FFmpeg (`src/anim2.py`), which runs identically here and on
Actions, CPU-only, 100% free.

## What was added (`src/anim2.py`)

New full-frame modules, dispatched by `visual_type`, each with
independently moving layers and strict text zones (module text top/
centre, captions in the ASS bottom zone, corner popups suppressed):

- `split` — before/after wipe: divider sweeps across with a red
  perforated edge and pin; each side slow-zooms in opposite
  directions; corner label plates (`split_labels`).
- `counter` — full-frame date counter: big year counts between the
  scene's own `counter: [start, end, suffix]` values (never invented
  here), tick ruler draws underneath, era label decodes cleanly.
- `route` — sea-route map: parchment chart, dashed red route draws
  place to place, glowing marker travels it, geo-ordered pins and
  label plates appear as each place is reached.
- `verdict` — finale: polaroid drops in, evidence stamp slams with
  shake, "THE CASE STAYS OPEN" decodes underneath.

Existing modules kept: parallax + particles, chapter decode, map,
timeline, board, newspaper, polaroids, case-file, intro, kinetic
word-sync captions, ASS date counter, stamp/popup overlays.

## Voice

`src/voice.py` gained a Kokoro-ONNX path (`kokoro_onnx_tts`): the same
approved Kokoro **am_adam** voice through ONNX Runtime instead of
torch — much lighter to install/cache on Actions. Model files are
read from `KOKORO_ONNX_MODEL` / `KOKORO_ONNX_VOICES`; if unset it
raises and the chain falls through, logging the actual voice used.
Order: kokoro (torch) → kokoro-onnx → edge-tts → gTTS. The narration
gate accepts `kokoro-onnx:` and still rejects mock/espeak/robotic
demo voices. Voice was NOT switched to am_michael (not approved).

## Sample

`tools/make_motion_upgrade_sample.py` renders a 45–60s factual
Bronze Age excerpt (split → chapter → route → counter → artefact →
verdict) with real Kokoro am_adam, faster-whisper word alignment,
kinetic captions and two-pass loudnorm mastering to −14 LUFS.
Master + 720p preview land in `files/test/motion-upgrade-sample*.mp4`
(outside the repo). Nothing is uploaded or scheduled.

## Daily wiring (user approved sample 2026-12-21)

`visuals.assign_anim2_scenes` runs inside `normalize_scenes` (called by
the daily pipeline before quality gates and again by
`build_scene_visuals`; it is idempotent). In a typical 34–40 scene
video it selects 5–7 anim2 scenes, never back to back, same type at
least 5 scenes apart:

- `verdict` x1 — always the final scene.
- `counter` x1–2 — timeline/date beats; both years must be stated in
  the scene narration/on-screen text/timeline_dates, otherwise the
  scene stays a timeline module. Numbers are never invented.
- `route` x1–2 — map/place beats naming at least two places in the
  narration; pins come only from those stated places, otherwise the
  scene stays a map module. Route needs no scene image, so it does
  not burn image-provider quota.
- `split` x2 — destruction/contrast beats (one early, one mid/late),
  BEFORE/AFTER labels unless the script supplies its own.

The LLM prompt now asks for these types and data fields, but the
deterministic planner guarantees the wiring even if the script omits
them, and validates/reverts any LLM-chosen anim2 scene whose data is
missing, excess, adjacent, or (verdict) not final. Quality gates cap
anim2 at 7, forbid back-to-back anim2, and re-check counter/route
data. Existing gates are unchanged: card cap, duplicate/fallback
caps, loudness, popups, caption sync, thumbnail formula, OAuth
preflight fail-fast.

Voice on Actions: torch Kokoro `am_adam` stays primary (proven on
Actions 2026-12-14). Workflows also install `kokoro-onnx` and
download/cache the free model files (~338 MB, SHA-256 verified,
atomic download) from the kokoro-onnx GitHub release, pointing
`KOKORO_ONNX_MODEL`/`KOKORO_ONNX_VOICES` at the cache. If that
download fails the step is non-fatal and the chain falls through
honestly, logging the actual voice. One provider sticks for the
whole video; a failed provider is not retried on every scene.
