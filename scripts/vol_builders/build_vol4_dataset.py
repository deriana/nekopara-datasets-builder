import json
import pathlib
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

BUILDER_DIR = pathlib.Path(__file__).resolve().parents[2]  # root repo (psb_parser.py)
sys.path.insert(0, str(BUILDER_DIR))
import psb_parser  # noqa: E402

RAW_DIR = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol4\_raw_dump")
VOICE_DIR = RAW_DIR / "voice"
SCN_DIR = RAW_DIR / "scn"
PARSED_JSON = RAW_DIR / "parsed_dialogues.json"
OUT_ROOT = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol4\gpt_sovits")

CHAR_MAP = {
    "ショコラ": "chocola",
    "バニラ": "vanilla",
    "時雨": "shigure",
    "ココナツ": "coconut",
    "メイプル": "maple",
    "シナモン": "cinnamon",
    "アズキ": "azuki",
    "水無月嘉祥": "kashou",
    "嘉祥": "kashou",
    "フレーズ": "fraise",
}


def format_hms(seconds: float) -> str:
    sec = max(0, int(seconds))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def print_live_progress(stage: str, done: int, total: int, start_ts: float, extra: str = "") -> None:
    pct = (done / total * 100.0) if total else 100.0
    elapsed = time.monotonic() - start_ts
    rate = (done / elapsed) if elapsed > 0 and done > 0 else 0.0
    eta = ((total - done) / rate) if rate > 0 else 0.0
    bar_w = 20
    filled = int(bar_w * done / total) if total else bar_w
    bar = "#" * filled + "-" * (bar_w - filled)
    eta_str = format_hms(eta) if done > 0 else "--:--"
    line = (
        f"\r[{stage}] [{bar}] {done}/{total} ({pct:5.1f}%) | "
        f"{rate:5.1f}/s | Elapsed {format_hms(elapsed)} | ETA {eta_str}"
    )
    if extra:
        line += f" | {extra}"
    sys.stdout.write(f"{line:<115}"[:115])
    sys.stdout.flush()


def end_live_progress() -> None:
    sys.stdout.write("\n")
    sys.stdout.flush()


def clean_krkr_text(raw_txt: str) -> str:
    return re.sub(r"%[a-zA-Z0-9_;-]+|\\n|\r|\n", "", raw_txt).strip()


def extract_jp_text(lang_block: object) -> str:
    if isinstance(lang_block, list) and lang_block:
        first = lang_block[0]
        if isinstance(first, list) and len(first) >= 2 and isinstance(first[1], str):
            return clean_krkr_text(first[1])
    return ""


def extract_voice_ids(items: list) -> list[str]:
    voice_ids: list[str] = []
    for item in items:
        if isinstance(item, list):
            for sub in item:
                if isinstance(sub, dict):
                    v = sub.get("voice\x00", sub.get("voice"))
                    if isinstance(v, str) and v.strip():
                        voice_ids.append(v.strip())
        elif isinstance(item, dict):
            v = item.get("voice\x00", item.get("voice"))
            if isinstance(v, str) and v.strip():
                voice_ids.append(v.strip())
    return voice_ids


def parse_scn_files() -> list[dict]:
    if PARSED_JSON.exists():
        data = json.loads(PARSED_JSON.read_text(encoding="utf-8"))
        if data:
            print(f"[1/3] Loaded {len(data)} dialogue rows from {PARSED_JSON.name}")
            return data

    scn_files = sorted(SCN_DIR.rglob("*.scn"))
    if not scn_files:
        raise FileNotFoundError(f"Tidak ada file .scn ditemukan di {SCN_DIR}")

    print(f"[1/3] Parsing {len(scn_files)} .scn files...")
    rows: list[dict] = []
    for scn_path in scn_files:
        try:
            root = psb_parser.PSBParser(scn_path.read_bytes()).parse()
        except Exception as exc:
            print(f"  [WARN] Gagal parse {scn_path.name}: {exc}")
            continue

        scenes = root.get("scenes\x00", root.get("scenes", [])) if isinstance(root, dict) else []
        for scene in scenes:
            texts = scene.get("texts\x00", scene.get("texts")) if isinstance(scene, dict) else None
            if not isinstance(texts, list):
                continue

            for entry in texts:
                if not isinstance(entry, list) or len(entry) < 3:
                    continue

                speaker_jp = entry[0] if isinstance(entry[0], str) else ""
                # Vol. 4 layout: entry[1]=lang_block, entry[2]=voice_list; fallback to Vol.0-2 layout
                text_jp = extract_jp_text(entry[1])
                if text_jp:
                    voice_ids = extract_voice_ids(entry[2:])
                else:
                    text_jp = extract_jp_text(entry[2])
                    voice_ids = extract_voice_ids(entry[3:])

                if not voice_ids or not text_jp:
                    continue

                is_multi = len(set(voice_ids)) > 1
                for vid in dict.fromkeys(voice_ids):
                    rows.append({
                        "scn_file": scn_path.name,
                        "voice_id": vid,
                        "speaker_jp": speaker_jp,
                        "text_jp": text_jp,
                        "is_multi_voice": is_multi,
                    })

    PARSED_JSON.parent.mkdir(parents=True, exist_ok=True)
    PARSED_JSON.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  -> Saved {len(rows)} rows to {PARSED_JSON}")
    return rows


