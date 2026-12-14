# History They Buried — Free Documentary Automation

Fully automated, 100% free pipeline for the YouTube channel
**History They Buried** ([@HistoryTheyBuriedTV](https://www.youtube.com/@HistoryTheyBuriedTV)),
targeting a USA / English-speaking documentary audience.

Two 7–9 minute documentaries per day, scheduled for **12:00 PM and 7:00 PM
America/New_York**, built on GitHub Actions with no paid APIs and no credit card.

## How it works

```
topic bank (115 topics) + ledger (never repeat)
  -> LLM script + storyboard + SEO JSON   (Gemini -> Groq -> OpenRouter :free)
  -> quality gates (words, hook, chapters, sources, no repeats, visual variety)
  -> visuals per scene
       licence-filtered Wikimedia Commons photo
       -> Cloudflare Workers AI FLUX.1 schnell (prompt+steps only)
       -> AI Horde anonymous fallback
       -> local Pillow map / timeline / chart / quote / chapter cards
  -> Kokoro TTS (am_adam) -> Edge TTS -> gTTS   (actual voice logged)
  -> ASS burned captions (keyword highlight) + SRT
  -> synthesized ambient bed + SFX, sidechain ducking, loudnorm -14 LUFS
  -> Advanced-motion dossier render (1920x1080): 2.5D parallax layers,
     beat splitting (visual change every 2-4s), popup tags for spoken
     names/dates/numbers, particle overlays (embers/dust/snow/rain),
     light-leak pulse, film scratches/grain, sepia dossier grade,
     torn-paper labels, stamp slams, whip/flash/wipe transitions,
     animated modules: chapter decode, map pins+dashed route, timeline
     film-strip thread, connection board, newspaper slam, polaroids,
     case-file split, intro card, quote typewriter; kinetic word-pop
     captions + counting numbers; motion-score QC (slideshow detection)
  -> Pillow thumbnail (3 variants in test mode) + small-size readability check
  -> QC gates (ffprobe, black/freeze/silence detect, loudness, contact sheet)
  -> YouTube scheduled upload (publishAt Eastern), playlist, thumbnail, SRT
  -> ledger committed only after successful scheduled upload
```

Facts are separated from legends in the narration, sources are listed in every
description, AI illustrations are disclosed, and a broken video is never uploaded —
the run fails loudly and the outputs are saved as a workflow artifact.

## Quick start (local)

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m src.pipeline --mode test --mock --no-upload   # offline smoke render
```

Mock mode is fully offline, clearly labelled MOCK, and can never upload.

## GitHub setup

See [docs/SETUP_HINGLISH.md](docs/SETUP_HINGLISH.md) for the step-by-step
secrets/OAuth guide. Secrets live only in GitHub Secrets — never in code or chat:

`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`,
`CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`,
`YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`

## Workflows

- `.github/workflows/test-video.yml` — manual test build, never uploads,
  outputs saved as an artifact for review.
- `.github/workflows/daily.yml` — two cron runs/day preparing the noon and
  evening Eastern slots, plus manual dispatch. Commits `data/ledger.json`
  after each successful scheduled upload.

Enable the daily schedule only after reviewing and approving a test video.

## Optional quality upgrades

`requirements-optional.txt` holds heavy extras (Kokoro, faster-whisper, rembg).
The pipeline runs without them and logs every skip. Real-ESRGAN / Depth
Anything parallax are hooks only — check model licences before installing
(Depth Anything V2 Small is Apache-2.0; larger variants are non-commercial).
