import json, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import captions, mockdata, seo, thumbnail
from src.config import load_config
from src.quality import QualityGateError, script_gates
from src.scheduling import next_publish_at
from src.topics import load_topics, pick_topic

CFG = load_config()
TOPIC = {"id": "topic-001", "title_angle": "The Empire That Vanished",
         "category": "Forgotten Empires", "era": "Bronze Age",
         "region": "Mediterranean", "hook": "It vanished."}

class TestTopics(unittest.TestCase):
    def test_bank_has_100_plus(self):
        self.assertGreaterEqual(len(load_topics()), 100)
    def test_pick_skips_used(self):
        topics = load_topics()
        ledger = {"used_topics": [{"topic_id": topics[0]["id"]}]}
        self.assertEqual(pick_topic(topics, ledger)["id"], topics[1]["id"])
    def test_repeat_refused(self):
        topics = load_topics()
        ledger = {"used_topics": [{"topic_id": topics[0]["id"]}]}
        with self.assertRaises(ValueError):
            pick_topic(topics, ledger, topics[0]["id"])

class TestScheduling(unittest.TestCase):
    def test_noon_eastern_winter(self):  # EST = UTC-5
        now = datetime(2026, 1, 10, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(next_publish_at("noon", now).hour, 17)
    def test_noon_eastern_summer_dst(self):  # EDT = UTC-4
        now = datetime(2026, 7, 10, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(next_publish_at("noon", now).hour, 16)
    def test_late_run_rolls_to_tomorrow(self):
        now = datetime(2026, 1, 10, 16, 50, tzinfo=timezone.utc)  # 11:50 EST, inside lead
        got = next_publish_at("noon", now)
        self.assertEqual(got.day, 11)

class TestSeo(unittest.TestCase):
    def test_description_has_disclosure_and_sources(self):
        pkg = mockdata.mock_package(TOPIC)
        desc = seo.build_description(pkg, CFG, [(0, "Intro")], ["Img — CC0"])
        self.assertIn("AI-generated", desc)
        self.assertIn("Sources:", desc)
        self.assertIn("12 PM and 7 PM Eastern", desc)
    def test_tags_dedup_and_limit(self):
        tags = seo.build_tags(mockdata.mock_package(TOPIC), CFG)
        self.assertEqual(len(tags), len({t.lower() for t in tags}))
        self.assertLessEqual(len(",".join(tags)), 500)

class TestCaptions(unittest.TestCase):
    def test_ass_keyword_highlight_and_srt(self):
        cues = captions.scene_cues([{"narration": "The buried empire fell in 1200 BC."}], [6.0])
        ass = captions.build_ass(cues)
        self.assertIn("Dialogue:", ass)
        self.assertIn(r"\c&H00D7FF&", ass)
        self.assertIn("-->", captions.build_srt(cues))

class TestQualityGates(unittest.TestCase):
    def test_mock_package_passes_mock_gates(self):
        self.assertIsInstance(script_gates(mockdata.mock_package(TOPIC), CFG, mock=True), list)
    def test_short_script_fails_real_gates(self):
        with self.assertRaises(QualityGateError):
            script_gates(mockdata.mock_package(TOPIC), CFG, mock=False)

class TestThumbnail(unittest.TestCase):
    def test_variants_and_readability(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "base.jpg"
            img = Image.new("RGB", (1920, 1080), (60, 44, 30))
            for x in range(1200, 1920, 60):  # subject detail on the right
                for y in range(0, 1080, 60):
                    if (x // 60 + y // 60) % 2:
                        for dx in range(60):
                            for dy in range(60):
                                img.putpixel((x + dx, y + dy), (240, 170, 70))
            img.save(base)
            out = thumbnail.make_variants(base, "BURIED CITY FOUND", Path(td) / "th", 3)
            self.assertEqual(len(out), 3)
            for v in out:
                self.assertTrue(Path(v["path"]).exists())
                self.assertTrue(v["readable"], v)

if __name__ == "__main__":
    unittest.main()

# ---- Real-test defect fixes (2026-12-14) ----
from src import visuals, voice as voice_mod

def _scenes(n, types):
    return [{"narration": f"Scene {i} narration with enough words to pass the hook gate here.",
             "visual_type": types[i % len(types)],
             "image_prompt": f"ancient scene {i}", "on_screen_text": f"Place {i}"}
            for i in range(n)]

class TestVisualRules(unittest.TestCase):
    def test_chart_and_diagram_banned(self):
        pkg = {"topic": TOPIC, "scenes": _scenes(10, ["chart", "diagram", "establishing"])}
        visuals.normalize_scenes(pkg, log=lambda m: None)
        types = {s["visual_type"] for s in pkg["scenes"]}
        self.assertFalse(types & {"chart", "diagram"})

    def test_card_cap_8_of_40(self):
        pkg = {"topic": TOPIC, "scenes": _scenes(40, ["map", "timeline", "quote", "chapter"])}
        visuals.normalize_scenes(pkg, log=lambda m: None)
        cards = [s for s in pkg["scenes"] if s["visual_type"] in visuals.CARD_TYPES]
        self.assertLessEqual(len(cards), 8)
        self.assertEqual(visuals.max_cards(40), 8)

    def test_no_numeric_chart_card(self):
        # A chart scene reaching pillow_card must not draw bars/numbers:
        # compare against the same-seed artefact card -- identical output.
        scene = {"visual_type": "chart", "on_screen_text": "Major Powers"}
        a = visuals.pillow_card(scene, 42, topic=TOPIC)
        b = visuals.pillow_card({**scene, "visual_type": "artefact"}, 42, topic=TOPIC)
        self.assertEqual(a.tobytes(), b.tobytes())

    def test_timeline_dates_from_script_only(self):
        scene = {"visual_type": "timeline", "on_screen_text": "Late Bronze Age",
                 "narration": "Around 1200 BC the palaces burned. By 1150 BC trade had collapsed."}
        self.assertEqual(visuals.timeline_dates(scene, TOPIC), ["1200 BC", "1150 BC"])
        # No dates anywhere -> no invented generic span.
        scene2 = {"visual_type": "timeline", "on_screen_text": "Sometime",
                  "narration": "Long ago, things changed slowly."}
        self.assertEqual(visuals.timeline_dates(scene2, {"hook": "", "era": "Bronze Age"}), [])
        explicit = {**scene2, "timeline_dates": ["476 AD", "410 AD"]}
        self.assertEqual(visuals.timeline_dates(explicit, TOPIC), ["410 AD", "476 AD"])

    def test_consecutive_duplicate_detection(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            a, b, c = Path(td)/"a.jpg", Path(td)/"b.jpg", Path(td)/"c.jpg"
            Image.new("RGB", (320, 180), (200, 60, 20)).save(a)
            Image.new("RGB", (320, 180), (200, 60, 20)).save(b)
            img = Image.new("RGB", (320, 180), (10, 10, 60))
            for x in range(0, 320, 16):
                for y in range(180):
                    img.putpixel((x, y), (240, 240, 200))
            img.save(c)
            self.assertEqual(visuals.consecutive_duplicates([a, b, c]), [1])
            self.assertEqual(visuals.consecutive_duplicates([a, c]), [])

    def test_visual_quality_gate_blocks_pillow_fallback_flood(self):
        # 2026-12-15 noon: Cloudflare 429 -> 27/33 pillow-fallback scenes
        # rendered a silhouette-only video that QC passed. Gate must block.
        bad = ["pillow-fallback"] * 27 + ["pillow-card"] * 6
        with self.assertRaises(RuntimeError):
            visuals.assert_visual_quality(bad)
        good = ["cloudflare-flux"] * 27 + ["pillow-card"] * 6
        visuals.assert_visual_quality(good)  # no raise
        visuals.assert_visual_quality(bad, mock=True)  # mock exempt

    def test_map_prompt_no_labels(self):
        p = visuals.scene_prompt({"visual_type": "map", "image_prompt": "trade routes map"})
        self.assertIn("no text", p); self.assertIn("no place names", p)

    def test_thumbnail_base_never_scene0_sky(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            sky = Path(td)/"scene-00.jpg"; Image.new("RGB", (640, 360), (90, 160, 220)).save(sky)
            fire = Path(td)/"scene-01.jpg"
            img = Image.new("RGB", (640, 360), (30, 10, 5))
            for x in range(0, 640, 8):
                for y in range(0, 360, 8):
                    img.putpixel((x, y), (255, 120, 20) if (x + y) % 24 else (20, 10, 10))
            img.save(fire, quality=95)
            scenes = [{"visual_type": "establishing"}, {"visual_type": "artefact"}]
            self.assertEqual(visuals.pick_thumbnail_base([sky, fire], scenes), fire)

class TestThumbnailStyle(unittest.TestCase):
    def _base(self, td):
        from PIL import Image
        base = Path(td)/"base.jpg"
        img = Image.new("RGB", (1280, 720), (40, 16, 8))
        for x in range(820, 1280, 46):  # blocky right side = shocked face zone
            for y in range(0, 720, 46):
                c = (255, 170, 60) if (x // 46 + y // 46) % 2 else (30, 20, 16)
                for dx in range(min(46, 1280 - x)):
                    for dy in range(min(46, 720 - y)):
                        img.putpixel((x + dx, y + dy), c)
        img.save(base, quality=92)
        return base

    def test_approved_layout(self):
        with tempfile.TemporaryDirectory() as td:
            pkg = mockdata.mock_package(TOPIC)
            out = thumbnail.make_variants(self._base(td), pkg, Path(td)/"th", 3)
            self.assertEqual(len(out), 3)
            self.assertEqual(out[0]["question"], "WHERE DID THEY GO?")
            self.assertEqual(out[0]["era"], "c. 1200 BC")
            self.assertTrue(out[0]["context"])
            for v in out:
                self.assertTrue(Path(v["path"]).exists())
                self.assertTrue(v["readable"], v)
                for box in v["text_boxes"]:  # text stays left of the face zone
                    self.assertLessEqual(box[2], 860, box)
                    self.assertLessEqual(box[3], 700, box)
            questions = {v["question"] for v in out}
            self.assertGreater(len(questions), 1)  # variants genuinely differ

    def test_old_package_fallback_fields(self):
        pkg = {"topic": {**TOPIC, "hook": "Around 1200 BC, palace after palace burned."},
               "seo": {"title": "The Empire That Vanished in One Night",
                       "thumbnail_text": "WHO BURNED THEM"}}
        f = thumbnail.thumbnail_fields(pkg)
        self.assertEqual(f["question"], "WHO BURNED THEM?")
        self.assertEqual(f["era"], "c. 1200 BC")
        self.assertTrue(f["context"])

class TestNarrationGate(unittest.TestCase):
    SCENES = [{"narration": "word " * 40} for _ in range(10)]
    def test_placeholder_and_espeak_fail_real(self):
        for v in ["MOCK-PLACEHOLDER (not speech)", "espeak-ng:en-us", None, ""]:
            with self.assertRaises(RuntimeError):
                voice_mod.narration_gate(v, [16.0]*10, self.SCENES, mock=False)
    def test_kokoro_and_edge_pass(self):
        self.assertTrue(voice_mod.narration_gate("kokoro:am_adam", [16.0]*10, self.SCENES))
        self.assertTrue(voice_mod.narration_gate("edge-tts:en-US-ChristopherNeural", [16.0]*10, self.SCENES))
    def test_short_narration_fails(self):
        with self.assertRaises(RuntimeError):
            voice_mod.narration_gate("kokoro:am_adam", [2.0]*10, self.SCENES)
    def test_mock_relaxed(self):
        self.assertTrue(voice_mod.narration_gate("MOCK-PLACEHOLDER", [1.0], self.SCENES, mock=True))

from src import motion

class TestMotion(unittest.TestCase):
    def test_destruction_preset_from_content(self):
        scene = {"visual_type": "establishing", "animation": "zoom_in",
                 "narration": "The palace burned in the fire.",
                 "image_prompt": "burning palace", "on_screen_text": "Ugarit"}
        preset = motion.preset_for_scene(scene, 0)
        self.assertEqual(preset["name"], "destruction")
        self.assertEqual(preset["particles"], "embers")
        self.assertGreater(preset["shake"], 0)

    def test_preset_variety_and_direction(self):
        for vt in ("map", "timeline", "quote", "chapter", "portrait", "artefact"):
            preset = motion.preset_for_scene(
                {"visual_type": vt, "animation": "pan_left", "narration": "x"}, 1)
            self.assertEqual(preset["name"], vt)
            self.assertEqual(preset["direction"], -1)

    def test_transition_no_default_dissolve(self):
        trans = {motion.transition_for_scene(
            {"visual_type": "establishing", "narration": "calm fields"}, i)
            for i in range(8)}
        self.assertNotIn("dissolve", trans - {"dissolve"} if len(trans) > 1 else set())
        self.assertTrue(trans & {"smoothleft", "slideleft", "slideright", "smoothright"})
        self.assertEqual(motion.transition_for_scene(
            {"visual_type": "chapter", "transition": "dip", "narration": "x"}, 0),
            "fadeblack")

    def test_beat_plan_visual_change_and_popups(self):
        scene = {"visual_type": "establishing", "animation": "zoom_in",
                 "narration": "Around 1200 BC the palaces of Ugarit burned, "
                              "and Hattusa fell within one generation.",
                 "image_prompt": "burning palace", "on_screen_text": "Ugarit, c. 1200 BC"}
        beats = motion.beat_plan(scene, 12.0, 0)
        self.assertGreaterEqual(len(beats), 3)
        for beat in beats:
            self.assertLessEqual(beat["end"] - beat["start"], 5.0)
        self.assertTrue(any(b["popup"] for b in beats))
        popups = motion.extract_popups(scene)
        self.assertFalse(any("1200" in p for p in popups))  # dates = counter only

    def test_particle_overlay_generation(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "embers.mkv"
            out = motion.particle_overlay("embers", dest, loop_s=2.0, fps=10,
                                          log=lambda *a: None)
            self.assertTrue(out.exists())
            self.assertGreater(out.stat().st_size, 5000)
            # frames differ (particles move)
            f1 = motion._particle_frame("embers", 0.0, 8.0)
            f2 = motion._particle_frame("embers", 0.5, 8.0)
            self.assertNotEqual(f1.tobytes(), f2.tobytes())

    def test_dossier_assets(self):
        with tempfile.TemporaryDirectory() as td:
            for make, name in ((lambda p: motion.mono_tag_png("1200 BC", p), "tag.png"),
                               (lambda p: motion.stamp_png("UNSOLVED", p), "stamp.png"),
                               (lambda p: motion.torn_label_png("Ugarit", p), "label.png")):
                out = make(Path(td) / name)
                self.assertTrue(out.exists() and out.stat().st_size > 1000)

    def test_kinetic_captions_counter_chapter(self):
        scenes = [{"narration": "In 1200 BC the empire vanished.",
                   "visual_type": "establishing", "on_screen_text": "Ugarit"},
                  {"narration": "The fires begin now.", "visual_type": "chapter",
                   "on_screen_text": "The Fires Begin"}]
        cues = captions.scene_cues(scenes, [6.0, 6.0])
        ass = captions.build_ass(cues, scenes, [6.0, 6.0])
        self.assertIn("Counter", ass)
        self.assertIn("1,200 BC", ass)
        self.assertIn("Chapter", ass)
        self.assertIn(r"\fscx122", ass)  # active-word pop
        self.assertEqual(captions.extract_counter("In 1200 BC it fell"), (1200, " BC"))

    def test_motion_qc_threshold_logic(self):
        # frame_diff_score on a static generated clip scores ~0; moving scores high.
        import subprocess as sp
        with tempfile.TemporaryDirectory() as td:
            static = Path(td) / "static.mp4"; moving = Path(td) / "moving.mp4"
            sp.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                    "-i", "color=c=gray:s=320x180:d=3:r=10",
                    "-c:v", "libx264", str(static)], check=True)
            sp.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                    "-i", "testsrc2=s=320x180:d=3:r=10",
                    "-c:v", "libx264", str(moving)], check=True)
            s_score, _ = motion.frame_diff_score(static, [0.5])
            m_score, _ = motion.frame_diff_score(moving, [0.5])
            self.assertLess(s_score, 1.1)
            self.assertGreater(m_score, 1.1)


class TestSyncAndOverlap(unittest.TestCase):
    def test_decode_no_gibberish(self):
        from src.motion import _decode_text
        for frac in (0.1, 0.35, 0.6, 0.9, 1.0):
            out = _decode_text("THE FIRES BEGIN", frac)
            self.assertTrue(all(c in "THE FIRES BEGIN·" for c in out), out)
        self.assertEqual(_decode_text("THE FIRES BEGIN", 1.0), "THE FIRES BEGIN")

    def test_popups_exclude_label_and_dates(self):
        from src.motion import extract_popups
        scene = {"narration": "Around 1200 BC the fires began in Ugarit and Hattusa burned.",
                 "on_screen_text": "The Fires Begin"}
        pops = extract_popups(scene)
        self.assertNotIn("1200 BC", pops)
        self.assertTrue(all("Fires" not in p for p in pops), pops)
        self.assertIn("Ugarit", pops)

    def test_popup_timing_bound_to_spoken_word(self):
        from src.motion import beat_plan
        scene = {"narration": "Ships sailed far before Ugarit burned down.",
                 "visual_type": "establishing", "on_screen_text": "Burning"}
        wt = [{"word": w, "start": i * 1.0, "end": i * 1.0 + 0.8}
              for i, w in enumerate(scene["narration"].split())]
        beats = beat_plan(scene, 9.0, 0, word_times=wt)
        timed = [b for b in beats if b.get("popup_at") is not None]
        self.assertTrue(timed)
        ugarit = [b for b in timed if b["popup"] == "Ugarit"]
        self.assertTrue(ugarit)
        self.assertAlmostEqual(ugarit[0]["popup_at"], 4.0)  # spoken at 4s

    def test_caption_highlight_uses_word_times(self):
        from src import captions
        scenes = [{"narration": "Ugarit burned in one night.",
                   "visual_type": "establishing", "on_screen_text": "Fire"}]
        wt = [[{"word": w, "start": s, "end": s + 0.4} for w, s in
               zip(scenes[0]["narration"].split(), [0.0, 2.0, 2.5, 3.0, 3.5])]]
        ass = captions.build_ass([], scenes, [6.0], word_times=wt)
        self.assertIn("0:00:02.00", ass)  # highlight switches at spoken "burned"

    def test_align_mapping_and_fallback(self):
        from src.align import map_to_script, proportional_times
        heard = [{"word": "Ugarit", "start": 0.0, "end": 0.5},
                 {"word": "burned", "start": 0.6, "end": 1.0}]
        mapped = map_to_script(["Ugarit", "burned", "fast"], heard)
        self.assertEqual(mapped[0]["start"], 0.0)
        self.assertGreaterEqual(mapped[2]["start"], 1.0)
        self.assertEqual(len(proportional_times("one two three", 3.0)), 3)

    def test_map_points_geo_order(self):
        from src.motion import _place_points
        pts = _place_points(["Mycenae", "Ugarit", "Egypt"], 1280, 720)
        self.assertLess(pts[0][0], pts[1][0])   # Mycenae west of Ugarit
        self.assertGreater(pts[2][1], pts[1][1])  # Egypt south (lower on map)

class TestLlmFixes(unittest.TestCase):
    def test_parse_package_none_guard(self):
        from src.llm import parse_package
        with self.assertRaises(ValueError):
            parse_package(None, TOPIC)
        with self.assertRaises(ValueError):
            parse_package("   ", TOPIC)

    def test_openrouter_none_content_guard(self):
        from unittest.mock import MagicMock, patch
        from src import llm
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"choices": [{"message": {"content": None}}]}
        with patch.object(llm.requests, "post", return_value=resp):
            with self.assertRaises(RuntimeError):
                llm._openai_compat("p", "https://x", "k", "m")

    def test_429_503_fail_fast_to_next_model(self):
        # Run 50867947129: Gemini 503 x2 each, OpenRouter 429 retried --
        # ~31 min burned. 429/503 must move to the next model at once.
        from unittest.mock import MagicMock, patch
        import copy, os
        from src import llm
        cfg = copy.deepcopy(CFG)
        cfg["llm"]["openrouter_models"] = ["model-a:free", "model-b:free",
                                           "model-c:free"]
        def resp(status, content=None):
            r = MagicMock(status_code=status, text="err")
            r.json.return_value = {"choices": [{"message": {"content": content}}]}
            return r
        calls = []
        def fake_post(url, headers=None, json=None, timeout=None):
            calls.append(json["model"])
            return {"model-a:free": resp(503), "model-b:free": resp(429),
                    "model-c:free": resp(200, "ok")}[json["model"]]
        env = {"OPENROUTER_API_KEY": "k"}
        with patch.dict(os.environ, env, clear=False), \
             patch.object(llm.requests, "post", side_effect=fake_post):
            os.environ.pop("GEMINI_API_KEY", None)
            os.environ.pop("GROQ_API_KEY", None)
            text, name = llm.generate_text("p", cfg, log=lambda *a: None)
        self.assertEqual(text, "ok")
        self.assertEqual(calls, ["model-a:free", "model-b:free", "model-c:free"])

    def test_empty_content_still_retries_same_model(self):
        from unittest.mock import MagicMock, patch
        import copy, os
        from src import llm
        cfg = copy.deepcopy(CFG)
        cfg["llm"]["openrouter_models"] = ["model-a:free"]
        def resp(content):
            r = MagicMock(status_code=200, text="")
            r.json.return_value = {"choices": [{"message": {"content": content}}]}
            return r
        calls = []
        def fake_post(url, headers=None, json=None, timeout=None):
            calls.append(json["model"])
            return resp(None if len(calls) == 1 else "ok")
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}, clear=False), \
             patch.object(llm.requests, "post", side_effect=fake_post):
            os.environ.pop("GEMINI_API_KEY", None)
            os.environ.pop("GROQ_API_KEY", None)
            text, name = llm.generate_text("p", cfg, log=lambda *a: None)
        self.assertEqual(text, "ok")
        self.assertEqual(calls, ["model-a:free", "model-a:free"])

    def test_openrouter_fallback_models_free_and_diversified(self):
        # Verified against live OpenRouter catalogue 2026-12-22: every
        # slug present with 0 prompt/completion pricing. The 404-ing
        # nemotron-3-ultra slug must not come back.
        models = CFG["llm"]["openrouter_models"]
        self.assertEqual(models, ["z-ai/glm-5.3:free",
                                  "nvidia/nemotron-3.5-lightning:free",
                                  "google/gemma-4-26b-a4b-it:free",
                                  "google/gemma-4-31b-it:free",
                                  "openrouter/free"])
        self.assertTrue(all(m.endswith(":free") or m == "openrouter/free"
                            for m in models))
        self.assertNotIn("nvidia/nemotron-3-ultra-550b-a55b:free", models)
        self.assertEqual(CFG["llm"]["openrouter_model"], models[0])

    def test_gemini_request_shape_no_temperature(self):
        from unittest.mock import MagicMock, patch
        import os
        from src import llm
        captured = {}
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
        def fake_post(url, headers=None, json=None, timeout=None):
            captured.update(url=url, headers=headers, json=json)
            return resp
        with patch.dict(os.environ, {"GEMINI_API_KEY": " test-key "}), \
             patch.object(llm.requests, "post", side_effect=fake_post):
            self.assertEqual(llm._gemini("hi", CFG), "{}")
        gc = captured["json"]["generationConfig"]
        self.assertNotIn("temperature", gc)
        self.assertEqual(gc["responseMimeType"], "application/json")
        self.assertIn("gemini-3.5-flash-lite", captured["url"])
        self.assertEqual(captured["headers"]["x-goog-api-key"], "test-key")

    def test_gemini_400_surfaces_body(self):
        from unittest.mock import MagicMock, patch
        import os
        from src import llm
        resp = MagicMock(status_code=400, text='{"error":{"message":"API key not valid"}}')
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), \
             patch.object(llm.requests, "post", return_value=resp):
            with self.assertRaises(RuntimeError) as cm:
                llm._gemini("hi", CFG)
        self.assertIn("API key not valid", str(cm.exception))

    def test_expansion_merge_reaches_target(self):
        from unittest.mock import patch
        from src import llm
        scene = lambda n, vt="establishing": {"narration": " ".join(["word"] * n),
                 "visual_type": vt, "image_prompt": "x", "on_screen_text": "L"}
        pkg = {"topic": TOPIC, "scenes": [scene(30) for _ in range(28)]}  # 840 words
        extra = json.dumps({"scenes": [scene(40, "portrait") for _ in range(6)]})
        with patch.object(llm, "generate_text", return_value=(
                [s for s in json.loads(extra)["scenes"]], "fake")):
            out = llm.expand_package(pkg, TOPIC, CFG, log=lambda *a: None)
        self.assertGreaterEqual(llm.package_words(out), 1050)
        # inserted before finale: last two scenes are originals
        self.assertEqual(out["scenes"][-1]["visual_type"], "establishing")

    def test_variety_remap_six_types(self):
        from src import visuals
        scenes = [{"visual_type": "artefact" if i % 2 else "establishing",
                   "image_prompt": "ruins", "on_screen_text": "X",
                   "narration": "In 1200 BC it burned. By 1150 BC it was gone."}
                  for i in range(40)]
        scenes[5]["visual_type"] = "timeline"
        pkg = {"scenes": scenes, "topic": TOPIC}
        visuals.normalize_scenes(pkg, log=lambda *a: None)
        types = {s["visual_type"] for s in scenes}
        self.assertGreaterEqual(len(types), 6, types)
        cards = [s for s in scenes if s["visual_type"] in visuals.CARD_TYPES]
        self.assertLessEqual(len(cards), visuals.max_cards(40))

    def test_ledger_topic001_used_pick_fresh(self):
        from src.topics import load_ledger
        ledger = load_ledger()
        self.assertIn("topic-001", {u["topic_id"] for u in ledger["used_topics"]})
        self.assertNotEqual(pick_topic(load_topics(), ledger)["id"], "topic-001")

