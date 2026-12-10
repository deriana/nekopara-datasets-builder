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
        self.assertIn("{user}さん", van["messages"][1]["content"])  # nama protagonis -> {user}, -san tetap
        self.assertNotIn("嘉祥", van["messages"][1]["content"])
        van_en = next(c for c in convs if c["conv_id"] == "vol1/test01#0/vanilla/0/en")
        self.assertIn("{user}", van_en["messages"][1]["content"])
        rel = {"characters": {"vanilla": {"address_user": {"ja": "ご主人様"}}}}
        cs, _ = conversations.build(self.records, opts=conversations.Options(name_policy="replace"), relations=rel)
        self.assertIn("ご主人様", next(c for c in cs if c["conv_id"] == "vol1/test01#0/vanilla/0")["messages"][1]["content"])
        self.assertFalse(any(c["scene_id"] == "vol1/test01#1" for c in convs))  # adegan dewasa
        eve = ja["vol1/test01#2/chocola/0"]
        self.assertEqual(eve["messages"][0]["content"], "ご飯にしようか")  # 'にゃ' terlalu pendek -> putus
        self.assertEqual(stats["drops"]["assistant_too_thin"], 1)  # 'にゃ': isi < 5 huruf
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
        # batas 8–120 hanya untuk JA; terjemahan EN yang lebih panjang tetap lolos
        en = json.loads(json.dumps(next(c for c in convs if c["lang"] == "en")))
        en["messages"][-1]["content"] = "word " * 40  # 200 karakter
        ja = json.loads(json.dumps(next(c for c in convs if c["lang"] == "ja")))
        ja["conv_id"] += "-long"
        ja["messages"][-1]["content"] = "あ" * 200
        res = validate.validate([en, ja], idx)
        self.assertEqual(res["errors"]["assistant_length"]["examples"], [ja["conv_id"]])
        # emotions: satu label valid per giliran assistant, yang terakhir sama dengan emotion
        ok = json.loads(json.dumps(convs[0]))
        n = sum(m["role"] == "assistant" for m in ok["messages"])
        ok["emotions"], ok["emotion"] = ["HAPPY"] * n, "HAPPY"
        self.assertNotIn("schema_emotions", validate.validate([ok], idx)["errors"])
        for emos in (["HAPPY"] * (n + 1), ["JOY"] * n, ["HAPPY"] * (n - 1) + ["SAD"]):
            bad = dict(ok, emotions=emos)
            self.assertIn("schema_emotions", validate.validate([bad], idx)["errors"])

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



def rec(i, char, jp, en="", kind="speech", scene="volx/s#0"):
    return {"utterance_id": f"volx/s/0/{i}", "scene_id": scene, "line_idx": i, "char": char, "kind": kind,
            "text_jp": jp, "text_en": en, "is_multi_voice": False, "is_adult_scene": False}


SPK = {"aliases": {"kashou": ["嘉祥"], "chocola": ["ショコラ"], "vanilla": ["バニラ"], "azuki": ["アズキ"],
                   "coconut": ["ココナツ"]},
       "targets": ["chocola", "vanilla", "azuki", "coconut"], "protagonist": "kashou"}
REL = {"characters": {"coconut": {"name": {"en": "Coconut"}}, "azuki": {"calls": {"coconut": {"ja": "ナッツ", "en": "Nuts"}}}}}


