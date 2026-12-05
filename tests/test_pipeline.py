"""Unit tests for build_nekopara_dataset.py."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build_nekopara_dataset import (
    AudioMatcher,
    AudioScanner,
    CatSystemParser,
    CharacterClassifier,
    ConfigManager,
    DatasetBuilder,
    DatasetValidator,
    DEFAULT_CHARACTERS,
    DEFAULT_CONFIG,
    JapaneseTextCleaner,
    KiriKiriParser,
)


class TestJapaneseTextCleaner(unittest.TestCase):
    def setUp(self) -> None:
        self.cleaner = JapaneseTextCleaner()

    def test_clean_ruby_and_wait_tags(self) -> None:
        raw = '[ruby text="猫"]ねこ%wait;だよ！'
        cleaned, review, reasons = self.cleaner.clean(raw)
        self.assertEqual(cleaned, "ねこだよ！")
        self.assertFalse(review)
        self.assertEqual(reasons, [])

    def test_preserves_japanese_punctuation(self) -> None:
        raw = "ご主人様、おはようございます！？"
        cleaned, review, _ = self.cleaner.clean(raw)
        self.assertEqual(cleaned, "ご主人様、おはようございます！？")
        self.assertFalse(review)

    def test_flags_action_only_line(self) -> None:
        cleaned, review, reasons = self.cleaner.clean("（ドアをノックする音）")
        self.assertEqual(cleaned, "（ドアをノックする音）")
        self.assertTrue(review)
        self.assertIn("action_only_parentheses", reasons)


class TestParsers(unittest.TestCase):
    def test_kirikiri_recursive_json_discovery(self) -> None:
        cleaner = JapaneseTextCleaner()
        parser = KiriKiriParser(cleaner, "vol0")
        payload = {
            "scenes": [
                {
                    "texts": [
                        {"speaker": "ショコラ", "text": ["おはよう", "ございます！"], "voice": "cho_0001"},
                        {"speaker": "ナレーション", "text": "朝の光が差し込む。"},
                    ]
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            jp = Path(tmp) / "scene001.json"
            jp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            entries, errors = parser.parse_file(jp)
        self.assertEqual(errors, [])
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].audio_filename, "cho_0001")
        self.assertEqual(entries[0].text, "おはようございます！")
        self.assertEqual(entries[1].audio_filename, "")

    def test_catsystem_binary_container_rejected_safely(self) -> None:
        cleaner = JapaneseTextCleaner()
        parser = CatSystemParser(cleaner, "vol3")
        with tempfile.TemporaryDirectory() as tmp:
            cp = Path(tmp) / "scene001.cstl"
            cp.write_bytes(b"CSTL\x00\x01\x02\x03binarydata")
            entries, errors = parser.parse_file(cp)
        self.assertEqual(entries, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("binary_catsystem_container", errors[0].message)


class TestMatchingAndDatasetOutput(unittest.TestCase):
    def _create_mono_wav(self, path: Path, rate: int = 32000) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"\x00\x00" * 320)

    def test_pairing_classification_and_metadata_writer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            in_dir = root / "extracted"
            out_dir = root / "dataset"
            wav_in = in_dir / "voice" / "cho_0001.ogg"
            wav_in.parent.mkdir(parents=True, exist_ok=True)
            wav_in.write_bytes(b"dummy")

            cleaner = JapaneseTextCleaner()
            jp = in_dir / "scn" / "s1.json"
            jp.parent.mkdir(parents=True, exist_ok=True)
            jp.write_text(
                json.dumps(
                    {"scenes": [{"texts": [{"speaker": "ショコラ", "text": "こんにちは！", "voice": "cho_0001"}]}]},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            dlgs, _ = KiriKiriParser(cleaner, "vol0").parse_file(jp)
            audios = AudioScanner().index([wav_in], in_dir)
            classifier = CharacterClassifier(DEFAULT_CHARACTERS)
            paired, unmatched_a, unmatched_d, ambiguous = AudioMatcher().match(dlgs, audios, classifier)

            self.assertEqual(len(paired), 1)
            self.assertEqual(paired[0].character_id, "chocola")
            self.assertEqual(paired[0].confidence, 1.0)
            self.assertEqual(unmatched_a, [])
            self.assertEqual(unmatched_d, [])
            self.assertEqual(ambiguous, [])

            # Synthesize valid output WAV and test validator + metadata writer
            out_wav = out_dir / "vol0" / "chocola" / "audio" / "cho_0001.wav"
            self._create_mono_wav(out_wav)
            paired[0].output_wav = out_wav

            val = DatasetValidator(32000).validate_samples(paired, dry_run=False)
            self.assertEqual(val["invalid_audio_count"], 0)
            self.assertEqual(val["duplicate_audio_count"], 0)

            counts = DatasetBuilder(out_dir, "vol0", DEFAULT_CONFIG).write_metadata(paired, dry_run=False)
            self.assertEqual(counts["chocola"], 1)
            meta = (out_dir / "vol0" / "chocola" / "metadata.list").read_text(encoding="utf-8").strip()
            self.assertEqual(meta, "vol0/chocola/audio/cho_0001.wav|chocola|ja|こんにちは！")


if __name__ == "__main__":
    unittest.main()