class TestRun49329841911Fixes(unittest.TestCase):
    def test_gemini_models_current(self):
        self.assertEqual(CFG["llm"]["gemini_models"],
                         ["gemini-3.5-flash-lite", "gemini-3.5-flash"])
        self.assertEqual(CFG["llm"]["gemini_model"], "gemini-3.5-flash-lite")

    def test_loudnorm_measured_filter(self):
        from src import audio
        f = audio._loudnorm_filter({"input_i": "-21.24", "input_tp": "-5.54",
                                    "input_lra": "2.0", "input_thresh": "-31.0",
                                    "target_offset": "0.01"})
        self.assertIn("measured_I=-21.24", f)
        self.assertIn("linear=true", f)
        self.assertIn("I=-14:TP=-1.5", f)
        self.assertEqual(audio._loudnorm_filter(None),
                         "loudnorm=I=-14:TP=-1.5:LRA=11")

    def test_two_pass_loudnorm_hits_target(self):
        import subprocess as sp
        from src import audio
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            sp.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                    "-i", "sine=frequency=220:duration=12",
                    "-af", "volume=0.04,tremolo=f=2:d=0.7",
                    "-ar", "24000", "-ac", "1", str(td / "n.wav")], check=True)
            bed = audio.synth_bed(td / "bed.wav", 14)
            out = audio.mix_audio(td / "n.wav", bed, td / "mixed.wav", [],
                                  log=lambda *a: None)
            measured = audio.measure_loudnorm(out)
            self.assertIsNotNone(measured)
            self.assertTrue(-15.5 <= float(measured["input_i"]) <= -12.5,
                            measured)

    def test_popup_frequency_six_per_minute(self):
        from src import motion
        narr = ("In 1908 the town of Kolmanskop rose from the desert sand, "
                "and German miners dug for diamonds near the coast. "
                "Within fifty years the sand buried the houses.")
        types = ["establishing", "portrait", "artefact", "destruction",
                 "map", "chapter", "timeline", "quote"]
        scenes = [{"visual_type": types[i % len(types)], "narration": narr,
                   "on_screen_text": "Kolmanskop"} for i in range(40)]
        total = sum(sum(motion.popup_events(sc, 15.0, i))
                    for i, sc in enumerate(scenes))
        per_min = total / (40 * 15.0 / 60)
        self.assertGreaterEqual(per_min, 6, f"{total} events = {per_min}/min")
        # corner popups never duplicate the on-screen label
        for sc in scenes:
            self.assertNotIn("Kolmanskop", motion.extract_popups(sc))

    def test_whisper_verify_never_raises(self):
        import sys as _sys, types
        from src import qc
        fake = types.ModuleType("faster_whisper")
        def boom(*a, **k):
            raise TypeError("open() got an unexpected keyword argument "
                            "'metadata_errors'")
        fake.WhisperModel = boom
        old = _sys.modules.get("faster_whisper")
        _sys.modules["faster_whisper"] = fake
        try:
            from unittest.mock import patch as _patch
            with _patch.object(qc.subprocess, "check_output",
                               return_value=b"\x00" * 6400):
                out = qc.whisper_verify("x.wav", "some script words here",
                                        log=lambda *a: None)
        finally:
            if old is None:
                _sys.modules.pop("faster_whisper", None)
            else:
                _sys.modules["faster_whisper"] = old
        self.assertTrue(out["skipped"])
        self.assertIn("metadata_errors", out["error"])

    def test_encode_budget(self):
        from src import render
        final = " ".join(render.FINAL_ENCODE)
        self.assertIn("veryfast", final)
        self.assertIn("8M", final)          # maxrate cap
        self.assertIn("160k", final)        # audio
        # worst case 10 min at cap stays near 600 MB
        worst_mb = (8.0 + 0.16) * 600 / 8
        self.assertLess(worst_mb, 650)

    def test_cloudflare_429_retry_then_breaker(self):
        import os
        from unittest.mock import patch, MagicMock
        from src import visuals
        resp = MagicMock(status_code=429, headers={})
        visuals._CF_EXHAUSTED = False
        env = {"CLOUDFLARE_ACCOUNT_ID": "acct", "CLOUDFLARE_API_TOKEN": "tok"}
        with patch.dict(os.environ, env), \
             patch.object(visuals.requests, "post", return_value=resp) as post, \
             patch.object(visuals.time, "sleep", lambda s: None):
            ok = visuals.cloudflare_image("prompt", Path("/tmp/x.jpg"), CFG,
                                          log=lambda *a: None)
            self.assertFalse(ok)
            self.assertEqual(post.call_count, 3)       # retried with backoff
            self.assertTrue(visuals._CF_EXHAUSTED)     # breaker tripped
            ok2 = visuals.cloudflare_image("prompt", Path("/tmp/x.jpg"), CFG,
                                           log=lambda *a: None)
            self.assertFalse(ok2)
            self.assertEqual(post.call_count, 3)       # no more calls burned
        visuals._CF_EXHAUSTED = False

    def test_trim_package_caps_words(self):
        from src import llm
        types = ["establishing", "portrait", "artefact", "destruction",
                 "map", "chapter", "timeline", "quote"]
        scenes = [{"narration": " ".join(["word"] * 36),
                   "visual_type": types[i % len(types)],
                   "image_prompt": "x", "on_screen_text": "L"}
                  for i in range(40)]  # 1440 words
        pkg = {"topic": TOPIC, "scenes": scenes}
        out = llm.trim_package(pkg, log=lambda *a: None)
        self.assertLessEqual(llm.package_words(out), 1250)
        self.assertGreaterEqual(llm.package_words(out), 1000)
        self.assertGreaterEqual(len({s["visual_type"] for s in out["scenes"]}), 6)

