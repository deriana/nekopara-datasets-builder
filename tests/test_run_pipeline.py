import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import run_pipeline  # noqa: E402


class TestRunPipeline(unittest.TestCase):
    def test_stage1_skips_when_raw_assets_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "raw"
            (raw_dir / "voice").mkdir(parents=True)
            (raw_dir / "scn").mkdir(parents=True)
            (raw_dir / "voice" / "cho_0001.ogg").write_bytes(b"OggS")
            (raw_dir / "scn" / "scene001.scn").write_bytes(b"PSB")

            res = run_pipeline.run_stage1_extract(
                game_dir=raw_dir,
                raw_dump_dir=root / "_raw_dump",
                plugin_dll_src=root / "nonexistent.dll",
                timeout_sec=5,
                logger=run_pipeline.setup_logger(),
            )
            self.assertEqual(res, raw_dir)

    def test_stage1_creates_steam_appid_and_waits_past_exit_53(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_dir = root / "game"
            raw_dump = root / "raw_dump"
            plugin_src = root / "auto_dumper.dll"
            game_dir.mkdir(parents=True)
            (game_dir / "nekopara_vol0.exe").write_bytes(b"MZ")
            plugin_src.write_bytes(b"DLL")

            seen_appid_during_launch: list[str] = []
            poll_count = {"n": 0}

            class FakeProc:
                def poll(self):
                    poll_count["n"] += 1
                    if poll_count["n"] == 1:
                        # Simulate wrapper exiting immediately with 53 while child writes log & flag
                        (raw_dump / "auto_dumper.log").write_text("Dumping started\n", encoding="utf-8")
                        return 53
                    if poll_count["n"] >= 3:
                        (raw_dump / "DUMP_DONE.flag").write_text('{"status":"done"}', encoding="utf-8")
                    return 53

                def wait(self, timeout=None):
                    return 53

                def terminate(self):
                    pass

            def fake_popen(cmd, cwd=None, env=None):
                appid_file = Path(cwd) / "steam_appid.txt"
                self.assertTrue(appid_file.is_file())
                seen_appid_during_launch.append(appid_file.read_text(encoding="ascii").strip())
                return FakeProc()

            with mock.patch("run_pipeline.subprocess.Popen", side_effect=fake_popen), \
                 mock.patch("run_pipeline.is_process_running", return_value=True), \
                 mock.patch("run_pipeline.time.sleep", return_value=None):
                res = run_pipeline.run_stage1_extract(
                    game_dir=game_dir,
                    raw_dump_dir=raw_dump,
                    plugin_dll_src=plugin_src,
                    timeout_sec=30,
                    logger=run_pipeline.setup_logger(),
                    init_grace_sec=10.0,
                )

            self.assertEqual(res, raw_dump)
            self.assertEqual(seen_appid_during_launch, ["385800"])
            self.assertFalse((game_dir / "steam_appid.txt").exists())
            self.assertFalse((game_dir / "plugin" / "auto_dumper.dll").exists())

    def test_normalize_character_id_maps_unknown_to_others(self):
        self.assertEqual(run_pipeline.normalize_character_id("Maple"), "maple")
        self.assertEqual(run_pipeline.normalize_character_id("chocola"), "chocola")
        self.assertEqual(run_pipeline.normalize_character_id("unknown"), "others")
        self.assertEqual(run_pipeline.normalize_character_id("kashou"), "others")

    def test_end_to_end_stages_3_and_4_with_duration_filter(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg not available")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "raw"
            out_dir = root / "dataset_out"
            (raw_dir / "voice").mkdir(parents=True)
            (raw_dir / "scn").mkdir(parents=True)

            # Generate 3 real .ogg clips via ffmpeg:
            # 1) 0.5s (too short -> filtered)
            # 2) 2.5s (valid -> kept under chocola)
            # 3) 2.0s (valid -> kept under others)
            clips = [
                ("cho_short.ogg", "0.5"),
                ("cho_valid.ogg", "2.5"),
                ("npc_valid.ogg", "2.0"),
            ]
            for fname, dur in clips:
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error",
                        "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}",
                        "-c:a", "libvorbis", str(raw_dir / "voice" / fname),
                    ],
                    check=True,
                )

            script_json = raw_dir / "scn" / "scene001.json"
            script_json.write_text(
                json.dumps(
                    {
                        "scenes": [
                            {"name": "ショコラ", "voice": "cho_short.ogg", "text": "あっ！"},
                            {"name": "ショコラ", "voice": "cho_valid.ogg", "text": "[ruby text=\"ごしゅじん\"]御主人[ruby text=\"さま\"]様！\\nおはようございます%p;"},
                            {"name": "通行人", "voice": "npc_valid.ogg", "text": "こんにちは！"},
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            rc = run_pipeline.main(
                [
                    "--game-dir", str(raw_dir),
                    "--output-dir", str(out_dir),
                    "--no-interactive",
                    "--workers", "2",
                ]
            )
            self.assertEqual(rc, 0)

            summary_path = out_dir / "summary.json"
            self.assertTrue(summary_path.is_file())
            summary = json.loads(summary_path.read_text(encoding="utf-8"))

            self.assertEqual(summary["total_paired_candidates"], 3)
            self.assertEqual(summary["total_kept_samples"], 2)
            self.assertEqual(summary["filtered_by_duration_count"], 1)

            # Verify wavs/ and metadata.list for chocola & others
            cho_wav = out_dir / "chocola" / "wavs" / "cho_valid.wav"
            cho_short_wav = out_dir / "chocola" / "wavs" / "cho_short.wav"
            oth_wav = out_dir / "others" / "wavs" / "npc_valid.wav"
            self.assertTrue(cho_wav.is_file())
            self.assertFalse(cho_short_wav.exists())
            self.assertTrue(oth_wav.is_file())

            cho_meta = (out_dir / "chocola" / "metadata.list").read_text(encoding="utf-8")
            self.assertIn("chocola/wavs/cho_valid.wav|chocola|ja|御主人様！ おはようございます", cho_meta)

            oth_meta = (out_dir / "others" / "metadata.list").read_text(encoding="utf-8")
            self.assertIn("others/wavs/npc_valid.wav|others|ja|こんにちは！", oth_meta)


if __name__ == "__main__":
    unittest.main()
