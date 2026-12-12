"""Tes percakapan authored: cek aturan, konversi JA+EN, review, apply, merge idempoten."""
import tempfile
import unittest
from pathlib import Path

from nekods import authored, validate

ROW = {"id": "vanilla-a001", "character": "vanilla", "split": "train", "status": "draft", "note": "",
       "turns": [{"user": {"ja": "ただいま、バニラ", "en": "I'm home, Vanilla."}, "emo": "NEUTRAL",
                  "reply": {"ja": "おかえりなさい、ご主人。遅かったね。", "en": "Welcome back, Master. You're late."}},
                 {"user": {"ja": "ごめん、雨がひどくてさ", "en": "Sorry, the rain was awful."}, "emo": "SURPRISED",
                  "reply": {"ja": "……びしょ濡れ。タオル持ってくる。", "en": "...You're soaked. I'll get a towel."}}]}


def row(**kw):
    import copy
    r = copy.deepcopy(ROW)
    r.update(kw)
    return r


class AuthoredTest(unittest.TestCase):
    def test_problems(self):
        self.assertEqual(authored.problems(row()), [])
        bad = row()
        bad["turns"][0]["emo"] = "JOY"
        bad["turns"][1]["reply"]["ja"] = "うん"
        bad["turns"][1]["user"]["ja"] = "それはいいのよ"
        bad["turns"][0]["reply"]["en"] = "キス"
        self.assertEqual(set(authored.problems(bad)),
                         {"t0:emo", "t0:reply_lang", "t0:reply_suggestive", "t1:reply_length", "t1:user_feminine"})
        echo = row()
        echo["turns"][0]["reply"]["en"] = "I'm home, Vanilla? Welcome."
        self.assertIn("t0:answer_leak_en", authored.problems(echo))

    def test_convs_validate_and_merge(self):
        convs = authored.to_convs([row(status="ok")])
        self.assertEqual([c["conv_id"] for c in convs], ["authored/vanilla-a001", "authored/vanilla-a001/en"])
        self.assertEqual(convs[0]["emotions"], ["NEUTRAL", "SURPRISED"])
        res = validate.validate(convs, None, name_policy="user")
        self.assertTrue(res["ok"], res["errors"])
        script = {"conv_id": "s", "source": "script"}
        merged, st = authored.merge([script] + convs, [row(status="ok"), row(id="vanilla-a002")])
        self.assertEqual((st["removed_old"], st["added"]), (2, 2))  # draf tidak ikut, ganti total (idempoten)
        self.assertEqual(merged[0], script)

    def test_queue_apply_save(self):
        rows = [row(), row(id="vanilla-a002"), row(id="vanilla-a003", status="ok")]
        items = authored.queue(rows)
        self.assertEqual([i["rid"] for i in items], ["authored:vanilla-a001", "authored:vanilla-a002"])
        self.assertIn("[SURPRISED]", items[0]["context"][3]["label"])
        cnt = authored.apply(rows, {"authored:vanilla-a001": {"status": "accept"},
                                    "authored:vanilla-a002": {"status": "reject", "note": "kaku"}})
        self.assertEqual(cnt, {"ok": 1, "rejected": 1})
        with tempfile.TemporaryDirectory() as d:
            authored.save(rows, Path(d))
            back = authored.load(Path(d))
        self.assertEqual([r["status"] for r in back], ["ok", "rejected", "ok"])
        self.assertEqual(back[1]["note"], "kaku")





class AuthoredTextTest(unittest.TestCase):
    def test_round_trip(self):
        from nekods import authored as au
        rows = [{"id": "chocola-m001", "character": "chocola", "status": "draft", "split": "train",
                 "turns": [{"user": {"ja": "あ", "en": "a"}, "emo": "HAPPY", "reply": {"ja": "い", "en": "b"}}]},
                {"id": "maple-m001", "character": "maple", "status": "ok", "split": "train", "turns": []}]
        txt = au.to_text(rows).replace("\nok: ", "\nok: N kaku", 1)  # baris isian, bukan contoh di header
        self.assertNotIn("maple-m001", txt)  # hanya draf
        self.assertEqual(au.from_text(txt), {"authored:chocola-m001": {"status": "reject", "note": "kaku"}})


if __name__ == "__main__":
    unittest.main()