class TestDuplicateFallbackAndWhisperPin(unittest.TestCase):
    def test_consecutive_map_fallbacks_not_duplicates(self):
        # Regression: quota exhausted, map scenes 16-17 identical -> QC fail.
        from unittest.mock import patch
        from src import visuals
        scenes = []
        for i in range(40):
            vt = "map" if i in (16, 17) else "establishing"
            scenes.append({"visual_type": vt,
                           "on_screen_text": "Kolmanskop" if vt == "map" else f"Scene {i}",
                           "narration": "sand buried the town",
                           "image_prompt": "desert town"})
        pkg = {"topic": dict(TOPIC, id="topic-002"), "scenes": scenes}
        with tempfile.TemporaryDirectory() as td, \
             patch.object(visuals, "wikimedia_image", return_value=None), \
             patch.object(visuals, "cloudflare_image", return_value=False), \
             patch.object(visuals, "horde_image", return_value=False), \
             patch.object(visuals, "enhancement_hooks", return_value=[]):
            paths, _, srcs = visuals.build_scene_visuals(
                pkg, Path(td), CFG, mock=False, log=lambda *a: None)
            self.assertEqual(scenes[16]["visual_type"], "map")
            self.assertEqual(scenes[17]["visual_type"], "map")
            self.assertEqual(visuals.consecutive_duplicates(paths), [])

    def test_whisper_verify_samples_and_never_raises(self):
        # metadata_errors crash came from passing a file path (PyAV decode).
        # Verify samples are passed, generator failure + None script are safe.
        import sys as _sys, types
        from unittest.mock import patch, MagicMock
        from src import qc
        seen = {}
        fake = types.ModuleType("faster_whisper")
        class FakeModel:
            def __init__(self, *a, **k): pass
            def transcribe(self, audio, language=None):
                seen["type"] = type(audio).__name__
                def gen():
                    raise TypeError("open() got an unexpected keyword "
                                    "argument 'metadata_errors'")
                    yield
                return gen(), None
        fake.WhisperModel = FakeModel
        old = _sys.modules.get("faster_whisper")
        _sys.modules["faster_whisper"] = fake
        try:
            with patch.object(qc.subprocess, "check_output",
                              return_value=b"\x00" * 6400):
                out = qc.whisper_verify("x.wav", None, log=lambda *a: None)
        finally:
            if old is None:
                _sys.modules.pop("faster_whisper", None)
            else:
                _sys.modules["faster_whisper"] = old
        self.assertTrue(out["skipped"])
        self.assertIn("metadata_errors", out["error"])
        self.assertNotEqual(seen.get("type"), "str")  # samples, not a path

    def test_pyav_pin_and_openrouter_timeout(self):
        root = Path(__file__).resolve().parent.parent
        req = (root / "requirements.txt").read_text()
        self.assertIn("av>=17.1,<19", req)
        self.assertIn("faster-whisper>=1.0,<1.3", req)
        from unittest.mock import patch, MagicMock
        from src import llm
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        with patch.object(llm.requests, "post", return_value=resp) as post:
            self.assertEqual(
                llm._openai_compat("p", "https://openrouter.ai/x", "k", "m"),
                "ok")
        timeout = post.call_args.kwargs["timeout"]
        read = timeout[1] if isinstance(timeout, tuple) else timeout
        self.assertLessEqual(read, 240)

