"""Tes contoh emas TL ID: draf tidak dipakai penerjemah sebelum disetujui, cek gaya, terapkan keputusan."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nekods import gold, translate

REL = {"characters": {"chocola": {"name": {"en": "Chocola", "id": "Chocola"}, "slang_level": 1,
                                  "address_user": {"en": "Master", "id": "Tuan"}}}}
STYLE = {"formal_markers": ["tidak", "sudah"]}


class GoldTest(unittest.TestCase):
    def setUp(self):
        self.style = translate.Style(REL, STYLE)

    def test_problems(self):
        ok = {"en": "Master, I'm hungry~!", "id": "Tuan, Chocola laper~!"}
        bad = {"en": "Master, I'm not hungry.", "id": "Anda, saya tidak lapar."}
        self.assertEqual(gold.problems("chocola", ok, self.style), [])
        self.assertEqual(gold.problems("chocola", bad, self.style),
                         ["formal:tidak", "anda", "address_missing:Tuan"])

    def test_draft_not_used_until_approved(self):
        rows = [{"en": "a", "id": "A", "sumber": "s1", "status": "draft"},
                {"en": "b", "id": "B", "sumber": "s2"},                      # tulisan pemilik (tanpa status)
                {"en": "c", "id": "C", "sumber": "s3", "status": "draft"}]
        with tempfile.TemporaryDirectory() as d:
            gdir = Path(d) / "gold_id"
            gdir.mkdir()
            (gdir / "chocola.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            with mock.patch.object(translate, "CONFIG", Path(d)):
                self.assertEqual([r["en"] for r in translate.gold_examples("chocola")], ["b"])
                loaded = gold.load(gdir)
                items = gold.queue(loaded, self.style)
                self.assertEqual([i["rid"] for i in items], ["gold_id:chocola:s1", "gold_id:chocola:s3"])
                dec = {"gold_id:chocola:s1": {"status": "edit", "values": {"id": "A baru"}},
                       "gold_id:chocola:s3": {"status": "reject"}}
                self.assertEqual(gold.apply(loaded, dec, "uji"), {"edited": 1, "ok": 1, "rejected": 1})
                gold.save(loaded, gdir)
                self.assertEqual([r["id"] for r in translate.gold_examples("chocola")], ["A baru", "B"])


if __name__ == "__main__":
    unittest.main()
