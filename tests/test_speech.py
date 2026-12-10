"""Tes nekods.speech dengan audio sintetis (numpy). Butuh pyarrow, numpy, soundfile:

    uv run --with pyarrow --with numpy --with soundfile python tests/test_speech.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import numpy as np
    import pyarrow as pa  # noqa: F401
    import pyarrow.parquet as pq
    import soundfile  # noqa: F401
    DEPS = True
except ImportError:  # pragma: no cover
    DEPS = False

if DEPS:
    from nekods import speech
    from nekods.common import read_jsonl, write_jsonl

SR = 32000


def wav(x):
    return speech.encode(np.asarray(x, dtype="float32"), SR)


def speech_like(dur=2.0, lead=0.0, trail=0.0, amp=0.1, seed=0):
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.arange(n) / SR
    # semburan suku kata 5 Hz dengan nada yang terus bergeser
    env = (np.sin(2 * np.pi * 5 * t) > 0).astype("float32")
    f = 220 + 80 * np.sin(2 * np.pi * 1.3 * t)
    sig = amp * env * (np.sin(2 * np.pi * np.cumsum(f) / SR) + 0.3 * rng.standard_normal(n))
    return np.concatenate([np.zeros(int(lead * SR)), sig, np.zeros(int(trail * SR))])


def song_like(dur=5.0, amp=0.2):
    # nada tahan 0.5 s per not, voiced terus-menerus
    notes = [440, 494, 523, 587, 659, 587, 523, 494, 440, 392]
    seg = int(0.5 * SR)
    parts = [amp * np.sin(2 * np.pi * notes[i % len(notes)] * np.arange(seg) / SR) for i in range(int(dur / 0.5))]
    return np.concatenate(parts)


def row(vid, audio, series="vol1", sim=0.9, ja="「おはようございます、ご主人様」", en="「Good morning, Master.」",
        speaker="chocola", adult=False, dur=None):
    return {"audio": {"bytes": wav(audio), "path": f"{vid}.wav"}, "transcription": ja, "translation_en": en,
            "speaker": speaker, "speaker_jp": "ショコラ", "series": series, "voice_id": vid,
            "duration": dur if dur is not None else len(audio) / SR, "similarity": sim, "is_adult": adult}


@unittest.skipUnless(DEPS, "butuh pyarrow, numpy, soundfile")
class SpeechTest(unittest.TestCase):
    def test_text_flags(self):
        self.assertTrue(speech.en_is_truncated("「 sure is~ the weather」"))
        self.assertTrue(speech.en_is_truncated("「, that's the light switch.」"))
        self.assertTrue(speech.en_is_truncated("「! And if he needs」"))
        self.assertFalse(speech.en_is_truncated("「... So this string turns off the lights?」"))
        self.assertFalse(speech.en_is_truncated("「~ ♪ A cold glass of milk」"))
        self.assertFalse(speech.en_is_truncated("「Good morning, Master.」"))
        self.assertTrue(speech.en_is_empty("「」"))
        self.assertEqual(speech.align_of("vol4", 1.0), ("none_constant", None))
        self.assertEqual(speech.align_of("vol1", 0.7)[0], "difflib_whisper_small")
        self.assertTrue(speech.LYRIC_RE.search("ふんふん、ふふーん、ふーん♪"))
        self.assertFalse(speech.LYRIC_RE.search("ほら、もっと気持ちよくしてあげる……♪"))  # ♪ bukan nyanyian

    def test_analyze_flags(self):
        rows = [
            row("a_0001", speech_like(2.0)),
            row("a_0002", speech_like(2.0, lead=0.6, trail=0.8), sim=0.5),
            row("a_0003", np.clip(speech_like(2.0, amp=3.0), -1, 1)),
            row("a_0004", speech_like(2.0), ja="Hello hello", en="「 sure is~」"),
            row("a_0005", speech_like(2.0), series="vol4", sim=1.0),
            row("a_0006", song_like(), ja="「ら～ら～ら～♪」"),
        ]
        opts = speech.SpeechOptions(use_librosa=False)
        speech.analyze_rows(rows, None, opts)
        f = {r["voice_id"]: set(r["flags"]) for r in rows}
        self.assertNotIn("low_align", f["a_0001"])
        self.assertTrue({"low_align", "long_silence"} <= f["a_0002"])
        self.assertIn("clipping", f["a_0003"])
        self.assertTrue({"no_ja_text", "en_truncated"} <= f["a_0004"])
        self.assertTrue(rows[3]["excluded"])
        self.assertEqual(rows[4]["align_method"], "none_constant")
        self.assertNotIn("low_align", f["a_0005"])
        self.assertIn("song_candidate", f["a_0006"])
        self.assertEqual(rows[0]["text_clean"], "おはようございます、ご主人様")

    def test_index_restores_and_scene_adult(self):
        with tempfile.TemporaryDirectory() as d:
            idx = Path(d) / "script_index.jsonl"
            write_jsonl(idx, [
                {"utterance_id": "vol1/s/0/1", "scene_id": "vol1/s#0", "is_adult_scene": True, "voice_ids": ["a_0001"],
                 "text_jp": "おはよう", "text_en": "Morning."},
                {"utterance_id": "vol1/s/1/1", "scene_id": "vol1/s#1", "is_adult_scene": False, "voice_ids": ["a_0002"],
                 "text_jp": "ただいまにゃ", "text_en": "I'm home, nya."},
            ])
            m = speech.index_map_from_script_index(idx)
            rows = [row("a_0001", speech_like()), row("a_0002", speech_like(), ja="", en="「 home」"),
                    row("a_0009", speech_like())]
            speech.analyze_rows(rows, m, speech.SpeechOptions(use_librosa=False))
            self.assertIn("adult_scene_mismatch", rows[0]["flags"])
            self.assertTrue(rows[0]["is_adult_scene"] and rows[0]["excluded"])
            self.assertIn("ja_restored", rows[1]["flags"])
            self.assertIn("en_restored", rows[1]["flags"])
            self.assertEqual(rows[1]["text_clean"], "ただいまにゃ")
            self.assertEqual(rows[1]["translation_en"], "I'm home, nya.")
            self.assertFalse(rows[1]["excluded"])
            self.assertIn("not_in_index", rows[2]["flags"])

    def test_process_audio_trim_and_normalize(self):
        x = speech_like(2.0, lead=1.0, trail=1.0, amp=0.02)
        out, st = speech.process_audio(wav(x), None, speech.SpeechOptions())
        y, sr = speech.decode(out)
        self.assertLess(len(y) / sr, 2.0 + 2 * 0.1 + 0.05)
        after = speech.audio_stats(y, sr, speech.SpeechOptions())
        self.assertLessEqual(after["lead_sil"], 0.15)
        self.assertLessEqual(after["peak_dbfs"], -0.9)
        self.assertTrue(abs(after["rms_dbfs"] + 20) < 1.5 or st["peak_limited"])

    def test_split_groups(self):
        rows = []
        for sp in ("chocola", "vanilla"):
            for i in range(120):
                r = {"voice_id": f"{sp[:3]}_drama_{i:04d}", "speaker": sp}
                rows.append(r)
        st = speech.assign_split(rows, seed=3, test_per_speaker=30)
        groups = {}
        for r in rows:
            groups.setdefault(r["split_group"], set()).add(r["split"])
        self.assertTrue(all(len(v) == 1 for v in groups.values()))
        for sp in ("chocola", "vanilla"):
            n = st["test_by_speaker"].get(sp, 0)
            self.assertTrue(30 <= n <= 60, (sp, n))

    def test_run_queue_and_apply(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            rows = [row("a_0001", speech_like(seed=1)), row("a_0002", speech_like(seed=2), sim=0.5),
                    row("a_0003", song_like(), ja="「ら～ら～ら～♪」"), row("a_0004", speech_like(seed=4), adult=True, sim=0.5),
                    row("a_0005", speech_like(seed=5))]
            src = d / "in-00000.parquet"
            speech._write([{**r, "duration_orig": r["duration"]} for r in rows], src)
            out = d / "out"
            st = speech.run([src], out, None, speech.SpeechOptions(use_librosa=False), review_sample=0.5)
            q = list(read_jsonl(out / "review" / "queue_speech.jsonl"))
            rids = {i["rid"] for i in q}
            self.assertIn("speech:a_0002", rids)
            self.assertIn("speech:a_0003", rids)
            self.assertNotIn("speech:a_0004", rids)  # adegan dewasa tidak diantrekan
            item = next(i for i in q if i["rid"] == "speech:a_0003")
            for k in ("rid", "kind", "character", "title", "flags", "context", "audio", "fields", "options", "ref"):
                self.assertIn(k, item)
            self.assertEqual(item["fields"]["label"], "song")
            self.assertEqual(item["options"]["label"], ["speech", "song", "nonverbal", "wrong_text"])
            self.assertTrue((out / "review" / item["audio"]).exists())
            self.assertEqual(st["excluded_by_reason"].get("adult_scene"), 1)
            fixed = pq.read_table(out / "speech_fixed-in-00000.parquet").to_pylist()
            self.assertTrue(all(r["audio_processed"] != r["excluded"] for r in fixed))
            res = speech.apply_decisions(out, {
                "speech:a_0003": {"status": "edit", "values": {"label": "song"}, "note": ""},
                "speech:a_0002": {"status": "edit", "values": {"label": "speech", "transcription": "こんにちは"}, "note": ""},
                "speech:a_0001": {"status": "reject", "values": {}, "note": "noise"},
                "speech:a_0005": {"status": "accept", "values": {}, "note": ""},
            })
            self.assertEqual(res["exclude_song"], 1)
            fixed = {r["voice_id"]: r for r in pq.read_table(out / "speech_fixed-in-00000.parquet").to_pylist()}
            self.assertTrue(fixed["a_0003"]["excluded"])
            self.assertEqual(fixed["a_0002"]["text_clean"], "こんにちは")
            self.assertEqual(fixed["a_0001"]["exclude_reason"], "noise")
            self.assertTrue(fixed["a_0005"]["reviewed"])
            json.dumps(st)


    def test_librosa_song_vs_speech(self):
        try:
            import librosa  # noqa: F401
        except ImportError:
            self.skipTest("librosa tidak terpasang")
        o = speech.SpeechOptions()
        pf_song = speech.pitch_features(np.asarray(song_like(5.0), "float32"), SR, o)
        pf_sp = speech.pitch_features(np.asarray(speech_like(4.0), "float32"), SR, o)
        self.assertTrue(speech.detect_song("", 5.0, False, pf_song, o))
        self.assertFalse(speech.detect_song("", 4.0, False, pf_sp, o))


if __name__ == "__main__":
    unittest.main()
