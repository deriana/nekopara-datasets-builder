#!/usr/bin/env python3
"""Master Orchestrator for the Nekopara Local Asset -> GPT-SoVITS TTS Dataset Pipeline.

Integrates:
  Stage 1: Automated KiriKiri Z extraction via plugin/auto_dumper.dll (skipped if raw .ogg + .scn/.json already exist)
  Stage 2: Batch .scn -> .json decompilation via FreeMote PsbDecompile.exe into decompiled_json/
  Stage 3: Dialogue + voice discovery, KiriKiri/E-mote text cleaning, and character mapping
  Stage 4: FFmpeg conversion (Mono 32kHz PCM 16-bit WAV), duration filtering (1.5s - 12.0s),
           GPT-SoVITS output (<output-dir>/<character>/wavs/ + metadata.list), and summary.json
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from build_nekopara_dataset import (
    AudioConverter,
    AudioMatcher,
    AudioScanner,
    CharacterClassifier,
    ConfigManager,
    DatasetValidator,
    InputDirectoryScanner,
    JapaneseTextCleaner,
    KiriKiriParser,
    PairedSample,
    ProcessingError,
    ScriptDecompiler,
    atomic_write_json,
    atomic_write_text,
)

TARGET_CHARACTERS = ("maple", "chocola", "vanilla", "cinnamon", "azuki", "coconut")
DEFAULT_MIN_DURATION_SEC = 1.5
DEFAULT_MAX_DURATION_SEC = 12.0


def setup_logger() -> logging.Logger:
    logger = logging.getLogger("run_pipeline")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s: %(message)s", "%H:%M:%S"))
        logger.addHandler(handler)
    return logger


def prompt_path(label: str, default: str | None = None, must_exist: bool = False) -> Path:
    """Interactively prompts the user for a filesystem path."""
    while True:
        suffix = f" [{default}]" if default else ""
        raw = input(f"{label}{suffix}: ").strip().strip('"').strip("'")
        if not raw and default:
            raw = default
        if not raw:
            print("  Path tidak boleh kosong.")
            continue
        p = Path(raw).expanduser()
        if must_exist and not p.exists():
            print(f"  Path tidak ditemukan: {p}")
            continue
        return p


def resolve_psb_tool(cli_value: str | None) -> Path | None:
    """Resolves optional external PsbDecompile.exe; returns None to use pure-Python PSBParser."""
    if cli_value:
        return Path(cli_value).expanduser().resolve()
    return None


def has_raw_extracted_assets(directory: Path) -> bool:
    """Returns True if directory already contains both .ogg audio and .scn or .json scripts."""
    if not directory.is_dir():
        return False
    has_ogg = any(directory.rglob("*.ogg"))
    has_script = any(directory.rglob("*.scn")) or any(directory.rglob("*.json"))
    return has_ogg and has_script


def find_game_executable(game_dir: Path) -> Path:
    """Finds nekopara_vol0.exe (or fallback nekopara*.exe) inside game_dir."""
    preferred = game_dir / "nekopara_vol0.exe"
    if preferred.is_file():
        return preferred
    candidates = sorted(game_dir.glob("nekopara*.exe"))
    if candidates:
        return candidates[0]
    raise FileNotFoundError(
        f"Executable game (nekopara_vol0.exe / nekopara*.exe) tidak ditemukan di: {game_dir}"
    )


def count_files_by_ext(root: Path) -> tuple[int, int]:
    """Counts .ogg and .scn files currently written in `root`."""
    if not root.is_dir():
        return 0, 0
    ogg_cnt = 0
    scn_cnt = 0
    for _, _, filenames in os.walk(root):
        for fn in filenames:
            low = fn.lower()
            if low.endswith(".ogg"):
                ogg_cnt += 1
            elif low.endswith(".scn"):
                scn_cnt += 1
    return ogg_cnt, scn_cnt


def print_live_status(text: str) -> None:
    """Prints a single-line live progress update in the terminal (like SSE stream)."""
    padded = f"\r{text:<88}"
    sys.stdout.write(padded)
    sys.stdout.flush()


def clear_live_status() -> None:
    """Ends the current live status line cleanly before normal log output."""
    sys.stdout.write("\r" + " " * 90 + "\r")
    sys.stdout.flush()


def is_process_running(exe_name: str) -> bool:
    """Checks via Windows tasklist whether any process with `exe_name` is active."""
    if sys.platform != "win32":
        return False
    res = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/NH"],
        capture_output=True,
        text=True,
        check=False,
    )
    return exe_name.lower() in (res.stdout or "").lower()


def run_stage1_extract(
    game_dir: Path,
    raw_dump_dir: Path,
    plugin_dll_src: Path,
    timeout_sec: int,
    logger: logging.Logger,
    init_grace_sec: float = 10.0,
) -> Path:
    """Stage 1: Injects auto_dumper.dll, runs game with NEKO_DUMP_DIR, waits for DUMP_DONE.flag."""
    if has_raw_extracted_assets(game_dir):
        logger.info("Tahap 1 dilewati: %s sudah berisi aset mentah (.ogg + .scn/.json).", game_dir)
        return game_dir

    if has_raw_extracted_assets(raw_dump_dir):
        logger.info("Tahap 1 dilewati: %s sudah berisi aset mentah (.ogg + .scn/.json).", raw_dump_dir)
        return raw_dump_dir

    if not plugin_dll_src.is_file():
        raise FileNotFoundError(
            f"Plugin dumper belum tersedia di {plugin_dll_src}. "
            "Compile dulu dengan menjalankan plugin_src\\build_plugin.bat atau build_plugin.ps1."
        )

    game_exe = find_game_executable(game_dir)
    raw_dump_dir.mkdir(parents=True, exist_ok=True)
    flag_file = raw_dump_dir / "DUMP_DONE.flag"
    log_file = raw_dump_dir / "auto_dumper.log"
    if flag_file.exists():
        flag_file.unlink()

    target_plugin_dir = game_dir / "plugin"
    target_plugin_dir.mkdir(parents=True, exist_ok=True)
    target_dll = target_plugin_dir / "auto_dumper.dll"

    backup_dll: Path | None = None
    if target_dll.exists():
        backup_dll = target_plugin_dir / "auto_dumper.dll.bak"
        shutil.move(str(target_dll), str(backup_dll))

    logger.info("Menyalin %s -> %s", plugin_dll_src, target_dll)
    shutil.copy2(plugin_dll_src, target_dll)

    steam_appid_path = game_dir / "steam_appid.txt"
    created_steam_appid = False
    if not steam_appid_path.exists():
        steam_appid_path.write_text("385800\n", encoding="ascii")
        created_steam_appid = True
        logger.info("Membuat %s (385800) sementara.", steam_appid_path)

    env = os.environ.copy()
    env["NEKO_DUMP_DIR"] = str(raw_dump_dir.resolve())

    proc: subprocess.Popen[bytes] | None = None
    try:
        logger.info("Menjalankan %s (NEKO_DUMP_DIR=%s)...", game_exe.name, env["NEKO_DUMP_DIR"])
        proc = subprocess.Popen([str(game_exe)], cwd=str(game_dir), env=env)
        start_time = time.monotonic()
        deadline = start_time + timeout_sec
        logged_parent_exit = False
        warned_no_plugin = False
        log_offset = 0

        while time.monotonic() < deadline:
            if log_file.is_file():
                try:
                    content = log_file.read_text(encoding="utf-8", errors="replace")
                    if len(content) > log_offset:
                        clear_live_status()
                        for line in content[log_offset:].splitlines():
                            if line.strip():
                                logger.info("[auto_dumper] %s", line.strip())
                        log_offset = len(content)
                except OSError:
                    pass

            if flag_file.is_file():
                clear_live_status()
                logger.info("DUMP_DONE.flag terdeteksi di %s.", raw_dump_dir)
                break

            ret = proc.poll()
            if ret is not None and not logged_parent_exit:
                logged_parent_exit = True
                clear_live_status()
                logger.info(
                    "Proses induk %s keluar (exit code %s); menunggu child process & DUMP_DONE.flag...",
                    game_exe.name,
                    ret,
                )

            elapsed = time.monotonic() - start_time
            running = True if ret is None else is_process_running(game_exe.name)
            ogg_cnt, scn_cnt = count_files_by_ext(raw_dump_dir)
            plugin_state = "AKTIF" if log_file.is_file() else "MENUNGGU V2Link..."
            proc_state = "AKTIF" if running else "BERHENTI"
            mm, ss = divmod(int(elapsed), 60)
            print_live_status(
                f"[Tahap 1] {mm:02d}:{ss:02d} | {game_exe.name}: {proc_state} | Plugin: {plugin_state} | ogg: {ogg_cnt} | scn: {scn_cnt}"
            )

            if elapsed >= 20.0 and not log_file.is_file() and not warned_no_plugin:
                warned_no_plugin = True
                clear_live_status()
                logger.warning(
                    "Sudah >20 detik dan auto_dumper.log belum dibuat. "
                    "Kemungkinan KiriKiri Z tidak auto-load plugin/auto_dumper.dll dari folder plugin/."
                )

            if elapsed >= init_grace_sec and ret is not None and not running:
                if flag_file.is_file():
                    break
                clear_live_status()
                raise RuntimeError(
                    f"Tidak ada proses {game_exe.name} yang aktif setelah {elapsed:.1f}s "
                    f"sebelum DUMP_DONE.flag dibuat. Periksa {log_file} jika ada."
                )

            time.sleep(0.5)
        else:
            clear_live_status()
            raise TimeoutError(f"Ekstraksi melebihi batas waktu {timeout_sec} detik.")

        # Give game process a moment to exit cleanly via ExitProcess(0)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.terminate()
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
        if created_steam_appid and steam_appid_path.exists():
            try:
                steam_appid_path.unlink()
                logger.info("Membersihkan %s dari folder game.", steam_appid_path)
            except OSError as exc:
                logger.warning("Gagal menghapus %s: %s", steam_appid_path, exc)
        if target_dll.exists():
            try:
                target_dll.unlink()
                logger.info("Membersihkan %s dari folder game.", target_dll)
            except OSError as exc:
                logger.warning("Gagal menghapus %s: %s", target_dll, exc)
        if backup_dll and backup_dll.exists():
            shutil.move(str(backup_dll), str(target_dll))

    return raw_dump_dir


def run_stage2_decompile(
    raw_dir: Path,
    decompiled_dir: Path,
    psb_tool: Path | None,
    timeout_sec: int,
    logger: logging.Logger,
) -> tuple[list[Path], list[ProcessingError]]:
    """Stage 2: Batch-decompiles .scn files into decompiled_json/ using PsbDecompile.exe."""
    scanner = InputDirectoryScanner(raw_dir, logger)
    scan_res = scanner.scan()
    scn_files: list[Path] = scan_res["scn_files"]
    existing_json: list[Path] = scan_res["json_files"]

    decompiled_dir.mkdir(parents=True, exist_ok=True)
    errors: list[ProcessingError] = []
    json_files: list[Path] = list(existing_json)

    if scn_files:
        logger.info("Tahap 2: Mendekompilasi %d file .scn -> %s", len(scn_files), decompiled_dir)
        decompiler = ScriptDecompiler(
            psb_tool=psb_tool,
            tmp_dir=decompiled_dir,
            timeout_sec=timeout_sec,
            logger=logger,
        )
        new_jsons, decomp_errors = decompiler.decompile_batch(scn_files, dry_run=False)
        json_files.extend(new_jsons)
        errors.extend(decomp_errors)
    else:
        logger.info("Tahap 2: Tidak ada file .scn baru; menggunakan %d file .json yang ada.", len(json_files))

    # Deduplicate while preserving order
    unique_jsons = list(dict.fromkeys(p.resolve() for p in json_files))
    return unique_jsons, errors


def normalize_character_id(char_id: str) -> str:
    """Maps character IDs to the 6 main Nekopara characters or 'others'."""
    cid = char_id.strip().lower()
    return cid if cid in TARGET_CHARACTERS else "others"


def run_stage3_pair_and_clean(
    raw_dir: Path,
    json_files: list[Path],
    char_map: dict[str, dict[str, list[str]]],
    cfg: dict[str, Any],
    logger: logging.Logger,
    volume: str = "vol0",
) -> tuple[list[PairedSample], list[Any], list[Any], list[Any], list[ProcessingError]]:
    """Stage 3: Parses decompiled JSON, cleans Japanese text, and pairs dialogue with .ogg audio."""
    cleaner = JapaneseTextCleaner(flag_action_only=cfg["text"].get("flag_action_only_lines", True))
    parser = KiriKiriParser(cleaner=cleaner, volume=volume)
    classifier = CharacterClassifier(char_map)

    dialogues = []
    errors: list[ProcessingError] = []
    for jp in json_files:
        d_entries, d_errs = parser.parse_file(jp)
        dialogues.extend(d_entries)
        errors.extend(d_errs)

    scanner = InputDirectoryScanner(raw_dir, logger)
    audio_paths = scanner.scan()["audio_files"]
    audio_infos = AudioScanner().index(audio_paths, raw_dir)

    matcher = AudioMatcher(
        min_confidence=cfg["pairing"]["minimum_confidence"],
        allow_ambiguous=cfg["pairing"]["allow_ambiguous"],
    )
    paired, unmatched_audio, unmatched_dialogue, ambiguous = matcher.match(
        dialogues, audio_infos, classifier
    )

    for sample in paired:
        sample.character_id = normalize_character_id(sample.character_id)

    logger.info(
        "Tahap 3 selesai: %d dialog, %d audio, %d terpasang (%d ambigu).",
        len(dialogues),
        len(audio_infos),
        len(paired),
        len(ambiguous),
    )
    return paired, unmatched_audio, unmatched_dialogue, ambiguous, errors


def run_stage4_convert_and_export(
    paired_samples: list[PairedSample],
    output_dir: Path,
    min_duration: float,
    max_duration: float,
    workers: int,
    cfg: dict[str, Any],
    all_errors: list[ProcessingError],
    unmatched_audio: list[Any],
    unmatched_dialogue: list[Any],
    ambiguous: list[Any],
    logger: logging.Logger,
) -> dict[str, Any]:
    """Stage 4: Converts paired .ogg -> 32kHz Mono 16-bit WAV, filters duration, writes metadata.list & summary.json."""
    AudioConverter.check_ffmpeg()
    converter = AudioConverter(
        sample_rate=cfg["audio"]["sample_rate"],
        timeout_sec=cfg["audio"]["ffmpeg_timeout_sec"],
    )
    validator = DatasetValidator(expected_sample_rate=cfg["audio"]["sample_rate"])

    output_dir.mkdir(parents=True, exist_ok=True)
    kept_samples: list[PairedSample] = []
    filtered_out: list[dict[str, Any]] = []

    def process_sample(sample: PairedSample) -> tuple[PairedSample, bool, float, str]:
        dst_wav = output_dir / sample.character_id / "wavs" / f"{sample.audio.stem}.wav"
        ok, msg = converter.convert_one(sample.audio.path, dst_wav, force=True)
        if not ok:
            return sample, False, 0.0, msg
        valid, dur_sec, val_msg = validator.validate_wav(dst_wav)
        if not valid:
            dst_wav.unlink(missing_ok=True)
            return sample, False, 0.0, val_msg
        if dur_sec < min_duration or dur_sec > max_duration:
            dst_wav.unlink(missing_ok=True)
            return sample, False, dur_sec, f"duration_out_of_range ({dur_sec:.2f}s)"
        sample.output_wav = dst_wav
        sample.duration_sec = dur_sec
        sample.sha256 = validator.sha256_file(dst_wav)
        return sample, True, dur_sec, "ok"

    total_samples = len(paired_samples)
    logger.info("Tahap 4: Mengonversi %d klip audio via FFmpeg (workers=%d)...", total_samples, workers)
    done_cnt = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for sample, kept, dur_sec, status in pool.map(process_sample, paired_samples):
            done_cnt += 1
            if kept:
                kept_samples.append(sample)
            elif status.startswith("duration_out_of_range"):
                filtered_out.append(
                    {
                        "audio": sample.audio.relative_path,
                        "character": sample.character_id,
                        "duration_sec": round(dur_sec, 3),
                        "reason": status,
                    }
                )
            else:
                all_errors.append(
                    ProcessingError(stage="convert", source=sample.audio.relative_path, message=status)
                )
            pct = (done_cnt * 100 // total_samples) if total_samples else 100
            print_live_status(
                f"[Tahap 4] {pct:3d}% ({done_cnt}/{total_samples}) | saved: {len(kept_samples)} | filtered: {len(filtered_out)}"
            )
    clear_live_status()

    # Write <output-dir>/<character>/metadata.list
    by_char: dict[str, list[str]] = {}
    lang = cfg["text"]["language"]
    for s in kept_samples:
        assert s.output_wav is not None
        rel_wav = str(s.output_wav.relative_to(output_dir)).replace("\\", "/")
        by_char.setdefault(s.character_id, []).append(f"{rel_wav}|{s.character_id}|{lang}|{s.dialogue.text}")

    speaker_stats: dict[str, dict[str, Any]] = {}
    for char_id, lines in sorted(by_char.items()):
        meta_path = output_dir / char_id / "metadata.list"
        atomic_write_text(meta_path, "\n".join(lines) + "\n")
        char_durs = [s.duration_sec for s in kept_samples if s.character_id == char_id]
        speaker_stats[char_id] = {
            "count": len(lines),
            "total_duration_sec": round(sum(char_durs), 3),
            "avg_duration_sec": round(sum(char_durs) / len(char_durs), 3) if char_durs else 0.0,
            "wavs_dir": str((output_dir / char_id / "wavs").resolve()),
            "metadata_list": str(meta_path.resolve()),
        }

    total_dur = sum(s.duration_sec for s in kept_samples)
    summary = {
        "total_paired_candidates": len(paired_samples),
        "total_kept_samples": len(kept_samples),
        "filtered_by_duration_count": len(filtered_out),
        "duration_range_sec": [min_duration, max_duration],
        "total_duration_sec": round(total_dur, 3),
        "speaker_distribution": speaker_stats,
        "unmatched_audio_count": len(unmatched_audio),
        "unmatched_dialogue_count": len(unmatched_dialogue),
        "ambiguous_pairs_count": len(ambiguous),
        "processing_errors_count": len(all_errors),
        "filtered_out_samples": filtered_out,
        "processing_errors": [
            {"stage": e.stage, "source": e.source, "message": e.message} for e in all_errors
        ],
    }
    atomic_write_json(output_dir / "summary.json", summary)
    logger.info(
        "Tahap 4 selesai: %d klip disimpan, %d disaring durasi. Ringkasan: %s",
        len(kept_samples),
        len(filtered_out),
        output_dir / "summary.json",
    )
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Nekopara Local Asset -> GPT-SoVITS Dataset Pipeline Orchestrator"
    )
    p.add_argument("--game-dir", help="Folder instalasi game (berisi nekopara_vol0.exe) atau folder raw dump.")
    p.add_argument("--output-dir", help="Folder output dataset GPT-SoVITS.")
    p.add_argument("--psb-tool", help="Opsional: Path ke PsbDecompile.exe (default: parser PSB Python murni).")
    p.add_argument("--raw-dir", help="Folder kerja sementara untuk raw dump (.ogg + .scn).")
    p.add_argument("--min-duration", type=float, default=DEFAULT_MIN_DURATION_SEC, help="Durasi minimum klip (detik).")
    p.add_argument("--max-duration", type=float, default=DEFAULT_MAX_DURATION_SEC, help="Durasi maksimum klip (detik).")
    p.add_argument("--workers", type=int, default=4, help="Jumlah thread FFmpeg paralel.")
    p.add_argument("--dump-timeout", type=int, default=600, help="Timeout tahap ekstraksi game (detik).")
    p.add_argument("--no-interactive", action="store_true", help="Jangan tampilkan prompt interaktif.")
    return p


def main(argv: list[str] | None = None) -> int:
    logger = setup_logger()
    args = build_arg_parser().parse_args(argv)
    script_dir = Path(__file__).resolve().parent
    interactive = not args.no_interactive

    if args.game_dir:
        game_dir = Path(args.game_dir).expanduser().resolve()
    elif interactive:
        game_dir = prompt_path("Path folder game atau folder raw dump", must_exist=True).resolve()
    else:
        logger.error("--game-dir wajib diisi saat menggunakan --no-interactive.")
        return 2

    if args.output_dir:
        output_dir = Path(args.output_dir).expanduser().resolve()
    elif interactive:
        output_dir = prompt_path(
            "Path folder output dataset",
            default=str(script_dir / "output_dataset"),
            must_exist=False,
        ).resolve()
    else:
        logger.error("--output-dir wajib diisi saat menggunakan --no-interactive.")
        return 2

    psb_tool = resolve_psb_tool(args.psb_tool)
    raw_dump_dir = (
        Path(args.raw_dir).expanduser().resolve()
        if args.raw_dir
        else (output_dir / "_raw_dump")
    )
    decompiled_dir = output_dir / "decompiled_json"

    cfg_path = script_dir / "config.example.json"
    char_path = script_dir / "characters.example.json"
    cfg = ConfigManager.load_config(cfg_path if cfg_path.is_file() else None)
    char_map = ConfigManager.load_characters(char_path if char_path.is_file() else None)

    plugin_dll = script_dir / "plugin" / "auto_dumper.dll"

    # Stage 1
    active_raw_dir = run_stage1_extract(
        game_dir=game_dir,
        raw_dump_dir=raw_dump_dir,
        plugin_dll_src=plugin_dll,
        timeout_sec=args.dump_timeout,
        logger=logger,
    )

    # Stage 2
    json_files, decomp_errors = run_stage2_decompile(
        raw_dir=active_raw_dir,
        decompiled_dir=decompiled_dir,
        psb_tool=psb_tool,
        timeout_sec=cfg["decompiler"]["timeout_sec"],
        logger=logger,
    )
    if not json_files:
        logger.error("Tidak ada file JSON hasil dekompilasi yang ditemukan. Proses dihentikan.")
        return 1

    # Stage 3
    paired, unmatched_audio, unmatched_dialogue, ambiguous, parse_errors = run_stage3_pair_and_clean(
        raw_dir=active_raw_dir,
        json_files=json_files,
        char_map=char_map,
        cfg=cfg,
        logger=logger,
    )

    # Stage 4
    all_errors = decomp_errors + parse_errors
    run_stage4_convert_and_export(
        paired_samples=paired,
        output_dir=output_dir,
        min_duration=args.min_duration,
        max_duration=args.max_duration,
        workers=args.workers,
        cfg=cfg,
        all_errors=all_errors,
        unmatched_audio=unmatched_audio,
        unmatched_dialogue=unmatched_dialogue,
        ambiguous=ambiguous,
        logger=logger,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