class ConversationRulesTest(unittest.TestCase):
    def build(self, rows):
        return conversations.build(rows, SPK, relations=REL)

    def test_group_start_trims_first_exchange(self):
        rows = [rec(0, "vanilla", "ショコラはどう思いますか", "What do you think, Chocola?"),
                rec(1, "kashou", "まあ、いいんじゃないか", "Well, I think it's fine."),
                rec(2, "chocola", "ショコラもそう思うにゃ！", "Chocola thinks so too, nya!"),
                rec(3, "kashou", "ところで今日のケーキはどうだった？", "By the way, how was today's cake?"),
                rec(4, "chocola", "とってもおいしかったにゃ！", "It was super tasty, nya!")]
        convs, st = self.build(rows)
        ja = [c for c in convs if c["lang"] == "ja" and c["character"] == "chocola"]
        self.assertEqual(len(ja), 1)
        self.assertEqual(ja[0]["messages"][0]["content"], "ところで今日のケーキはどうだった？")  # pertukaran grup dibuang
        self.assertEqual(st["drops"]["grup_start_trimmed"], 1)

    def test_group_start_single_exchange_dropped(self):
        rows = [rec(0, "vanilla", "ご主人様、これはどうですか", "Master, how about this?"),
                rec(1, "kashou", "うん、いいと思うよ", "Yeah, I think it's good."),
                rec(2, "chocola", "ショコラも賛成にゃ！", "Chocola agrees, nya!")]
        convs, st = self.build(rows)
        self.assertFalse([c for c in convs if c["character"] == "chocola"])
        self.assertEqual(st["drops"]["grup_start_dropped"], 1)

    def test_assistant_addressing_other_is_cut(self):
        rows = [rec(0, "kashou", "アズキ、手伝ってくれ", "Azuki, give me a hand."),
                rec(1, "azuki", "しょうがないわね、手伝ってあげるわよ", "Geez, fine, I'll help you."),
                rec(2, "kashou", "助かるよ、ありがとう", "That's a big help, thanks."),
                rec(3, "azuki", "ナッツ、次の準備できてるわよ", "Nuts, I've got the next thing ready.")]
        convs, st = self.build(rows)
        az = [c for c in convs if c["lang"] == "en" and c["character"] == "azuki"]
        self.assertEqual([m["content"] for m in az[0]["messages"]], ["Azuki, give me a hand.", "Geez, fine, I'll help you."])
        self.assertEqual(st["drops"]["addresses_other"], 1)

    def test_suggestive_and_empty_user_dropped(self):
        rows = [rec(0, "kashou", "ただいま", "I'm home."),
                rec(1, "chocola", "おかえりなさい、キスしてにゃ", "Welcome back, give me a kiss, nya."),
                rec(2, "narration", "", "", kind="narration"),
                rec(3, "kashou", "……", "......"),
                rec(4, "chocola", "ご主人様、どうしたのかにゃ？", "Master, what's wrong, nya?")]
        convs, st = self.build(rows)
        self.assertFalse([c for c in convs if c["character"] == "chocola"])
        self.assertEqual(st["drops"]["suggestive"], 1)
        self.assertEqual(st["drops"]["user_no_content"], 1)


