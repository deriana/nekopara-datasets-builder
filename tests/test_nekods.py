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

    def test_vol4_layout_text_in_entry1(self):
        """Vol. 4 / After: entry[1] = blok bahasa, entry[2] = voice (builder lama build_vol4_dataset.py)."""
        def line4(name, jp, en="", voices=None):
            e = [name, [[name or "", jp], [name or "", en]]]
            e.append([{"voice": v, "name": name} for v in voices] if voices else None)
            return e
        scenes = {"scenes": [{"label": "v4", "texts": [
            line4("嘉祥", "「ただいま、フレーズ」", "I'm home, Fraise."),
            line4("フレーズ", "「おかえりなさいませ、ご主人様」", "Welcome home, Master.", ["fra_0001"]),
        ]}]}
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "v4.txt.scn").write_bytes(build_psb(scenes))
            recs, meta = script_index.build_index([("vol4", d)], rules=script_index.AdultRules([], []),
                                                  song_patterns=[])
            self.assertEqual(meta["errors"], [])
            self.assertEqual([r["char"] for r in recs], ["kashou", "fraise"])
            self.assertEqual(recs[0]["text_jp"], "ただいま、フレーズ")
            self.assertEqual(recs[1]["text_en"], "Welcome home, Master.")
            self.assertEqual(recs[1]["voice_ids"], ["fra_0001"])
            self.assertEqual(recs[0]["voice_ids"], [])
            rep = script_index.inspect([("vol4", d)], d / "inspect")
            self.assertEqual(rep["layout_per_vol"], {"vol4:teks_di_entry[1]": 2})
        with tempfile.TemporaryDirectory() as t:
            rep = script_index.inspect([("vol1", self.scn_dir)], Path(t))
            self.assertEqual(set(rep["layout_per_vol"]), {"vol1:teks_di_entry[2]"})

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



class FakeLLM:
    """Pengganti LLM untuk tes: emosi tetap, terjemahan sederhana (satu baku sengaja)."""

    def chat_json(self, messages):
        sysmsg = messages[0]["content"]
        if "annotate" in sysmsg:
            return {"emotion": "HAPPY", "confidence": 2, "reason": "tes"}
        turns = json.loads(messages[1]["content"])
        out = []
        for t in turns:
            out.append("Apakah Anda sudah makan?" if t["speaker"] == "Kashou" else "Tuan udah pulang, nya~ Vanilla lagi bantuin di dapur!")
        return {"id": out}