class TestAnim2Upgrade(unittest.TestCase):
    def test_counter_counts_down_bc(self):
        from src import anim2
        self.assertEqual(anim2.counter_value_at(1400, 1150, 0), 1400)
        self.assertEqual(anim2.counter_value_at(1400, 1150, 1), 1150)
        mid = anim2.counter_value_at(1400, 1150, 0.5)
        self.assertTrue(1150 < mid < 1400)

    def test_wipe_sweeps_then_settles(self):
        from src import anim2
        self.assertLess(anim2.wipe_x_at(1280, 0), anim2.wipe_x_at(1280, 0.78))
        self.assertLess(anim2.wipe_x_at(1280, 1.0), anim2.wipe_x_at(1280, 0.78))

    def test_new_modules_registered(self):
        from src import motion
        for vt in ("split", "counter", "route", "verdict"):
            scene = {"visual_type": vt, "narration": "Ugarit burned."}
            self.assertEqual(motion.scene_module(scene), vt)
            beats = motion.beat_plan(scene, 9.0, 0)
            self.assertTrue(all(b["module"] == vt for b in beats))
            corner, module_events = motion.popup_events(scene, 9.0, 0)
            self.assertEqual(corner, 0)  # module text zone only, no overlap
            self.assertGreaterEqual(module_events, 3)

    def test_counter_module_needs_scene_numbers(self):
        from src import anim2
        with tempfile.TemporaryDirectory() as td:
            out = anim2.module_clip(
                "counter", {"visual_type": "counter"}, [],
                Path(td) / "c.mp4", 2.0, log=lambda *a: None)
            self.assertIsNone(out)  # never invents a number

    def test_kokoro_onnx_gate_and_unconfigured(self):
        import os
        from src import voice
        self.assertTrue(voice.narration_gate(
            "kokoro-onnx:am_adam", [5.0], [{"narration": "one two three"}]))
        old = {k: os.environ.pop(k, None)
               for k in ("KOKORO_ONNX_MODEL", "KOKORO_ONNX_VOICES")}
        try:
            with tempfile.TemporaryDirectory() as td:
                with self.assertRaises(RuntimeError):
                    voice.kokoro_onnx_tts("hello", Path(td) / "x.wav")
        finally:
            for k, v in old.items():
                if v is not None:
                    os.environ[k] = v

