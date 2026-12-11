"""Tes ekspor training: tag emosi per giliran, split test dibuang, persona kosong ditolak."""
import json
import tempfile
import unittest
from pathlib import Path

from nekods import export

PERSONA = {"id": "chocola", "lang": "id", "name": "Chocola", "role": "Kucing di La Soleil.",
           "personality": ["ceria"], "first_person": "Chocola", "address_user_as": "Tuan",
           "speech_style": "", "taboo": [], "examples": [{"user": "halo", "assistant": "[HAPPY] Halo!"}]}
TODO = dict(PERSONA, role="", personality=[], first_person="", address_user_as="")


def conv(cid, split="train", char="chocola", emos=("HAPPY", "SHY")):
    return {"conv_id": cid, "character": char, "lang": "id", "source": "script", "split": split,
            "emotions": list(emos), "emotion": emos[-1],
            "messages": [{"role": "user", "content": "Aku pulang, Vanilla mana?"},
                         {"role": "assistant", "content": "Selamat datang, {user}!"},
                         {"role": "user", "content": "Makasih."},
                         {"role": "assistant", "content": "Hehe..."}]}


class ExportTest(unittest.TestCase):
    def test_export(self):
        personas = {("chocola", "id"): PERSONA, ("vanilla", "id"): TODO}
        convs = [conv("a"), conv("b", split="validation"), conv("t", split="test"),
                 conv("v", char="vanilla"), conv("m", char="maple"), conv("e", emos=("HAPPY",))]
        with tempfile.TemporaryDirectory() as d:
            m = export.export(convs, Path(d), personas)
            train = [json.loads(l) for l in (Path(d) / "train.jsonl").read_text(encoding="utf-8").splitlines()]
            prompts = json.loads((Path(d) / "system_prompts.json").read_text(encoding="utf-8"))
        self.assertEqual(list(prompts), ["chocola.id"])  # persona todo (vanilla) tidak ikut
        self.assertEqual((m["files"]["train"]["rows"], m["files"]["validation"]["rows"]), (1, 1))
        self.assertEqual(m["skipped"], {"split_test": 1, "persona_todo": 1, "persona_missing": 1, "no_emotions": 1})
        msgs = train[0]["messages"]
        self.assertEqual(msgs[0]["role"], "system")
        self.assertIn("Kamu adalah Chocola", msgs[0]["content"])
        self.assertNotIn("Halo!", json.dumps(msgs, ensure_ascii=False))  # few-shot tidak ikut
        self.assertEqual([x["content"] for x in msgs if x["role"] == "assistant"],
                         ["[HAPPY] Selamat datang, {user}!", "[SHY] Hehe..."])
        self.assertEqual(m["emotions"], {"HAPPY": 2, "SHY": 2})
        # split test -> butir heldout: riwayat bertag, kunci = emosi giliran terakhir
        self.assertEqual(m["heldout"], {"id": 1})
        with tempfile.TemporaryDirectory() as d:
            export.export(convs, Path(d), personas)
            item = json.loads((Path(d) / "heldout_id.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((item["persona"], item["category"]), ("chocola", "heldout"))
        self.assertEqual(item["messages"][-1], {"role": "user", "content": "Makasih."})
        self.assertEqual(item["messages"][1]["content"], "[HAPPY] Selamat datang, {user}!")
        self.assertEqual((item["expect"]["emotion_any_of"], item["reference"]), (["SHY"], "Hehe..."))

    def test_draft_and_length(self):
        draft = dict(PERSONA, _draft="cek dulu")
        self.assertEqual(export.persona_status(draft), "draft")
        self.assertEqual(export.persona_status(TODO), "todo")
        with tempfile.TemporaryDirectory() as d:
            m = export.export([conv("a")], Path(d), {("chocola", "id"): draft}, allow_draft=False)
            self.assertEqual(m["skipped"], {"persona_draft": 1})
            m = export.export([conv("a")], Path(d), {("chocola", "id"): PERSONA}, max_tokens=10)
            self.assertEqual(m["skipped"], {"too_long": 1})
        self.assertGreater(export.est_tokens("こんにちは"), export.est_tokens("hello"))

    def test_translation_needs_review_when_flagged(self):
        tr = lambda cid, split="train", **kw: dict(conv(cid, split), source="synthetic_reviewed", **kw)  # noqa: E731
        convs = [tr("clean", check_flags={}, review="pending"),                    # lolos cek -> dipakai
                 tr("flag", check_flags={"1": ["anda"]}, review="pending"),       # ditandai, belum direview
                 tr("fixed", check_flags={"1": ["anda"]}, review="edited"),       # ditandai, sudah diedit
                 tr("tflag", split="test", check_flags={"1": ["anda"]}, review="pending")]
        with tempfile.TemporaryDirectory() as d:
            m = export.export(convs, Path(d), {("chocola", "id"): PERSONA})
        self.assertEqual(m["files"]["train"]["rows"], 2)
        self.assertEqual(m["skipped"], {"translation_unreviewed": 2})
        self.assertEqual(m["heldout"], {})  # butir uji yang belum direview juga tidak dipakai


class ReadyTest(unittest.TestCase):
    def test_empty_dir_not_ready(self):
        from nekods import ready
        with tempfile.TemporaryDirectory() as d:
            res = ready.check(Path(d))
        self.assertEqual([r["n"] for r in res], list(range(1, 12)))
        self.assertFalse(ready.is_ready(res))
        self.assertIn("BELUM SIAP", ready.render(res))
        self.assertTrue(ready.is_ready([{"ok": True, "optional": False}, {"ok": False, "optional": True}]))


if __name__ == "__main__":
    unittest.main()