class ReviewPipelineTest(unittest.TestCase):
    def setUp(self):
        rules = script_index.AdultRules(patterns=["*#1"], keywords=["こっちに来て"])
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "scn").mkdir()
        (d / "scn" / "test01.scn").write_bytes(build_psb(SCENES))
        self.records, self.meta = script_index.build_index([("vol1", d / "scn")], rules=rules, song_patterns=[])
        self.convs, _ = conversations.build(self.records)
        self.d = d

    def tearDown(self):
        self.tmp.cleanup()

    def test_html_renders_and_escapes(self):
        from nekods import review
        items = review.conversation_queue(self.convs, sample=1.0)
        items[0]["context"].append({"label": "x", "text": "</script><b>jahat</b>"})
        html = review.render_html(items, "conversation")
        self.assertNotIn("</script><b>", html)
        self.assertIn('id="queue"', html)
        self.assertEqual(html.count("<script"), 2)

    def test_emotion_label_queue_apply(self):
        from nekods import emotion, review
        stats = emotion.label(self.convs, FakeLLM(), self.d / "emo.jsonl", log=lambda *_: None)
        self.assertEqual(stats["labelled"], stats["ja_total"])
        self.assertTrue(all(c["emotion"] == "HAPPY" for c in self.convs if c["lang"] == "en"))  # disalin ke EN
        items = emotion.queue(self.convs)
        self.assertTrue(items and all("low_confidence_2" in i["flags"] for i in items))
        dec = {items[0]["rid"]: {"status": "edit", "values": {"emotion": "SAD"}},
               items[1]["rid"]: {"status": "reject", "values": {}}}
        out, cnt = review.apply_conversations(self.convs, dec)
        self.assertEqual(cnt["emotion_edited"], 1)
        self.assertEqual(cnt["emotion_rejected"], 1)
        # resume: cache dipakai, tidak memanggil LLM lagi
        class Boom:
            def chat_json(self, m): raise AssertionError("tidak boleh dipanggil")
        emotion.label(self.convs, Boom(), self.d / "emo.jsonl", log=lambda *_: None)

    def test_translate_checks_and_apply(self):
        from nekods import review, translate
        id_convs, stats = translate.translate(self.convs, FakeLLM(), self.d / "tr.jsonl", log=lambda *_: None)
        self.assertEqual(stats["translated"], len([c for c in self.convs if c["lang"] == "en"]))
        flags = {f for c in id_convs for fs in c["check_flags"].values() for f in fs}
        self.assertTrue(any(f.startswith("formal:") for f in flags))
        self.assertIn("anda", flags)
        en_by = {c["conv_id"]: c for c in self.convs if c["lang"] == "en"}
        ja_by = {c["conv_id"]: c for c in self.convs if c["lang"] == "ja"}
        items = translate.queue(id_convs, en_by, ja_by)
        self.assertTrue(items)
        rid = items[0]["rid"]
        dec = {rid: {"status": "edit", "values": {"msg_0": "udah makan belum?"}}}
        out, cnt = review.apply_conversations(id_convs, dec)
        edited = next(c for c in out if f"translation:{c['conv_id']}" == rid)
        self.assertEqual(edited["messages"][0]["content"], "udah makan belum?")
        n = translate.add_user_noise(out, ratio=1.0)
        self.assertGreater(n, 0)

    def test_adult_song_address_queues(self):
        from nekods import review
        self.assertIn("vol1/test01#1", self.meta["adult"]["keyword_hits_not_flagged"] + [
            r["scene_id"] for r in self.records if r["is_adult_scene"]])
        res = scan_terms.scan(self.records)
        items = review.address_queue(res, {"characters": {}})
        rid = next(i["rid"] for i in items if i["ref"]["slot"] == "calls" and i["ref"]["speaker"] == "chocola")
        rel, applied = review.apply_address({rid: {"status": "edit", "values": {"en": "Vanilla", "id": "Vanilla"}}},
                                            {i["rid"]: i for i in items}, {"characters": {}})
        self.assertEqual(rel["characters"]["chocola"]["calls"]["vanilla"]["id"], "Vanilla")
        # song: tandai satu baris lewat pola -> kind song dan memutus jendela
        recs, _ = script_index.build_index([("vol1", self.d / "scn")], rules=script_index.AdultRules([], []),
                                           song_patterns=["vol1/test01/0/2"])
        self.assertEqual(next(r for r in recs if r["utterance_id"] == "vol1/test01/0/2")["kind"], "song")
        convs, stats = conversations.build(recs)
        self.assertEqual(stats["drops"].get("break_song"), 1)

    def test_en_suspect(self):
        self.assertTrue(script_index.en_suspect(", that's the light switch."))
        self.assertTrue(script_index.en_suspect("sure is~"))
        self.assertTrue(script_index.en_suspect("'t be stupid!"))
        self.assertFalse(script_index.en_suspect("~ ♪ A cold glass of milk"))
        self.assertFalse(script_index.en_suspect("I'm here."))


def build_cst(strs: list[str]) -> bytes:
    """CatScene sintetis: header + zlib(body); body = 4 uint32 (ke-4 = offset string) + string cp932."""
    import struct, zlib
    table = b"\x00".join(x.encode("cp932") for x in strs) + b"\x00"
    body = struct.pack("<IIII", 0, 0, 0, 0) + table
    comp = zlib.compress(body)
    return b"CatScene" + struct.pack("<II", len(comp), len(body)) + comp