def probe_ogg_duration(ogg_path: pathlib.Path) -> float:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(ogg_path),
    ]
    try:
        out = subprocess.check_output(cmd, text=True).strip()
        return round(float(out), 3) if out else 0.0
    except Exception:
        return 0.0


def convert_to_wav(task: tuple[pathlib.Path, pathlib.Path]) -> bool:
    src, dst = task
    if dst.exists() and dst.stat().st_size > 44:
        return True
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(src), "-ac", "1", "-ar", "32000", "-c:a", "pcm_s16le",
        str(dst),
    ]
    return subprocess.run(cmd).returncode == 0


def main():
    if not VOICE_DIR.exists() or not SCN_DIR.exists():
        raise FileNotFoundError(f"Pastikan folder {VOICE_DIR} dan {SCN_DIR} sudah ada!")

    all_rows = parse_scn_files()
    uniq: dict[str, dict] = {}
    for row in all_rows:
        if row["voice_id"] not in uniq:
            uniq[row["voice_id"]] = row
    solo_rows = [r for r in uniq.values() if not r.get("is_multi_voice") and r.get("text_jp")]

    ogg_lookup = {p.stem.lower(): p for p in VOICE_DIR.rglob("*.ogg")}
    print(f"  -> Unique solo dialogues: {len(solo_rows)} | Total OGG files: {len(ogg_lookup)}")

    candidates: list[tuple[dict, pathlib.Path]] = []
    missing_audio = 0
    for row in solo_rows:
        ogg_path = ogg_lookup.get(row["voice_id"].lower())
        if ogg_path:
            candidates.append((row, ogg_path))
        else:
            missing_audio += 1

    print(f"[2/3] Probing duration for {len(candidates)} matched audio files (missing={missing_audio})...")
    t_probe = time.monotonic()
    durations: dict[str, float] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        fut_map = {pool.submit(probe_ogg_duration, p): r["voice_id"] for r, p in candidates}
        for idx, fut in enumerate(as_completed(fut_map), 1):
            durations[fut_map[fut]] = fut.result()
            if idx % 50 == 0 or idx == len(candidates):
                print_live_progress("2/3 Probe", idx, len(candidates), t_probe)
    end_live_progress()

    matched, review = [], []
    for row, ogg_path in candidates:
        dur = durations.get(row["voice_id"], 0.0)
        speaker_en = CHAR_MAP.get(row["speaker_jp"], row["voice_id"].split("_")[0].lower())
        entry = {
            "voice_id": row["voice_id"],
            "ogg_file": ogg_path.name,
            "speaker_jp": row["speaker_jp"],
            "speaker_en": speaker_en,
            "text_jp": row["text_jp"],
            "similarity": 1.0,
            "duration": dur,
        }
        if 1.0 <= dur <= 20.0:
            matched.append(entry)
        else:
            review.append(entry)

    print(f"  -> Valid matched (1.0s-20.0s): {len(matched)} | Skipped/review: {len(review)}")
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    (OUT_ROOT / "matched_report.json").write_text(json.dumps(matched, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_ROOT / "needs_review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")

    ffmpeg_tasks = []
    char_lists: dict[str, list[str]] = {}
    all_list: list[str] = []

    for item in matched:
        char_id = item["speaker_en"]
        src_ogg = ogg_lookup[item["voice_id"].lower()]
        dst_wav = OUT_ROOT / char_id / "wavs" / f"{item['voice_id']}.wav"
        ffmpeg_tasks.append((src_ogg, dst_wav))

        line = f"{dst_wav}|{char_id}|JA|{item['text_jp']}"
        char_lists.setdefault(char_id, []).append(line)
        all_list.append(line)

    print(f"[3/3] Converting {len(ffmpeg_tasks)} files to 32kHz 16-bit mono WAV...")
    t_conv = time.monotonic()
    ok = 0
    total_conv = len(ffmpeg_tasks)
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(convert_to_wav, task) for task in ffmpeg_tasks]
        for done_cnt, fut in enumerate(as_completed(futures), 1):
            if fut.result():
                ok += 1
            if done_cnt % 25 == 0 or done_cnt == total_conv:
                print_live_progress("3/3 WAV", done_cnt, total_conv, t_conv, f"ok={ok}")
    end_live_progress()

    for char_id, lines in char_lists.items():
        list_path = OUT_ROOT / char_id / "metadata.list"
        list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  -> {char_id}: {len(lines)} samples | {list_path}")

    (OUT_ROOT / "all_characters.list").write_text("\n".join(all_list) + "\n", encoding="utf-8")
    print(f"\nSelesai! {ok}/{len(ffmpeg_tasks)} WAV Vol. 4 tersimpan di {OUT_ROOT}")


if __name__ == "__main__":
    main()
