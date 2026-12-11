"""Tes kandidat naskah tambahan: aturan grup bernama, label Claude, review pemilik, merge idempoten."""
import unittest

from nekods import conversations, rescue

SPEAKERS = {"protagonist": "kashou", "targets": ["chocola", "maple"], "aliases": {"chocola": ["ショコラ"], "maple": ["メイプル"]}}
REL = {"characters": {"chocola": {"name": {"ja": "ショコラ", "en": "Chocola"}},
                      "maple": {"name": {"ja": "メイプル", "en": "Maple"}}}}


def rec(i, char, jp, en):
    return {"utterance_id": f"s/{i}", "scene_id": "s", "line_idx": i, "kind": "speech", "char": char,
            "text_jp": jp, "text_en": en, "is_multi_voice": False, "is_adult_scene": False}


class GrupNamedTest(unittest.TestCase):
    RECS = [rec(0, "maple", "今日は忙しかったわね、本当に", "It was really busy today."),
            rec(1, "kashou", "ショコラ、ちょっと手伝ってくれ", "Chocola, help me out a bit."),
            rec(2, "chocola", "はい、ご主人さま！ すぐ行きます！", "Yes, Master! Coming right away!")]

    def test_named_opening_kept_only_with_option(self):
        off, _ = conversations.build(self.RECS, SPEAKERS, conversations.Options(), REL)
        on, st = conversations.build(self.RECS, SPEAKERS, conversations.Options(grup_keep_named=True), REL)
        self.assertEqual([c for c in off if c["character"] == "chocola"], [])
        self.assertEqual([c["lang"] for c in on if c["character"] == "chocola"], ["ja", "en"])
        self.assertEqual(st["drops"]["grup_start_kept_named"], 1)


class RescueFlowTest(unittest.TestCase):
    def cands(self):
        msgs = [{"role": "user", "content": "u"}, {"role": "assistant", "content": "a"}]
        return [{"conv_id": "s/chocola/r0", "lang": "ja", "character": "chocola", "scene_id": "s", "messages": msgs, "n_exchanges": 1,
                 "rescue": "x", "review": "pending"},
                {"conv_id": "s/chocola/r0/en", "lang": "en", "character": "chocola", "scene_id": "s", "messages": msgs, "n_exchanges": 1,
                 "rescue": "x", "review": "pending"},
                {"conv_id": "s/maple/r1", "lang": "ja", "character": "maple", "scene_id": "s", "messages": msgs, "n_exchanges": 1,
                 "rescue": "x", "review": "pending"}]

    def test_flow(self):
        c = self.cands()
        st = rescue.apply_labels(c, {"s/chocola/r0": {"keep": True, "emos": ["HAPPY"]},
                                     "s/maple/r1": {"keep": False, "reason": "plot"}})
        self.assertEqual(st, {"ja_claude_ok": 1, "en_claude_ok": 1, "ja_claude_drop": 1})
        self.assertEqual(c[0]["split"], c[1]["split"])  # kembaran EN di split yang sama
        items = rescue.queue(c)
        self.assertEqual([i["rid"] for i in items], ["rescue:s/chocola/r0"])
        self.assertIn("[HAPPY]", items[0]["context"][1]["label"])
        rescue.apply(c, {"rescue:s/chocola/r0": {"status": "accept"}})
        merged, st = rescue.merge([], c)
        self.assertEqual(st["added"], 2)
        self.assertEqual({m["review"] for m in merged}, {"ok"})
        self.assertEqual(rescue.merge(merged, c)[1]["added"], 0)  # idempoten

    def test_bad_emotion_rejected(self):
        with self.assertRaises(AssertionError):
            rescue.apply_labels(self.cands(), {"s/chocola/r0": {"keep": True, "emos": ["HAPPY", "SAD"]}})


if __name__ == "__main__":
    unittest.main()
