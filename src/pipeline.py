"""History They Buried pipeline.

Examples:
  python -m src.pipeline --mode test --mock --no-upload
  python -m src.pipeline --mode test --no-upload
  python -m src.pipeline --mode daily --slot noon
  python -m src.pipeline --mode daily --slot evening --no-upload
"""
import argparse, json, sys
from pathlib import Path

from . import audio, captions, llm, mockdata, qc, render, seo, thumbnail, visuals, voice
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
        topic_id=None, config_path=None):
    cfg = load_config(config_path)
    if mock:
        no_upload = True  # mock must NEVER upload
    topics, ledger = load_topics(), load_ledger()
    topic = pick_topic(topics, ledger, topic_id)
    log(f"[pipeline] mode={mode} slot={slot} mock={mock} topic={topic['id']} {topic['title_angle']}")

    pkg = mockdata.mock_package(topic) if mock else llm.generate_package(topic, cfg, log)
    visuals.normalize_scenes(pkg, log=log)  # ban charts, cap cards (hard gate next)
    warnings = script_gates(pkg, cfg, mock=mock)
    for w in warnings:
        log(f"[quality] warning: {w}")

    out = Path(output_dir) if output_dir else ROOT / "output" / f"{mode}-{topic['id']}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "package.json").write_text(json.dumps(pkg, indent=2, ensure_ascii=False))

    images, attributions, visual_sources = visuals.build_scene_visuals(
        pkg, out / "scenes", cfg, mock=mock, log=log)
    voice_paths, durations, voice_used = voice.synthesize_scenes(
        pkg["scenes"], out / "voice", cfg, mock=mock, log=log)
    voice.narration_gate(voice_used, durations, pkg["scenes"], mock=mock)
    narration = voice.concat_wavs(voice_paths, out / "narration.wav")
    total = sum(durations)

    cues = captions.scene_cues(pkg["scenes"], durations)
    ass_path = out / "captions.ass"; ass_path.write_text(captions.build_ass(cues))
    srt_path = out / "captions.srt"; srt_path.write_text(captions.build_srt(cues))

    bed = audio.synth_bed(out / "bed.wav", total + 2)
    sfx_events, t = [], 0.0
    for scene, dur in zip(pkg["scenes"], durations):
        kind = scene.get("sfx", "none")
        if kind and kind != "none":
            p = audio.synth_sfx(out / f"sfx-{kind}-{int(t)}.wav", kind)
            sfx_events.append((p, t))
        t += dur
    mixed = audio.mix_audio(narration, bed, out / "mixed.wav", sfx_events)

    video = render.render_video(images, pkg["scenes"], durations, mixed, ass_path,
                                out / "video.mp4", out / "clips", log=log)
    thumb_base, thumb_source = visuals.build_thumbnail_base(
        pkg, out / "thumbnails", cfg, images, mock=mock, log=log)
    thumbs = thumbnail.make_variants(thumb_base, pkg, out / "thumbnails",
                                     count=3 if mode == "test" else 1)
    for th in thumbs:
        th["base_source"] = thumb_source
    for th in thumbs:
        log(f"[thumbnail] {th}")

    report = qc.run_qc(video, out, mock=mock, log=log, scene_images=images)
    report["voice_used"] = voice_used
    report["visual_sources"] = visual_sources
    report["thumbnails"] = thumbs
    if not mock:
        script_text = " ".join(s["narration"] for s in pkg["scenes"])
        report["transcript_check"] = qc.whisper_verify(narration, script_text, log)
    (out / "qc-report.json").write_text(json.dumps(report, indent=2))
    if not report["passed"]:
        raise RuntimeError(f"QC failed, refusing to upload: {report['errors']}")

    chapters = chapter_timestamps(pkg, durations)
    description = seo.build_description(pkg, cfg, chapters, attributions)
    tags = seo.build_tags(pkg, cfg)
    title = seo.clean_title(pkg["seo"]["title"])
    (out / "seo.json").write_text(json.dumps(
        {"title": title, "description": description, "tags": tags}, indent=2, ensure_ascii=False))

    result = {"topic_id": topic["id"], "title": title, "video": str(video),
              "output_dir": str(out), "voice_used": voice_used, "mock": mock,
              "uploaded": False, "video_id": None, "publish_at": None}

    if mode == "daily" and not no_upload:
        from . import youtube
        publish_at = publish_at_iso(slot, min_lead_minutes=cfg["publish"]["min_lead_minutes"])
        video_id = youtube.upload_scheduled(
            video, title, description, tags, publish_at, cfg,
            thumbnail_path=thumbs[0]["path"], srt_path=str(srt_path),
            playlist_name=topic["category"], log=log)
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
    a = ap.parse_args(argv)
    try:
        run(a.mode, a.slot, a.mock, a.no_upload, a.output_dir, a.topic_id, a.config)
    except Exception as e:
        print(f"[pipeline] FAILED: {e}", file=sys.stderr, flush=True)
        raise SystemExit(1)

if __name__ == "__main__":
    main()
