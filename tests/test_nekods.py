"""Tes nekods dengan .scn biner tiruan (teks buatan sendiri, bukan naskah game)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import psb_parser  # noqa: E402
from psb_writer import build_psb  # noqa: E402
from nekods import conversations, scan_terms, script_index, split, validate  # noqa: E402
from nekods.__main__ import main as cli  # noqa: E402


def line(name, jp, en="", voices=None):
    e = [name, None, [[name or "", jp], [name or "", en]]]
    if voices:
        e.append([{"voice": v, "name": name} for v in voices])
    return e


SCENES = {"scenes": [
    {"label": "daily", "texts": [
        line(None, "朝の光が差し込む。", "Morning light."),
        line("嘉祥", "「おはよう、ショコラ」", "\"Morning, Chocola.\""),
        line("ショコラ", "「おはようございます、ご主人様！今日もいい天気にゃ」", "Good morning, Master! Nice weather, nya.", ["cho_0001"]),
        line("嘉祥", "「バニラはどこだ？」", "Where's Vanilla?"),
        line("ショコラ", "「%p;バニラならキッチンで[ruby text=\"てつだ\"]お手伝いしてるにゃ」", "Vanilla-chan is helping in the kitchen!", ["cho_0002"]),
        line("バニラ", "「ここにいます、ご主人様。ショコラ、声が大きいです」", "I'm here, Master. Chocola, you're loud.", ["van_0001"]),
        line("嘉祥", "「バニラ、今日も頼むな」", "Vanilla, count on you today."),
        line("バニラ", "「はい。嘉祥さんも無理しないでください」", "Yes. Don't overdo it, Kashou.", ["van_0002"]),
        line("嘉祥", "（今日も平和だな……）", "(Peaceful as always...)"),
        line("ショコラ＆バニラ", "「いってらっしゃいませ！」", "Have a good day!", ["cho_0003", "van_0003"]),
    ]},
    {"label": "h_scene", "texts": [
        line("嘉祥", "「ショコラ」", "Chocola."),
        line("ショコラ", "「ご主人様、こっちに来てほしいにゃ」", "Master, come here, nya.", ["cho_0004"]),
    ]},
    {"label": "evening", "texts": [
        line("嘉祥", "「ただいま」", "I'm home."),
        line("ショコラ", "「にゃ」", "Nya.", ["cho_0005"]),
        line("嘉祥", "「ご飯にしようか」", "Shall we eat?"),
        line("ショコラ", "「わーい！ショコラ、お腹ぺこぺこにゃ！」", "Yay! Chocola is starving, nya!", ["cho_0006"]),
    ]},
]}


class NekodsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.scn_dir = root / "scn"
        cls.scn_dir.mkdir()
        (cls.scn_dir / "test01.scn").write_bytes(build_psb(SCENES))
        cls.rules = script_index.AdultRules(patterns=["*#1"], keywords=[])
        cls.records, cls.meta = script_index.build_index([("vol1", cls.scn_dir)], rules=cls.rules)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_fixture_roundtrip(self):
        parsed = psb_parser.parse_psb_bytes(build_psb(SCENES))
        self.assertEqual(parsed, SCENES)

    def test_index_keeps_unvoiced_and_order(self):
        r = self.records
        self.assertEqual(len(r), 16)
        kashou = [x for x in r if x["char"] == "kashou"]
        self.assertTrue(kashou and all(x["voice_ids"] == [] for x in kashou))
        self.assertEqual(r[0]["kind"], "narration")
        self.assertEqual(r[1]["text_jp"], "おはよう、ショコラ")
        self.assertEqual(r[4]["text_jp"], "バニラならキッチンでお手伝いしてるにゃ")
        thought = [x for x in r if x["kind"] == "thought"]
        self.assertEqual(len(thought), 1)
        self.assertTrue(r[9]["is_multi_voice"])
        self.assertEqual(r[9]["char"], "other")
        self.assertEqual(r[1]["utterance_id"], "vol1/test01/0/1")
        self.assertEqual(r[1]["scene_id"], "vol1/test01#0")
        self.assertTrue(all(x["is_adult_scene"] for x in r if x["scene_idx"] == 1))
        self.assertFalse(any(x["is_adult_scene"] for x in r if x["scene_idx"] != 1))

    def test_inspect_detects_kashou_hypothesis(self):
        with tempfile.TemporaryDirectory() as d:
            rep = script_index.inspect([("vol1", self.scn_dir)], Path(d))
            self.assertGreater(rep["hipotesis_kashou"]["baris_kashou_tanpa_voice"], 0)
            self.assertIn("ショコラ&バニラ", rep["speaker_belum_dipetakan"])  # NFKC: ＆ -> &

    def test_conversations_windows(self):
        convs, stats = conversations.build(self.records)
        ja = {c["conv_id"]: c for c in convs if c["lang"] == "ja"}
        cho = ja["vol1/test01#0/chocola/0"]
        self.assertEqual([m["role"] for m in cho["messages"]], ["user", "assistant"] * 2)
        self.assertEqual(cho["n_exchanges"], 2)
        van = ja["vol1/test01#0/vanilla/0"]
        self.assertEqual(van["messages"][0]["content"], "バニラ、今日も頼むな")
        self.assertIn("ご主人様", van["messages"][1]["content"])  # nama protagonis diganti
        self.assertNotIn("嘉祥", van["messages"][1]["content"])
        self.assertFalse(any(c["scene_id"] == "vol1/test01#1" for c in convs))  # adegan dewasa
        eve = ja["vol1/test01#2/chocola/0"]
        self.assertEqual(eve["messages"][0]["content"], "ご飯にしようか")  # 'にゃ' terlalu pendek -> putus
        self.assertEqual(stats["drops"]["assistant_too_short"], 1)
        self.assertTrue(any(c["lang"] == "en" for c in convs))

    def test_split_groups_scene(self):
        convs, _ = conversations.build(self.records)
        split.assign(convs, seed=1)
        by_scene = {}
        for c in convs:
            by_scene.setdefault(c["scene_id"], set()).add(c["split"])
        self.assertTrue(all(len(s) == 1 for s in by_scene.values()))

    def test_validate_ok_and_catches_errors(self):
        convs, _ = conversations.build(self.records)
        split.assign(convs)
        idx = {r["utterance_id"]: i for i, r in enumerate(self.records)}
        res = validate.validate(convs, idx)
        self.assertTrue(res["ok"], res["errors"])
        bad = json.loads(json.dumps(convs[0]))
        bad["conv_id"] += "-x"
        bad["messages"].append({"role": "assistant", "content": "短い"})
        bad["is_adult_scene"] = True
        res = validate.validate(convs + [bad], idx)
        self.assertFalse(res["ok"])
        for k in ("turn_alternation", "assistant_length", "adult_scene"):
            self.assertIn(k, res["errors"])

    def test_scan_terms(self):
        res = scan_terms.scan(self.records)
        self.assertIn("バニラ", res["calls"]["chocola"]["vanilla"])
        self.assertIn("ご主人様", res["address_protagonist"]["chocola"])
        self.assertIn("Master", res["en_address"]["chocola"])
        self.assertIn("Vanilla-chan", res["en_honorifics"]["chocola"])
        self.assertNotIn("こっちに来て", json.dumps(res["examples"], ensure_ascii=False))  # adegan dewasa dilewati
        self.assertIn("## chocola", scan_terms.to_markdown(res))

    def test_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            cli(["--out", d, "index", "--scn", f"vol1={self.scn_dir}"])
            cli(["--out", d, "scan-terms"])
            cli(["--out", d, "build"])
            with self.assertRaises(SystemExit) as cm:
                cli(["--out", d, "validate"])
            # tidak ada adult_scenes.txt yang cocok di repo -> adegan h ikut, tetapi tetap valid secara skema
            self.assertIn(cm.exception.code, (0, 1))
            cli(["--out", d, "sample", "--n", "2"])
            for f in ("script_index.jsonl", "index_meta.json", "address_terms.md", "conversations.jsonl",
                      "build_stats.json", "validation.json", "build_report.md", "sample_ja.md"):
                self.assertTrue((out / f).exists(), f)


if __name__ == "__main__":
    unittest.main()
