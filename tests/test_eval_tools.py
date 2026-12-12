"""Tes alat eval: metrik address_ok dan skor banding buta."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "eval" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


run_eval = load("run_eval")
compare = load("compare")


class AddressTest(unittest.TestCase):
    def test_address(self):
        cases = [("chocola", "ja", "ご主人さま、おかえりなさい！", True),
                 ("chocola", "ja", "お兄ちゃん、おかえり", False),
                 ("vanilla", "ja", "ご主人さま、どうぞ", False),   # panggilan Chocola memuat panggilan Vanilla
                 ("vanilla", "ja", "ご主人、どうぞ", True),
                 ("chocola", "id", "Kakak, Chocola laper", False),
                 ("coconut", "id", "Kakak, Kak Azuki marah lagi", True),
                 ("shigure", "en", "Welcome back, Master!", False),
                 ("fraise", "id", "Kak {user}, saya sudah siap.", True)]
        for persona, lang, text, want in cases:
            self.assertEqual(run_eval.address_ok(text, persona, lang), want, (persona, lang, text))


class CompareScoreTest(unittest.TestCase):
    def test_score(self):
        key = {"models": ["m1", "m2"], "key": {
            "compare:t3st:0": {"A": "m1", "B": "m2", "persona": "chocola", "item": "ctx-ja-mem-cat"},
            "compare:t3st:1": {"A": "m2", "B": "m1", "persona": "maple", "item": "x"},
            "compare:t3st:2": {"A": "m1", "B": "m2", "persona": "azuki", "item": "ctx-ja-rel-maple"}}}
        kp = compare.EVAL_DIR / "outputs" / "compare_key_t3st.json"
        kp.parent.mkdir(exist_ok=True)
        kp.write_text(json.dumps(key), encoding="utf-8")
        try:
            dec = {"decisions": {"compare:t3st:0": {"status": "accept", "values": {"pick": "A"}},
                                 "compare:t3st:1": {"status": "accept", "values": {"pick": "A"}},
                                 "compare:t3st:2": {"status": "edit", "values": {"pick": "="}}}}
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "dec.json"
                p.write_text(json.dumps(dec), encoding="utf-8")
                res = compare.score(p)["t3st"]
        finally:
            kp.unlink()
        self.assertEqual(res["menang"], {"m1": 1, "m2": 1, "seri": 1})
        self.assertEqual(res["win_rate"], {"m1": 50.0, "m2": 50.0})
        self.assertEqual(res["per_kategori"]["mem"], {"m1": 1})


class CompareTextTest(unittest.TestCase):
    def test_from_text(self):
        txt = ("#1  chocola · id · memory   [compare:q:0]\nA: x\nB: y\npilih: a\n\n"
               "#2  maple · en · heldout   [compare:q:1]\npilih: S\n\n"
               "#3  azuki · id · relation   [compare:q:2]\npilih: \n")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "isian.txt"
            p.write_text(txt, encoding="utf-8")
            dec = compare.from_text(p)
        self.assertEqual(dec, {"compare:q:0": {"status": "accept", "values": {"pick": "A"}},
                               "compare:q:1": {"status": "edit", "values": {"pick": "="}}})


if __name__ == "__main__":
    unittest.main()