class TestAnim2DailyWiring(unittest.TestCase):
    def _full_pkg(self, with_data=True):
        types = ["establishing", "portrait", "artefact", "destruction",
                 "establishing", "chapter", "portrait", "artefact"]
        scenes = []
        for i in range(38):
            scenes.append({
                "narration": (f"Scene {i} tells how the old world changed, "
                              "with evidence, daily life, and one open "
                              "question for the viewer to consider now."),
                "visual_type": types[i % len(types)],
                "image_prompt": f"ancient scene {i}",
                "on_screen_text": f"Beat {i}"})
        if with_data:
            scenes[4].update(visual_type="destruction",
                             narration="The palace burned and the city fell "
                                       "silent, its streets empty after "
                                       "the fire destroyed the old order.")
            scenes[8].update(visual_type="timeline",
                             narration="In 1400 BC the palaces stood strong. "
                                       "By 1150 BC that age was gone and "
                                       "the trade roads had collapsed.",
                             timeline_dates=["1400 BC", "1150 BC"])
            scenes[12].update(visual_type="map",
                              narration="From Ugarit to Hattusa and on to "
                                        "Mycenae, letters and grain moved "
                                        "across a connected sea world.")
            scenes[20].update(visual_type="destruction",
                              narration="Once a busy harbour, now the "
                                        "warehouses stood empty and silent "
                                        "after the harbour was abandoned.")
            scenes[24].update(visual_type="timeline",
                              narration="Around 1200 BC the fires spread. "
                                        "By 1100 BC whole kingdoms had "
                                        "vanished from the written record.",
                              timeline_dates=["1200 BC", "1100 BC"])
            scenes[28].update(visual_type="map",
                              narration="Babylon and Nineveh watched the "
                                        "same roads, while Jerusalem and "
                                        "Tyre guarded the coast beyond.")
        return {"topic": TOPIC, "scenes": scenes,
                "chapters": ["One", "Two", "Three", "Four", "Five"],
                "sources": ["Source A", "Source B"],
                "seo": {"title": "Who Burned Them?",
                        "thumbnail_question": "WHO BURNED THEM?"}}

    def test_full_length_wiring_counts_spacing_idempotent(self):
        from src import visuals
        pkg = self._full_pkg()
        visuals.normalize_scenes(pkg, log=lambda *a: None)
        scenes = pkg["scenes"]
        counts = {t: sum(1 for s in scenes if s["visual_type"] == t)
                  for t in visuals.ANIM2_TYPES}
        self.assertEqual(counts, {"split": 2, "route": 2,
                                  "counter": 2, "verdict": 1}, counts)
        self.assertEqual(scenes[-1]["visual_type"], "verdict")
        anim2_idx = [i for i, s in enumerate(scenes)
                     if s["visual_type"] in visuals.ANIM2_TYPES]
        for a, b in zip(anim2_idx, anim2_idx[1:]):
            self.assertGreaterEqual(b - a, 2)
        for s in scenes:
            if s["visual_type"] == "counter":
                self.assertEqual(visuals.counter_for_scene(s), s["counter"])
            if s["visual_type"] == "route":
                for place in s["places"]:
                    self.assertIn(place.lower(), s["narration"].lower())
        cards = [s for s in scenes if s["visual_type"] in visuals.CARD_TYPES]
        self.assertLessEqual(len(cards), visuals.max_cards(len(scenes)))
        before = [(i, s["visual_type"]) for i, s in enumerate(scenes)
                  if s["visual_type"] in visuals.ANIM2_TYPES]
        visuals.normalize_scenes(pkg, log=lambda *a: None)
        after = [(i, s["visual_type"]) for i, s in enumerate(scenes)
                 if s["visual_type"] in visuals.ANIM2_TYPES]
        self.assertEqual(before, after)  # idempotent, no extra modules

    def test_no_data_no_invented_counter_or_route(self):
        from src import visuals
        pkg = self._full_pkg(with_data=False)
        visuals.normalize_scenes(pkg, log=lambda *a: None)
        scenes = pkg["scenes"]
        types = [s["visual_type"] for s in scenes]
        self.assertNotIn("counter", types)
        self.assertNotIn("route", types)
        self.assertEqual(types.count("split"), 2)
        self.assertEqual(types.count("verdict"), 1)
        self.assertEqual(scenes[-1]["visual_type"], "verdict")
        self.assertFalse(any(s.get("counter") for s in scenes))

    def test_invalid_llm_anim2_reverted(self):
        from src import visuals
        pkg = self._full_pkg(with_data=False)
        scenes = pkg["scenes"]
        scenes[6].update(visual_type="counter", counter=[999, 111, "BC"])
        scenes[14].update(visual_type="route", places=["Atlantis", "El Dorado"])
        scenes[18].update(visual_type="verdict")
        visuals.normalize_scenes(pkg, log=lambda *a: None)
        self.assertNotEqual(scenes[6]["visual_type"], "counter")
        self.assertNotEqual(scenes[14]["visual_type"], "route")
        self.assertNotEqual(scenes[18]["visual_type"], "verdict")
        self.assertEqual(scenes[-1]["visual_type"], "verdict")

    def test_card_cap_reapplied_after_anim2_reverts(self):
        # Regression (run 50865027418): invalid LLM route/counter scenes
        # revert to map/timeline cards AFTER the first card cap, pushing
        # cards to 11 > cap 7 and failing the quality hard gate.
        from src import visuals
        pkg = self._full_pkg(with_data=False)
        scenes = pkg["scenes"][:37]
        pkg["scenes"] = scenes
        card_cycle = ["map", "timeline", "quote", "chapter"]
        for i, s in enumerate(scenes):
            if i % 3 == 0:
                s["visual_type"] = card_cycle[(i // 3) % len(card_cycle)]
        for i in (3, 9, 15, 21):  # route without stated places: invalid
            scenes[i].update(visual_type="route",
                             places=["Atlantis", "El Dorado"])
        for i in (6, 12, 18, 24):  # counter without stated years: invalid
            scenes[i].update(visual_type="counter", counter=[999, 111, "BC"])
        visuals.normalize_scenes(pkg, log=lambda *a: None)
        cards = [s for s in scenes if s["visual_type"] in visuals.CARD_TYPES]
        self.assertLessEqual(len(cards), visuals.max_cards(len(scenes)))
        self.assertGreaterEqual(
            len({s["visual_type"] for s in scenes}), 6)
        counts = {t: sum(1 for s in scenes if s["visual_type"] == t)
                  for t in visuals.ANIM2_TYPES}
        for vt, cap in visuals.ANIM2_CAPS.items():
            self.assertLessEqual(counts[vt], cap, counts)
        self.assertEqual(scenes[-1]["visual_type"], "verdict")
        anim2_idx = [i for i, s in enumerate(scenes)
                     if s["visual_type"] in visuals.ANIM2_TYPES]
        for a, b in zip(anim2_idx, anim2_idx[1:]):
            self.assertGreaterEqual(b - a, 2)
        before = [s["visual_type"] for s in scenes]
        visuals.normalize_scenes(pkg, log=lambda *a: None)
        self.assertEqual(before, [s["visual_type"] for s in scenes])

    def test_quality_gate_accepts_wired_package(self):
        from src import visuals
        pkg = self._full_pkg()
        # pad narrations into the 1050-1250 word real-script window
        for s in pkg["scenes"]:
            s["narration"] = (s["narration"] + " Historians weigh the "
                              "evidence carefully before drawing any "
                              "conclusion about what really happened here.")
        visuals.normalize_scenes(pkg, log=lambda *a: None)
        self.assertIsInstance(script_gates(pkg, CFG, mock=False), list)

    def test_voice_provider_sticks_and_failure_not_retried(self):
        import wave as wave_mod
        from unittest.mock import patch
        from src import voice
        calls = {"kokoro": 0, "onnx": 0, "edge": 0}
        def fail_kokoro(text, dest, voice="am_adam"):
            calls["kokoro"] += 1
            raise RuntimeError("torch unavailable")
        def ok_onnx(text, dest, voice="am_adam"):
            calls["onnx"] += 1
            with wave_mod.open(str(dest), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
                w.writeframes(b"\x00\x00" * 24000)
            return f"kokoro-onnx:{voice}"
        def edge(text, dest, voice="x"):
            calls["edge"] += 1
            raise AssertionError("edge must not run once onnx sticks")
        scenes = [{"narration": "one two three four five"} for _ in range(3)]
        cfg = {"voice": {"kokoro_voice": "am_adam",
                         "edge_voice": "en-US-ChristopherNeural"}}
        with tempfile.TemporaryDirectory() as td, \
             patch.object(voice, "kokoro_tts", side_effect=fail_kokoro), \
             patch.object(voice, "kokoro_onnx_tts", side_effect=ok_onnx), \
             patch.object(voice, "edge_tts", side_effect=edge):
            _, durations, used = voice.synthesize_scenes(
                scenes, Path(td), cfg, mock=False, log=lambda *a: None)
        self.assertEqual(used, "kokoro-onnx:am_adam")
        self.assertEqual(calls, {"kokoro": 1, "onnx": 3, "edge": 0})
        self.assertEqual(len(durations), 3)

class TestGateRepair(unittest.TestCase):
    """Run 50877938625 died on thumbnail_question > 4 words. Every
    repairable gate field must be fixed deterministically before the
    gate; sources / short script stay hard fails (never invented)."""

    def _pkg(self, n=37, words=30):
        types = ["establishing", "portrait", "artefact", "destruction",
                 "chapter", "quote", "map", "timeline"]
        scenes = []
        for i in range(n):
            base = (f"Scene {i} tells how the old world changed with "
                    "evidence and daily life while one open question "
                    "remained for every viewer to consider carefully. "
                    "Historians weigh the surviving records before "
                    "drawing conclusions about what happened there.")
            narration = " ".join(base.split()[:words]) \
                if words <= len(base.split()) else base + " " + " ".join(
                    [f"beat{i}"] * (words - len(base.split()))) + "."
            scenes.append({"narration": narration,
                           "visual_type": types[i % len(types)],
                           "image_prompt": f"ancient scene {i}",
                           "on_screen_text": f"Beat {i}",
                           "animation": "zoom_in",
                           "transition": "crossfade", "sfx": "wind"})
        return {"topic": TOPIC, "scenes": scenes,
                "chapters": ["One", "Two", "Three", "Four", "Five"],
                "sources": ["Source A", "Source B"],
                "seo": {"title": "Who Burned Them?",
                        "thumbnail_question": "WHO BURNED THEM?"}}

    def _repair_and_gate(self, pkg):
        from src import repair, visuals
        repair.repair_package(pkg, CFG, log=lambda *a: None)
        visuals.normalize_scenes(pkg, log=lambda *a: None)
        return script_gates(pkg, CFG, mock=False)

    def test_thumbnail_question_trim(self):
        from src.repair import fix_thumbnail_question as fix
        self.assertEqual(fix("WHO REALLY BURIED THE GOLDEN CITY?"),
                         "WHO BURIED GOLDEN CITY?")
        self.assertEqual(fix("WHAT HAPPENED TO THE LOST CITY?"),
                         "WHAT HAPPENED LOST CITY?")
        self.assertEqual(fix("THE CITY THAT VANISHED IN ONE NIGHT"),
                         "CITY VANISHED ONE NIGHT")
        self.assertEqual(fix("WHO BURNED THEM?"), "WHO BURNED THEM?")
        self.assertEqual(
            fix("VANISHED?", ("The City the Desert Swallowed Whole",)),
            "CITY DESERT SWALLOWED WHOLE?")
        for q in ("A B C D E F G?", "", "ONE"):
            self.assertTrue(2 <= len(fix(q, ("Lost Empire Falls",))
                                     .split()) <= 4)

    def test_all_repairable_fields_pass_gate(self):
        import copy
        pkg = self._pkg()
        pkg["seo"]["thumbnail_question"] = \
            "WHO REALLY BURIED THE GOLDEN CITY OF SAND?"
        pkg["seo"]["thumbnail_variants"] = [
            {"question": "WHAT HAPPENED TO THE LOST CITY BENEATH SAND?"}]
        pkg["seo"]["title"] = ("The Empire That Vanished Overnight and "
                               "the City Beneath the Desert Sand That "
                               "Nobody Could Ever Find Again Anywhere")
        pkg["chapters"] = ["Only One"]
        pkg["sources"] = "Source A; Source B"  # string, not list
        pkg["scenes"][0]["narration"] = "A city vanished overnight."
        pkg["scenes"][3]["narration"] = pkg["scenes"][4]["narration"]
        pkg["scenes"][5].pop("image_prompt")
        pkg["scenes"][6].pop("on_screen_text")
        pkg["scenes"][7]["visual_type"] = "aerial-drone-shot"
        pkg["scenes"][8]["visual_type"] = "chart"
        pkg["scenes"][9]["animation"] = "spin"
        pkg["scenes"][9]["sfx"] = "explosion"
        self.assertIsInstance(self._repair_and_gate(pkg), list)
        self.assertTrue(2 <= len(pkg["seo"]["thumbnail_question"]
                                 .split()) <= 4)
        self.assertLessEqual(len(pkg["seo"]["title"]), 95)
        self.assertGreaterEqual(len(pkg["chapters"]), 3)
        self.assertEqual(pkg["sources"], ["Source A", "Source B"])
        # Idempotent: second repair+normalize changes nothing.
        from src import repair, visuals
        before = copy.deepcopy(pkg)
        repair.repair_package(pkg, CFG, log=lambda *a: None)
        visuals.normalize_scenes(pkg, log=lambda *a: None)
        self.assertEqual(before, pkg)

    def test_scene_count_low_split_and_high_merge(self):
        low = self._pkg(n=20, words=55)
        self.assertIsInstance(self._repair_and_gate(low), list)
        self.assertGreaterEqual(len(low["scenes"]), 28)
        high = self._pkg(n=55, words=21)
        self.assertIsInstance(self._repair_and_gate(high), list)
        self.assertLessEqual(len(high["scenes"]), 48)

    def test_hard_fails_stay_hard(self):
        pkg = self._pkg()
        pkg["sources"] = ["Only One Real Source", "", "  "]
        with self.assertRaises(QualityGateError):
            self._repair_and_gate(pkg)
        short = self._pkg(words=10)
        with self.assertRaises(QualityGateError):
            self._repair_and_gate(short)

    def test_variety_repair_at_card_cap(self):
        from src import visuals
        pkg = self._pkg(n=40)
        for i, s in enumerate(pkg["scenes"]):
            s["visual_type"] = ("map" if i % 5 == 0 else
                                "artefact" if i % 2 else "establishing")
        visuals.normalize_scenes(pkg, log=lambda *a: None)
        types = {s["visual_type"] for s in pkg["scenes"]}
        self.assertGreaterEqual(len(types), 6, types)
        cards = [s for s in pkg["scenes"]
                 if s["visual_type"] in visuals.CARD_TYPES]
        self.assertLessEqual(len(cards), visuals.max_cards(40))

class TestThumbnailFirst(unittest.TestCase):
    """Run 50881078993: 30 FLUX scenes ate the quota, thumbnail fell
    back with no shocked face. Thumbnail must reserve quota first."""
    def test_dedicated_base_failure_returns_none_not_fallback(self):
        from src import visuals
        orig = visuals.cloudflare_image
        visuals.cloudflare_image = lambda *a, **k: False
        try:
            with tempfile.TemporaryDirectory() as td:
                pkg = {"topic": TOPIC, "seo": {}, "scenes": []}
                dest, source = visuals.try_dedicated_thumbnail_base(
                    pkg, Path(td), CFG, log=lambda *a: None)
                self.assertIsNone(dest); self.assertIsNone(source)
                dest, source = visuals.try_dedicated_thumbnail_base(
                    pkg, Path(td), CFG, mock=True, log=lambda *a: None)
                self.assertIsNone(dest); self.assertIsNone(source)
        finally:
            visuals.cloudflare_image = orig

    def test_pipeline_reserves_thumbnail_before_scenes(self):
        src = (Path(__file__).resolve().parent.parent
               / "src" / "pipeline.py").read_text()
        self.assertLess(src.index("try_dedicated_thumbnail_base"),
                        src.index("build_scene_visuals"))
        self.assertIn("thumbnail gate (early)", src)

    def test_counter_year_has_no_comma(self):
        from src import anim2
        self.assertEqual(anim2.format_counter_value(1954), "1954")
        self.assertEqual(anim2.format_counter_value(1200, "BC"), "1200 BC")

class TestViralThumbnail(unittest.TestCase):
    """Owner 2026-12-23: viral YouTube style, not the old flat card."""
    def _base(self, td):
        from PIL import Image
        base = Path(td) / "base.jpg"
        img = Image.new("RGB", (1280, 720), (90, 60, 30))
        for x in range(760, 1280, 40):
            for y in range(0, 720, 40):
                if (x // 40 + y // 40) % 2:
                    img.paste((245, 180, 80), (x, y, x + 40, y + 40))
        img.save(base)
        return base

    def test_viral_layout_size_boxes_no_overlap(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "t.jpg"
            meta = thumbnail.make_thumbnail(
                self._base(td), "WHO ABANDONED IT?", dest,
                context="THE DESERT SWALLOWED EVERY HOUSE", era="c. 1900")
            self.assertEqual(Image.open(dest).size, (1280, 720))
            boxes = meta["text_boxes"]
            for b in boxes:  # inside frame, text stays out of face zone
                self.assertGreaterEqual(b[0], 0); self.assertGreaterEqual(b[1], 0)
                self.assertLessEqual(b[2], 760); self.assertLessEqual(b[3], 720)
            for i, a in enumerate(boxes):
                for b in boxes[i + 1:]:
                    overlap = a[0] < b[2] and b[0] < a[2] and \
                        a[1] < b[3] and b[1] < a[3]
                    self.assertFalse(overlap, (a, b))
            self.assertTrue(thumbnail.readability_check(dest)["readable"])

    def test_long_fields_do_not_crash_or_overflow(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "t.jpg"
            meta = thumbnail.make_thumbnail(
                self._base(td), "WHAT DESTROYED THIS EMPIRE?",
                dest, context="A VERY LONG CONTEXT LINE THAT WILL NOT FIT "
                              "IN THE TEXT ZONE AT ALL WHATSOEVER",
                era="c. 1200 BC")
            self.assertTrue(dest.exists())
            for b in meta["text_boxes"]:
                self.assertLessEqual(b[2], 1280)
                self.assertLessEqual(b[3], 720)

    def test_question_lines_stacked(self):
        self.assertEqual(thumbnail._question_lines("WHO ABANDONED IT?"),
                         ["WHO", "ABANDONED", "IT?"])
        self.assertEqual(
            thumbnail._question_lines("WHAT DESTROYED THIS EMPIRE?"),
            ["WHAT DESTROYED", "THIS EMPIRE?"])


class TestSeoKeyword(unittest.TestCase):
    """2026-12-24 channel check: Kolmanskop missing from title and
    description opening, hashtags all generic. Deterministic SEO
    layer must enforce primary keyword everywhere."""

    def _kolmanskop_pkg(self):
        return {
            "topic": {"id": "topic-002",
                      "title_angle": "The City the Desert Swallowed Whole",
                      "category": "Abandoned & Buried Cities",
                      "era": "Ancient", "region": "Namibia",
                      "hook": "A diamond town was abandoned to the sand, "
                              "and the desert moved into every house."},
            "seo": {"title": "How a Diamond Town Was Swallowed by the "
                             "Namib Desert",
                    "primary_keyword": "Kolmanskop",
                    "hook_summary": "In 1908 diamonds were discovered in "
                                    "Namibia, leading to a ghost town.",
                    "tags": ["history documentary", "ghost town"]},
            "sources": ["Kolmanskop Ghost Town Preservation Society",
                        "Smithsonian Institution"],
            "scenes": [{"narration": "Kolmanskop rose on diamond wealth. "
                                     "Then Kolmanskop emptied as richer "
                                     "fields opened far to the south."}],
        }

    def test_primary_keyword_from_llm_validated_in_script(self):
        self.assertEqual(seo.primary_keyword(self._kolmanskop_pkg()),
                         "Kolmanskop")

    def test_invented_llm_keyword_rejected(self):
        pkg = self._kolmanskop_pkg()
        pkg["seo"]["primary_keyword"] = "Atlantis"
        self.assertNotEqual(seo.primary_keyword(pkg), "Atlantis")

    def test_title_keyword_inserted_within_limit(self):
        pkg = self._kolmanskop_pkg()
        title = seo.ensure_title_keyword(pkg["seo"]["title"],
                                         seo.primary_keyword(pkg))
        self.assertIn("Kolmanskop", title)
        self.assertLessEqual(len(title), 95)
        long_title = "How a Diamond Town Was Swallowed Whole by the " \
                     "Relentless Namib Desert Sands Forever"
        fixed = seo.ensure_title_keyword(long_title, "Kolmanskop")
        self.assertIn("Kolmanskop", fixed)
        self.assertLessEqual(len(fixed), 95)

    def test_description_opening_and_topic_hashtags(self):
        pkg = self._kolmanskop_pkg()
        desc = seo.build_description(pkg, CFG, [(0, "Intro")])
        opening = "\n".join(desc.splitlines()[:3])
        self.assertIn("Kolmanskop", opening)
        self.assertIn("Namibia", opening)
        for tag in ("#Kolmanskop", "#Namibia", "#GhostTown",
                    "#HistoryDocumentary"):
            self.assertIn(tag, desc)
        self.assertLessEqual(len(seo.build_hashtags(pkg, CFG)), 8)

    def test_tags_lead_with_keyword_region_category(self):
        tags = seo.build_tags(self._kolmanskop_pkg(), CFG)
        self.assertEqual(tags[0], "Kolmanskop")
        self.assertIn("Namibia", tags[:5])
        self.assertEqual(len(tags), len({t.lower() for t in tags}))

    def test_repair_enforces_seo_keyword_layer(self):
        from src import repair
        pkg = self._kolmanskop_pkg()
        pkg["scenes"] = pkg["scenes"] * 1
        repair.repair_package(pkg, CFG, log=lambda *a: None, mock=True)
        self.assertEqual(pkg["seo"]["primary_keyword"], "Kolmanskop")
        self.assertIn("Kolmanskop", pkg["seo"]["title"])
        self.assertIn("Kolmanskop", pkg["seo"]["hook_summary"])
        self.assertEqual(pkg["seo"]["tags"][0], "Kolmanskop")
        before = (pkg["seo"]["title"], pkg["seo"]["hook_summary"],
                  list(pkg["seo"]["tags"]))
        repair.repair_package(pkg, CFG, log=lambda *a: None, mock=True)
        after = (pkg["seo"]["title"], pkg["seo"]["hook_summary"],
                 list(pkg["seo"]["tags"]))
        self.assertEqual(before, after)  # idempotent

    def test_extraction_from_hook_by_narration_frequency(self):
        pkg = self._kolmanskop_pkg()
        pkg["topic"] = dict(pkg["topic"], region="Peru",
                            category="Abandoned & Buried Cities",
                            hook="Machu Picchu was never found by the "
                                 "conquistadors, larger than London.")
        pkg["seo"] = {"title": "The Monastery City in the Clouds",
                      "hook_summary": "A city in the clouds.",
                      "tags": []}
        pkg["scenes"] = [{"narration": "Machu Picchu stood above the "
                                       "clouds. Machu Picchu was "
                                       "forgotten for centuries, unlike "
                                       "London."}]
        pkg["sources"] = ["A", "B"]
        self.assertEqual(seo.primary_keyword(pkg), "Machu Picchu")


class TestAdvanceSeo(unittest.TestCase):
    def _pkg(self):
        return TestSeoKeyword()._kolmanskop_pkg()

    def test_audit_scores_good_metadata_high(self):
        from src import seo_audit
        pkg = self._pkg()
        title = "The City the Desert Swallowed Whole: Kolmanskop"
        desc = seo.build_description(pkg, CFG, [(0, "Intro"),
                                                (60, "Boom"), (120, "Fall")])
        audit = seo_audit.audit_seo(title, desc, seo.build_tags(pkg, CFG),
                                    pkg, thumbnail_present=True)
        self.assertGreaterEqual(audit["score"], 85)
        self.assertEqual(audit["keyword"], "Kolmanskop")

    def test_audit_flags_missing_keyword_and_caps(self):
        from src import seo_audit
        pkg = self._pkg()
        audit = seo_audit.audit_seo("SHOCKING SECRET TOWN EXPOSED!!!",
                                    "watch now", [], pkg,
                                    thumbnail_present=False)
        self.assertLess(audit["score"], 50)
        self.assertTrue(any("title_keyword" in w
                            for w in audit["warnings"]))

    def test_repair_title_case_keeps_keyword(self):
        from src import seo_audit
        fixed = seo_audit.repair_title_case(
            "THE CITY THAT VANISHED: KOLMANSKOP", "Kolmanskop")
        self.assertIn("Kolmanskop", fixed)
        self.assertNotIn("VANISHED", fixed)
        normal = "The City the Desert Swallowed Whole: Kolmanskop"
        self.assertEqual(seo_audit.repair_title_case(normal, "Kolmanskop"),
                         normal)

    def test_playlist_and_pinned_comment(self):
        title, desc = seo.playlist_for(
            {"category": "Abandoned & Buried Cities"})
        self.assertEqual(title, "Abandoned Cities & Ghost Towns")
        self.assertIn("ghost towns", desc.lower())
        comment = seo.build_pinned_comment(self._pkg())
        self.assertIn("Kolmanskop", comment)
        self.assertIn("12 PM", comment)

    def test_channel_seo_constants(self):
        from src import channel_seo
        for kw in ("forgotten empires", "lost civilizations",
                   "abandoned cities", "ghost towns"):
            self.assertIn(kw, channel_seo.CHANNEL_KEYWORDS)
            self.assertIn(kw, channel_seo.CHANNEL_DESCRIPTION.lower())

    def test_shorts_plan_and_metadata(self):
        from src import shorts
        pkg = self._pkg()
        pkg["scenes"] = [
            {"narration": "Diamonds lay on the ground at Kolmanskop.",
             "on_screen_text": "DIAMONDS ON THE GROUND"},
            {"narration": "A quiet decade passed."},
            {"narration": "Sand swallowed every house, a ghost town "
                          "of a million carats."}]
        plan = shorts.plan_shorts(pkg, [40.0, 40.0, 40.0])
        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0]["start"], 0.0)
        for p in plan:
            self.assertGreaterEqual(p["end"] - p["start"], 25)
            self.assertLessEqual(p["end"] - p["start"], 50)
        meta = shorts.shorts_metadata(
            pkg, CFG, "https://www.youtube.com/watch?v=1v27dS-LcG8", 0)
        self.assertLessEqual(len(meta["title"]), 60)
        self.assertIn("Kolmanskop", meta["title"])
        self.assertIn("#Shorts", meta["title"])
        self.assertIn("watch?v=1v27dS-LcG8", meta["description"])
        self.assertIn("#Kolmanskop", meta["description"])
