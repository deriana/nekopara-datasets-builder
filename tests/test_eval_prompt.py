"""Tes perakit system prompt eval (blok [Hubungan] full / compact / dynamic) dengan relasi sintetis."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

import run_eval  # noqa: E402

REL = {
    "kashou": {"name": {"id": "Kashou"}},
    "chocola": {"name": {"id": "Chocola"},
                "calls": {"vanilla": {"id": "Vanilla"}, "coconut": {"id": "Coco-chan"}, "azuki": {"id": "Azu"}},
                "view_of": {"vanilla": {"id": "Kembaranku."}, "coconut": {"id": "Kakak yang tinggi."},
                            "azuki": {"id": "Kakak tertua."}}},
    "vanilla": {"name": {"id": "Vanilla"}, "aliases": ["vani"]},
    "coconut": {"name": {"id": "Coconut"}, "aliases": ["nuts"]},
    "azuki": {"name": {"id": "Azuki"}},
}
PERSONA = {"id": "chocola", "lang": "id", "name": "Chocola", "role": "", "personality": ["ceria"],
           "first_person": "Chocola", "address_user_as": "Tuan", "speech_style": "", "taboo": [],
           "examples": [{"user": "", "assistant": ""}]}


class EvalPromptTest(unittest.TestCase):
    def setUp(self):
        self._rel = run_eval.RELATIONS
        run_eval.RELATIONS = REL
        run_eval._MENTION_RE.clear()

    def tearDown(self):
        run_eval.RELATIONS = self._rel
        run_eval._MENTION_RE.clear()

    def test_full_lists_everyone_with_views(self):
        sp = run_eval.compile_system_prompt(PERSONA, None, "full")
        self.assertIn('- Coconut: kamu panggil "Coco-chan". Kakak yang tinggi.', sp)
        self.assertIn("Kembaranku.", sp)

    def test_compact_has_calls_only(self):
        sp = run_eval.compile_system_prompt(PERSONA, None, "compact", "ceritain Vanilla dong")
        self.assertIn("Panggilanmu ke yang lain: Vanilla, Coconut=Coco-chan, Azuki=Azu.", sp)
        self.assertNotIn("Kembaranku.", sp)

    def test_dynamic_adds_view_only_for_mentioned(self):
        sp = run_eval.compile_system_prompt(PERSONA, None, "dynamic", "aku capek banget hari ini")
        self.assertIn("Panggilanmu ke yang lain:", sp)
        self.assertNotIn("Kembaranku.", sp)
        sp = run_eval.compile_system_prompt(PERSONA, None, "dynamic", "ceritain vanilla dong")
        self.assertIn("- Vanilla: Kembaranku.", sp)
        self.assertNotIn("Kakak yang tinggi.", sp)

    def test_dynamic_detects_aliases_and_nicknames(self):
        self.assertEqual(run_eval.mentioned_chars("Nuts lagi ngapain?", "chocola"), ["coconut"])
        self.assertEqual(run_eval.mentioned_chars("tadi Coco-chan bilang gitu", "chocola"), ["coconut"])
        self.assertEqual(run_eval.mentioned_chars("Azu marah tuh", "chocola"), ["azuki"])
        self.assertEqual(run_eval.mentioned_chars("vanillanya habis", "chocola"), [])  # bukan kata utuh

    def test_build_messages_uses_recent_context_and_skips_empty_examples(self):
        msgs = run_eval.build_messages(PERSONA, [{"role": "user", "content": "Coconut ke mana?"}], None)
        self.assertIn("- Coconut: Kakak yang tinggi.", msgs[0]["content"])
        self.assertEqual([m["role"] for m in msgs], ["system", "user"])  # slot contoh kosong dilewati


if __name__ == "__main__":
    unittest.main()