CST = ["\x010bg BG01", "\x01!嘉祥", "\x01 おはよう、ショコラ", "\x01\x02",
       "\x01!ショコラ", "\x010pcm A_01_001", "\x01 ご主人様、おはようございますにゃ！", "\x01\x02",
       "\x01 窓の外は晴れていた。", "\x01\x02",
       "\x01!メイプル", "\x010pcm C_01_002", "\x01 ♪ラララ～", "\x01\x02"]


class CatSceneVol3Test(unittest.TestCase):
    def test_cst_index_keeps_unvoiced_and_order(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "scene01").write_bytes(build_cst(CST))  # tanpa ekstensi, dikenali dari magic
            recs, meta = script_index.build_index([("vol3", d)], rules=script_index.AdultRules([], []),
                                                  song_patterns=[])
            self.assertEqual(meta["errors"], [])
            self.assertEqual([r["char"] for r in recs], ["kashou", "chocola", "narration", "maple"])
            self.assertEqual(recs[1]["voice_ids"], ["A_01_001"])
            self.assertEqual(recs[0]["voice_ids"], [])  # protagonis tak bersuara tetap ada
            self.assertTrue(recs[3]["song_hint"])
            self.assertEqual(recs[3]["utterance_id"], "vol3/scene01/0/3")
            convs, _ = conversations.build(recs)
            self.assertTrue(any(c["character"] == "chocola" for c in convs))

    def test_vol3_audio_audit_and_apply(self):
        from nekods import review, vol3_audio
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            raw, out = d / "raw", d / "gpt"
            (raw / "voice").mkdir(parents=True)
            out.mkdir()
            for n in ("a.ogg", "b.ogg", "c.ogg"):
                (raw / "voice" / n).write_bytes(b"OggS" + b"\x00" * 20)
            (raw / "asr_cache.json").write_text(json.dumps({
                "a.ogg": {"asr_text": "おはようございます", "norm": "", "duration": 2.0},
                "b.ogg": {"asr_text": "", "norm": "", "duration": 9.5},
                "c.ogg": {"asr_text": "ご視聴ありがとうございました", "norm": "", "duration": 4.0}}), encoding="utf-8")
            (out / "matched_report.json").write_text(json.dumps([{"ogg_file": "a.ogg", "voice_id": "A_01_001",
                "speaker_en": "chocola", "text_jp": "おはようございます", "similarity": 0.9, "duration": 2.0}]))
            (out / "needs_review.json").write_text(json.dumps([{"ogg_file": "c.ogg", "voice_id": "C_01_002",
                "speaker_en": "maple", "text_jp": "♪ラララ～", "similarity": 0.1, "duration": 4.0}]))
            rows, stats = vol3_audio.audit(raw, out)
            st = {r["ogg_file"]: r for r in rows}
            self.assertEqual(stats["by_status"], {"matched": 1, "unmatched": 1, "needs_review": 1})
            self.assertIn("asr_empty", st["b.ogg"]["hints"])
            self.assertIn("asr_hallucination", st["c.ogg"]["hints"])
            items = vol3_audio.queue(rows, d / "review" / "audio_vol3", matched_sample=0.0)
            self.assertEqual([i["ref"]["status"] for i in items], ["unmatched", "needs_review"])
            self.assertEqual(items[0]["fields"]["label"], "song")  # kosong + panjang -> tebakan nyanyian
            self.assertTrue((d / "review" / items[0]["audio"]).exists())
            html = review.render_html(items, "vol3_audio")
            self.assertIn("audio_vol3/b.ogg", html)
            res = vol3_audio.apply({items[0]["rid"]: {"status": "accept", "values": {}},
                                    items[1]["rid"]: {"status": "reject", "values": {}}},
                                   {i["rid"]: i for i in items})
            self.assertEqual(res["b.ogg"]["label"], "song")
            self.assertEqual(res["c.ogg"]["label"], "wrong_match")


if __name__ == "__main__":
    unittest.main()
