"""History They Buried pipeline.

Examples:
  python -m src.pipeline --mode test --mock --no-upload
  python -m src.pipeline --mode test --no-upload
  python -m src.pipeline --mode daily --slot noon
  python -m src.pipeline --mode daily --slot evening --no-upload
"""
import argparse, json, sys
from pathlib import Path

from . import align, audio, captions, llm, mockdata, motion, qc, render, repair, seo, seo_audit, shorts, thumbnail, visuals, voice
from .config import ROOT, load_config
from .quality import script_gates
from .scheduling import publish_at_iso
from .topics import load_ledger, load_topics, mark_used, pick_topic, save_ledger

def log(msg):
    print(msg, flush=True)

def chapter_timestamps(pkg, durations):
    """Map chapter titles onto scene starts, evenly spread."""
    chapters = pkg.get("chapters") or ["Introduction"]
    starts, t = [], 0.0
    for d in durations:
        starts.append(t); t += d
    out = []
    for i, name in enumerate(chapters):
        idx = min(int(i * len(durations) / len(chapters)), len(durations) - 1)
        out.append((0.0 if i == 0 else starts[idx], name))
    return out

def run(mode="test", slot="noon", mock=False, no_upload=False, output_dir=None,
        topic_id=None, config_path=None, publish_offset_days=0):
    cfg = load_config(config_path)
    if mock:
        no_upload = True  # mock must NEVER upload
    topics, ledger = load_topics(), load_ledger()
    if mode == "daily" and not no_upload and not mock:
        target = publish_at_iso(slot, min_lead_minutes=cfg["publish"]["min_lead_minutes"],
                                offset_days=publish_offset_days)
        for u in ledger.get("used_topics", []):
            if u.get("publish_at") == target and u.get("video_id"):
                log(f"[pipeline] slot {slot} {target} already scheduled "
                    f"(video {u['video_id']}); skipping duplicate run")
                return {"skipped": True, "publish_at": target,
                        "video_id": u["video_id"], "uploaded": False}
    if mode == "daily" and not no_upload and not mock:
        # Fail fast (before script/render) if YouTube auth is broken, so a
        # dead refresh token never burns image quota or an hour of render.
        from . import youtube as _yt
        _yt.access_token()
        log("[pipeline] youtube OAuth preflight OK")
    topic = pick_topic(topics, ledger, topic_id)
    log(f"[pipeline] mode={mode} slot={slot} mock={mock} topic={topic['id']} {topic['title_angle']}")

    pkg = mockdata.mock_package(topic) if mock else llm.generate_package(topic, cfg, log)
    # Deterministic formatting repairs first (thumbnail question, title,
    # chapters, scene count, missing fields...) so a small LLM miss
    # never kills the run at the gate; gates themselves stay hard.
    repair.repair_package(pkg, cfg, log=log, mock=mock)
    visuals.normalize_scenes(pkg, log=log)  # ban charts, cap cards (hard gate next)
    warnings = script_gates(pkg, cfg, mock=mock)
    for w in warnings:
        log(f"[quality] warning: {w}")

    out = Path(output_dir) if output_dir else ROOT / "output" / f"{mode}-{topic['id']}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "package.json").write_text(json.dumps(pkg, indent=2, ensure_ascii=False))

    # Reserve the dedicated shocked-face thumbnail base FIRST: it is a
    # hard upload gate, so it gets first claim on the day's FLUX quota
    # instead of whatever is left after ~30 scene images.
    thumb_base, thumb_source = visuals.try_dedicated_thumbnail_base(
        pkg, out / "thumbnails", cfg, mock=mock, log=log)
    if mode == "daily" and not no_upload and not mock \
            and thumb_source != "cloudflare-flux":
        # Upload is already impossible today (thumbnail gate at the
        # end); fail now instead of burning scene quota + render time.
        raise RuntimeError(
            "thumbnail gate (early): dedicated shocked-face FLUX base "
            "unavailable before scene visuals; refusing to burn image "
            "quota and render time on a video that cannot upload. "
            "Cloudflare quota resets 00:00 UTC / 05:30 IST.")
    images, attributions, visual_sources = visuals.build_scene_visuals(
        pkg, out / "scenes", cfg, mock=mock, log=log)
    visuals.assert_visual_quality(visual_sources, mock=mock)
    log(f"[visuals] quality gate OK: {visual_sources}")
    voice_paths, durations, voice_used = voice.synthesize_scenes(
        pkg["scenes"], out / "voice", cfg, mock=mock, log=log)
    voice.narration_gate(voice_used, durations, pkg["scenes"], mock=mock)
    narration = voice.concat_wavs(voice_paths, out / "narration.wav")
    total = sum(durations)

    # word-level alignment: highlight/popup/counter sync to spoken words
    word_times = (None if mock else
                  align.align_scenes(voice_paths, pkg["scenes"], durations, log=log))
    cues = captions.scene_cues(pkg["scenes"], durations)
    ass_path = out / "captions.ass"
    ass_path.write_text(captions.build_ass(cues, pkg['scenes'], durations,
                                           word_times=word_times))
    srt_path = out / "captions.srt"; srt_path.write_text(captions.build_srt(cues))

    bed = audio.synth_bed(out / "bed.wav", total + 2)
    sfx_events, t = [], 0.0
    _sfx_cache = {}
    def _sfx(kind, at):
        if kind not in _sfx_cache:
            _sfx_cache[kind] = audio.synth_sfx(out / f"sfx-{kind}.wav", kind)
        sfx_events.append((_sfx_cache[kind], at))
    from . import motion as _motion
    for idx, (scene, dur) in enumerate(zip(pkg["scenes"], durations)):
        kind = scene.get("sfx", "none")
        if kind and kind != "none":
            _sfx(kind, t)
        # dossier landings: whoosh on scene change, pin on popup beats,
        # stamp thud on destruction, boom on chapter, shutter on reveals
        if idx:
            _sfx("whoosh", max(t - 0.25, 0))
        if scene.get("visual_type") == "chapter":
            _sfx("boom", t + 0.2)
        preset = _motion.preset_for_scene(scene, idx)
        if preset["name"] == "destruction":
            _sfx("stamp", t + min(dur * 0.55, dur - 1.6))
            _sfx("shutter", t + 0.3)
        for beat in _motion.beat_plan(scene, dur, idx,
                                          word_times[idx] if word_times else None)[1:]:
            if beat.get("popup"):
                _sfx("pin", t + beat.get("popup_at", beat["start"] + 0.15))
        t += dur
    mixed = audio.mix_audio(narration, bed, out / "mixed.wav", sfx_events)

    video = render.render_video(images, pkg["scenes"], durations, mixed, ass_path,
                                out / "video.mp4", out / "clips", log=log,
                                topic=pkg.get("topic"), word_times=word_times)
    if thumb_base is None:
        # Test/mock preview only (daily upload runs fail fast above):
        # fall back to the best scene image for the preview thumbnail.
        thumb_base = visuals.pick_thumbnail_base(images, pkg["scenes"])
        thumb_source = "scene-fallback"
        log(f"[thumbnail] fallback base: {thumb_base}")
    thumbs = thumbnail.make_variants(thumb_base, pkg, out / "thumbnails",
                                     count=3 if mode == "test" else 1)
    for th in thumbs:
        th["base_source"] = thumb_source
    for th in thumbs:
        log(f"[thumbnail] {th}")

    report = qc.run_qc(video, out, mock=mock, log=log, scene_images=images,
                       scenes=pkg['scenes'], durations=durations)
    report["voice_used"] = voice_used
    report["visual_sources"] = visual_sources
    report["thumbnails"] = thumbs
    # Write the QC report BEFORE the optional transcript check so a
    # failure there can never mask the real QC errors.
    (out / "qc-report.json").write_text(json.dumps(report, indent=2))
    if not mock:
        script_text = " ".join(s["narration"] for s in pkg["scenes"])
        try:
            report["transcript_check"] = qc.whisper_verify(
                narration, script_text, log)
        except Exception as e:  # noqa: BLE001 - optional check
            report["transcript_check"] = {"skipped": True,
                                          "error": str(e)[:300]}
        (out / "qc-report.json").write_text(json.dumps(report, indent=2))
    if not report["passed"]:
        raise RuntimeError(f"QC failed, refusing to upload: {report['errors']}")

    chapters = chapter_timestamps(pkg, durations)
    description = seo.build_description(pkg, cfg, chapters, attributions)
    tags = seo.build_tags(pkg, cfg)
    title = seo_audit.repair_title_case(
        seo.clean_title(pkg["seo"]["title"]), seo.primary_keyword(pkg))
    audit = seo_audit.audit_seo(title, description, tags, pkg,
                                thumbnail_present=bool(thumbs))
    log(f"[seo-audit] score {audit['score']}/100 grade {audit['grade']} "
        f"keyword={audit['keyword']!r}")
    for w in audit["warnings"]:
        log(f"[seo-audit] warning: {w}")
    (out / "seo-audit.json").write_text(json.dumps(audit, indent=2))
    (out / "seo.json").write_text(json.dumps(
        {"title": title, "description": description, "tags": tags}, indent=2, ensure_ascii=False))

    result = {"topic_id": topic["id"], "title": title, "video": str(video),
              "output_dir": str(out), "voice_used": voice_used, "mock": mock,
              "uploaded": False, "video_id": None, "publish_at": None}

    if mode == "daily" and not no_upload and thumb_source != "cloudflare-flux":
        raise RuntimeError(
            "thumbnail gate: dedicated shocked-face FLUX base unavailable "
            f"(source={thumb_source}); refusing to upload with a fallback "
            "thumbnail that breaks the approved formula")
    if mode == "daily" and not no_upload:
        from . import youtube
        publish_at = publish_at_iso(slot, min_lead_minutes=cfg["publish"]["min_lead_minutes"], offset_days=publish_offset_days)
        playlist_title, playlist_desc = seo.playlist_for(topic)
        video_id = youtube.upload_scheduled(
            video, title, description, tags, publish_at, cfg,
            thumbnail_path=thumbs[0]["path"], srt_path=str(srt_path),
            playlist_name=playlist_title,
            playlist_description=playlist_desc,
            comment_text=seo.build_pinned_comment(pkg), log=log)
        result.update(uploaded=True, video_id=video_id, publish_at=publish_at)
        # Ledger semantics: mark used ONLY after successful scheduled upload (daily)
        mark_used(ledger, topic, video_id=video_id, publish_at=publish_at, mode="daily")
        save_ledger(ledger)
    elif mode == "test" and not mock:
        # Test render succeeded and awaits owner review; mark so it is not repeated.
        mark_used(ledger, topic, mode="test")
        save_ledger(ledger)
    else:
        log("[pipeline] ledger NOT updated (mock or no-upload daily dry run)")

    # Shorts funnel: always generate 2 vertical Shorts + SEO metadata
    # (non-fatal). Auto-upload is config-gated off by default: 2 long
    # + 4 Shorts/day would approach the 10,000-unit API quota.
    try:
        long_url = (f"https://www.youtube.com/watch?v={result['video_id']}"
                    if result.get("video_id") else "")
        made = shorts.generate_shorts(video, pkg, durations, cfg,
                                      out / "shorts", long_url, log=log)
        result["shorts"] = made
        if (cfg.get("shorts") or {}).get("auto_upload") and result.get("uploaded"):
            from datetime import datetime, timedelta, timezone
            from . import youtube as _yt
            base = datetime.fromisoformat(
                result["publish_at"].replace("Z", "+00:00"))
            for i, sh in enumerate(made):
                at = base + timedelta(hours=6 if i == 0 else 24)
                sid = _yt.upload_scheduled(
                    sh["path"], sh["title"], sh["description"], sh["tags"],
                    at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    cfg, log=log)
                sh["video_id"] = sid
                log(f"[shorts] uploaded scheduled {sid} at {at}")
    except Exception as e:  # noqa: BLE001 - funnel must never fail the long video
        log(f"[shorts] WARNING generation/upload failed (non-fatal): {e}")

    (out / "result.json").write_text(json.dumps(result, indent=2))
    log(f"[pipeline] done: {json.dumps(result)}")
    return result

def main(argv=None):
    ap = argparse.ArgumentParser(description="History They Buried documentary pipeline")
    ap.add_argument("--mode", choices=["test", "daily"], default="test")
    ap.add_argument("--slot", choices=["noon", "evening"], default="noon")
    ap.add_argument("--mock", action="store_true", help="offline smoke mode; never uploads")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--output-dir", default=None)
    ap.add_argument("--topic-id", default=None)
    ap.add_argument("--config", default=None)
    ap.add_argument("--publish-offset-days", type=int, default=0, help="schedule this many days ahead (1 = tomorrow)")
    a = ap.parse_args(argv)
    try:
        run(a.mode, a.slot, a.mock, a.no_upload, a.output_dir, a.topic_id, a.config, publish_offset_days=a.publish_offset_days)
    except Exception as e:
        print(f"[pipeline] FAILED: {e}", file=sys.stderr, flush=True)
        raise SystemExit(1)

if __name__ == "__main__":
    main()
