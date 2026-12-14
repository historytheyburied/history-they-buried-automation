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