class FakeLLM:
    """Pengganti LLM untuk tes: emosi tetap, terjemahan sederhana (satu baku sengaja)."""

    def chat_json(self, messages):
        sysmsg = messages[0]["content"]
        if "annotate" in sysmsg:
            return {"emotion": "HAPPY", "confidence": 2, "reason": "tes", "standalone": False, "issue": "plot"}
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

    def test_conversation_sample_queue_en_context_and_apply_twins(self):
        from nekods import review
        items = review.conversation_sample_queue(self.convs, self.records, per_char=5, text="en")
        it = next(i for i in items if i["ref"]["conv_id"] == "vol1/test01#0/vanilla/0")
        texts = [c["text"] for c in it["context"]]
        self.assertTrue(any(c["label"].startswith("(sebelumnya)") for c in it["context"]))  # konteks naskah
        self.assertIn("Vanilla, count on you today.", texts)  # EN, bukan JP
        self.assertEqual(it["buttons"]["choices"][1]["status"], "reject")
        # percakapan sugestif selalu ikut diantrekan walau tidak terpilih sampel
        sug = json.loads(json.dumps(self.convs))
        en = next(c for c in sug if c["conv_id"] == "vol1/test01#2/chocola/0/en")
        en["messages"][-1]["content"] = "You're so horny today."
        q = review.conversation_sample_queue(sug, self.records, per_char=0, text="en")
        self.assertEqual([(i["ref"]["conv_id"], i["flags"]) for i in q], [("vol1/test01#2/chocola/0", ["sugestif"])])
        dec = {it["rid"]: {"status": "reject", "values": {"keep": "tidak"}}}
        out, cnt = review.apply_conversations(self.convs, dec)
        ids = {c["conv_id"] for c in out}
        self.assertNotIn("vol1/test01#0/vanilla/0", ids)
        self.assertNotIn("vol1/test01#0/vanilla/0/en", ids)  # kembaran EN ikut dibuang
        self.assertEqual(cnt["dropped"], 2)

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
        # penilaian standalone ikut tersimpan; prune membuang JA + kembaran EN
        self.assertTrue(all(c.get("standalone") is False and c.get("standalone_issue") == "plot"
                            for c in self.convs if c["lang"] == "ja"))
        keep, st = emotion.prune(self.convs)
        self.assertEqual(keep, [])
        self.assertEqual(st["dropped_total"], len(self.convs))
        keep, _ = emotion.prune(self.convs, {"suggestive"})
        self.assertEqual(len(keep), len(self.convs))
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

    def test_address_review_buttons_and_replace_guess(self):
        from nekods import review
        res = scan_terms.scan(self.records)
        rel = {"characters": {"chocola": {"address_user": {"ja": "ご主人さま", "id": "Majikan"}},
                              "vanilla": {"name": {"id": "Vanilla"}}}}
        items = review.address_queue(res, rel, text="en", buttons=True)
        it = next(i for i in items if i["ref"]["slot"] == "address_user" and i["character"] == "chocola")
        self.assertEqual(it["buttons"]["inputs"], ["id"])
        self.assertIn("goshujin-sama", it["title"])  # romaji untuk yang tidak membaca kana/kanji
        self.assertEqual(it["context"][0]["label"], "arti")
        it["context"] = it["context"][1:]
        self.assertTrue(it["context"] and all("ご主人" not in c["text"] for c in it["context"]))  # EN, bukan JP
        self.assertEqual((it["fields"]["ja"], it["fields"]["en"], it["fields"]["id"]), ("ご主人様", "Master", "Majikan"))
        call = next(i for i in items if i["ref"]["slot"] == "calls" and i["ref"]["target"] == "vanilla")
        self.assertEqual(call["fields"]["id"], "Vanilla")  # usulan awal = nama sasaran
        q = {i["rid"]: i for i in items}
        dec = {it["rid"]: {"status": "accept", "values": {"id": "Tuan"}}}
        rel2, _ = review.apply_address(dec, q, json.loads(json.dumps(rel)))
        self.assertEqual(rel2["characters"]["chocola"]["address_user"], {"ja": "ご主人様", "id": "Tuan", "en": "Master"})
        rel["characters"]["chocola"]["_verified"] = True  # sudah diverifikasi: tebakan tidak ditimpa, ditambah
        rel3, _ = review.apply_address(dec, q, json.loads(json.dumps(rel)))
        self.assertEqual(rel3["characters"]["chocola"]["address_user"]["id"], "Majikan / Tuan")

    def test_adult_review_flagged_and_old_candidates(self):
        from nekods import review
        from nekods.__main__ import _adult_items
        js = self.d / "dataset_data.js"
        js.write_text("window.NEKO_DATASET = " + json.dumps([
            {"vol": "vol1", "voice_id": "cho_0004", "is_adult": True},
            {"vol": "vol1", "voice_id": "cho_0005", "is_adult": False},
            {"vol": "vol1", "voice_id": "cho_0006", "is_adult": True}]) + ";", encoding="utf-8")
        items = _adult_items(self.records, self.meta, js)
        by = {i["ref"]["scene_id"]: i for i in items}
        self.assertEqual(items[0]["ref"]["scene_id"], "vol1/test01#1")  # yang sudah ditandai di depan
        flagged = by["vol1/test01#1"]
        self.assertIn("ditandai_config", flagged["flags"])
        self.assertEqual(flagged["fields"]["is_adult"], "ya")
        self.assertTrue(any(c["label"].startswith("⚑") for c in flagged["context"]))
        cand = by["vol1/test01#2"]  # 1 dari 2 baris bersuara bertanda adult lama
        self.assertEqual(cand["flags"], ["adult_lama_50%"])
        self.assertEqual(cand["fields"]["is_adult"], "ya")
        self.assertNotIn("vol1/test01#0", by)
        only = _adult_items(self.records, self.meta, js, skip_flagged=True, text="en")
        self.assertEqual([i["ref"]["scene_id"] for i in only], ["vol1/test01#2"])
        texts = [c["text"] for c in only[0]["context"] if c["label"].startswith("⚑")]
        self.assertEqual(texts, ["Yay! Chocola is starving, nya!"])  # teks EN, bukan JP
        res = review.apply_adult({flagged["rid"]: {"status": "edit", "values": {"is_adult": "tidak"}},
                                  cand["rid"]: {"status": "accept", "values": {}}})
        self.assertEqual(res, {"add_to_adult_scenes": ["vol1/test01#2"], "cleared": ["vol1/test01#1"]})
        # nilai bawaan kartu ("tidak") dipakai bila keputusan tidak mengubahnya
        items = {cand["rid"]: {**cand, "fields": {"is_adult": "tidak"}}}
        res = review.apply_adult({cand["rid"]: {"status": "accept", "values": {}}}, items)
        self.assertEqual(res["cleared"], ["vol1/test01#2"])
        # mode dua tombol: Ya (accept) / Bukan (reject)
        self.assertEqual([c["value"] for c in cand["buttons"]["choices"]], ["ya", "tidak"])
        res = review.apply_adult({cand["rid"]: {"status": "reject", "values": {"is_adult": "tidak"}},
                                  flagged["rid"]: {"status": "accept", "values": {"is_adult": "ya"}}})
        self.assertEqual(res, {"add_to_adult_scenes": ["vol1/test01#1"], "cleared": ["vol1/test01#2"]})
        html = review.render_html(only, "adult")
        self.assertIn('id="breset"', html)
        self.assertIn("Ya, adult (Y)", html)

    def test_romaji(self):
        from nekods.romaji import gloss, kana_to_romaji, to_romaji
        cases = {"ご主人さま": "goshujin-sama", "お兄ちゃん": "onii-chan", "兄様": "nii-sama", "アタシ": "atashi",
                 "ぼく": "boku", "時雨さま": "Shigure-sama", "メイプルお姉ちゃん": "Maple-onee-chan",
                 "嘉祥さん": "Kashou-san", "バニラ": "Vanilla"}
        for jp, ro in cases.items():
            self.assertEqual(to_romaji(jp), ro, jp)
        self.assertEqual([kana_to_romaji(x) for x in ("きゃく", "しょうがない", "ちょっと", "じゃあ")],
                         ["kyaku", "shouganai", "chotto", "jaa"])
        self.assertIn("-chan", gloss("ショコラちゃん"))
        self.assertIn("salah tangkap", gloss("うち"))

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

    def test_cstl_english_for_catscene(self):
        def num(n):
            out = b""
            while n >= 255:
                out += b"\xff"
                n -= 255
            return out + bytes([n])

        def s(t):
            b = t.encode("utf-8")
            return num(len(b)) + b

        langs = ("cn", "en", "jp")
        entries = [{"cn": ("", ""), "en": ("Kashou", "「Morning, Chocola.」"), "jp": ("嘉祥", "「おはよう、ショコラ」")},
                   {"cn": ("", ""), "en": ("Chocola", "「Good morning, Master, nya!」"),
                    "jp": ("ショコラ", "「ご主人様、おはようございますにゃ！」")},
                   {"cn": ("", ""), "en": ("", "It was sunny outside." + "x" * 300), "jp": ("", "窓の外は晴れていた。")}]
        cstl = b"CSTL\x00\x00\x00\x00" + num(len(langs)) + b"".join(s(l) for l in langs) + num(len(entries))
        for e in entries:
            for l in langs:
                cstl += s(e[l][0]) + s(e[l][1])
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "scene01.cst").write_bytes(build_cst(CST))
            (d / "scene01.Xnog").write_bytes(cstl)  # stem sama = tabel terjemahan adegan itu
            recs, meta = script_index.build_index([("vol3", d)], rules=script_index.AdultRules([], []),
                                                  song_patterns=[])
            self.assertEqual(meta["errors"], [])
            self.assertEqual([r["text_en"] for r in recs][:2], ["Morning, Chocola.", "Good morning, Master, nya!"])
            self.assertEqual(recs[1]["speaker_en"], "Chocola")
            self.assertTrue(recs[2]["text_en"].startswith("It was sunny outside."))  # panjang > 255 byte
            self.assertEqual(recs[3]["text_en"], "")  # tidak ada di CSTL
            self.assertEqual(meta["cstl_en"]["vol3"]["files"], 1)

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
