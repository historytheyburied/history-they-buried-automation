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
            Image.new("RGB", (1920, 1080), (60, 44, 30)).save(base)
            out = thumbnail.make_variants(base, "BURIED CITY FOUND", Path(td) / "th", 3)
            self.assertEqual(len(out), 3)
            for v in out:
                self.assertTrue(Path(v["path"]).exists())
                self.assertTrue(v["readable"], v)

if __name__ == "__main__":
    unittest.main()
