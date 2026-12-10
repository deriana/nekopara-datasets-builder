import difflib
import json
import pathlib
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
from faster_whisper import WhisperModel
from scipy.optimize import linear_sum_assignment

BUILDER_DIR = pathlib.Path(__file__).resolve().parents[2]  # root repo (psb_parser.py)
sys.path.insert(0, str(BUILDER_DIR))
import psb_parser  # noqa: E402

RAW_DIR = pathlib.Path(r"D:\dekstop-pet-ai\dataset\extra\_raw_dump")
VOICE_DIR = RAW_DIR / "voice"
SCN_DIR = RAW_DIR / "scn"
PARSED_JSON = RAW_DIR / "parsed_dialogues.json"
ASR_CACHE = RAW_DIR / "asr_cache.json"
OUT_ROOT = pathlib.Path(r"D:\dekstop-pet-ai\dataset\extra\gpt_sovits")

# Gunakan "small" agar ~3x lebih cepat di CPU (tetap akurat karena dicocokkan ke teks .scn resmi)
WHISPER_MODEL = "small"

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
}


def norm_jp(text: str) -> str:
    text = re.sub(r"[「」『』（）\(\)\[\]…・、。！？!?\s 〜～ー－―—♪♡★☆]", "", text)
    return text.strip()


def parse_scn_files() -> list[dict]:
    if PARSED_JSON.exists():
        data = json.loads(PARSED_JSON.read_text(encoding="utf-8"))
        if data:
            print(f"[1/4] Loaded {len(data)} dialogue rows from {PARSED_JSON.name}")
            return data

    scn_files = sorted(SCN_DIR.rglob("*.scn"))
    if not scn_files:
        raise FileNotFoundError(f"Tidak ada file .scn ditemukan di {SCN_DIR}")

    print(f"[1/4] Parsing {len(scn_files)} .scn files...")
    rows: list[dict] = []
    for scn_path in scn_files:
        try:
            reader = psb_parser.PSBParser(scn_path.read_bytes())
            root = reader.parse()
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
                lang_block = entry[2] if isinstance(entry[2], list) else []
                text_jp = ""
                if lang_block and isinstance(lang_block[0], list) and len(lang_block[0]) >= 2:
                    raw_txt = lang_block[0][1]
                    if isinstance(raw_txt, str):
                        text_jp = re.sub(r"%[a-zA-Z0-9_]+;|\\n|\r|\n", "", raw_txt).strip()

                voice_ids: list[str] = []
                for item in entry[3:]:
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
        f"{rate:4.2f}/s | Elapsed {format_hms(elapsed)} | ETA {eta_str}"
    )
    if extra:
        line += f" | {extra}"
    sys.stdout.write(f"{line:<115}"[:115])
    sys.stdout.flush()


def end_live_progress() -> None:
    sys.stdout.write("\n")
    sys.stdout.flush()


def decode_ogg_16k_mono(ogg_path: pathlib.Path) -> np.ndarray:
    cmd = [
        "ffmpeg", "-v", "error",
        "-i", str(ogg_path),
        "-f", "f32le", "-ac", "1", "-ar", "16000",
        "pipe:1",
    ]
    raw_pcm = subprocess.check_output(cmd)
    return np.frombuffer(raw_pcm, dtype=np.float32)


def transcribe_all_oggs(ogg_files: list[pathlib.Path]) -> dict[str, dict]:
    cached: dict[str, dict] = {}
    if ASR_CACHE.exists():
        cached = json.loads(ASR_CACHE.read_text(encoding="utf-8"))

    missing = [p for p in ogg_files if p.name not in cached]
    if not missing:
        print(f"[2/4] Loaded {len(cached)} cached ASR transcripts from {ASR_CACHE.name}")
        return cached

    print(f"[2/4] Loading Faster-Whisper ({WHISPER_MODEL}) for {len(missing)}/{len(ogg_files)} files (first run may download model)...")
    t_load = time.monotonic()
    model = WhisperModel(WHISPER_MODEL, device="auto", compute_type="int8")
    print(f"  -> Model loaded in {time.monotonic() - t_load:.1f}s. Transcribing...")

    t_start = time.monotonic()
    for idx, p in enumerate(missing, 1):
        snippet = ""
        try:
            audio = decode_ogg_16k_mono(p)
        except subprocess.CalledProcessError:
            cached[p.name] = {"asr_text": "", "norm": "", "duration": 0.0}
            print_live_progress("2/4 ASR", idx, len(missing), t_start, f"skip(err) {p.name[:12]}")
            continue

        dur = round(len(audio) / 16000.0, 3)
        if dur < 0.2:
            cached[p.name] = {"asr_text": "", "norm": "", "duration": dur}
            print_live_progress("2/4 ASR", idx, len(missing), t_start, f"skip({dur:.2f}s) {p.name[:12]}")
            continue

        segments, _ = model.transcribe(
            audio,
            language="ja",
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        text = "".join(seg.text for seg in segments).strip()
        cached[p.name] = {
            "asr_text": text,
            "norm": norm_jp(text),
            "duration": dur,
        }
        snippet = text[:16] + ("..." if len(text) > 16 else "")
        print_live_progress("2/4 ASR", idx, len(missing), t_start, f"{p.name[:10]} ({dur:.1f}s) {snippet}")
        if idx % 50 == 0 or idx == len(missing):
            ASR_CACHE.write_text(json.dumps(cached, ensure_ascii=False, indent=2), encoding="utf-8")

    end_live_progress()
    ASR_CACHE.write_text(json.dumps(cached, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  -> ASR selesai: {len(missing)} file diproses dalam {format_hms(time.monotonic() - t_start)}")
    return cached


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

    ogg_files = sorted(VOICE_DIR.rglob("*.ogg"))
    print(f"  -> Unique solo dialogues: {len(solo_rows)} | Total OGG files: {len(ogg_files)}")

    asr_map = transcribe_all_oggs(ogg_files)
    ogg_lookup = {p.name: p for p in ogg_files}
    ogg_names = [p.name for p in ogg_files if p.name in asr_map]
    ogg_norms = [asr_map[n]["norm"] for n in ogg_names]
    scn_norms = [norm_jp(r["text_jp"]) for r in solo_rows]

    print("[3/4] Computing 1-to-1 similarity matrix...")
    t_mat = time.monotonic()
    score_mat = np.zeros((len(solo_rows), len(ogg_names)), dtype=np.float32)
    total_rows = len(scn_norms)
    for i, s_norm in enumerate(scn_norms):
        if i % 50 == 0 or i + 1 == total_rows:
            print_live_progress("3/4 Match", i + 1, total_rows, t_mat)
        if not s_norm:
            continue
        for j, o_norm in enumerate(ogg_norms):
            if not o_norm:
                continue
            if abs(len(s_norm) - len(o_norm)) > max(8, int(max(len(s_norm), len(o_norm)) * 0.6)):
                continue
            score_mat[i, j] = difflib.SequenceMatcher(None, s_norm, o_norm).ratio()
    end_live_progress()

    row_ind, col_ind = linear_sum_assignment(-score_mat)

    matched, review = [], []
    for r_idx, c_idx in zip(row_ind, col_ind):
        sim = float(score_mat[r_idx, c_idx])
        row = solo_rows[r_idx]
        ogg_name = ogg_names[c_idx]
        dur = asr_map[ogg_name]["duration"]
        speaker_en = CHAR_MAP.get(row["speaker_jp"], row["voice_id"].split("_")[0].lower())
        entry = {
            "voice_id": row["voice_id"],
            "ogg_file": ogg_name,
            "speaker_jp": row["speaker_jp"],
            "speaker_en": speaker_en,
            "text_jp": row["text_jp"],
            "asr_text": asr_map[ogg_name]["asr_text"],
            "similarity": round(sim, 4),
            "duration": dur,
        }
        if sim >= 0.55 and 1.0 <= dur <= 20.0:
            matched.append(entry)
        else:
            review.append(entry)

    print(f"  -> High-confidence matched: {len(matched)} | Skipped/review: {len(review)}")
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    (OUT_ROOT / "matched_report.json").write_text(json.dumps(matched, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_ROOT / "needs_review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")

    ffmpeg_tasks = []
    char_lists: dict[str, list[str]] = {}
    all_list: list[str] = []

    for item in matched:
        char_id = item["speaker_en"]
        src_ogg = ogg_lookup[item["ogg_file"]]
        dst_wav = OUT_ROOT / char_id / "wavs" / f"{item['voice_id']}.wav"
        ffmpeg_tasks.append((src_ogg, dst_wav))

        line = f"{dst_wav}|{char_id}|JA|{item['text_jp']}"
        char_lists.setdefault(char_id, []).append(line)
        all_list.append(line)

    print(f"[4/4] Converting {len(ffmpeg_tasks)} files to 32kHz 16-bit mono WAV...")
    t_conv = time.monotonic()
    ok = 0
    total_conv = len(ffmpeg_tasks)
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(convert_to_wav, task) for task in ffmpeg_tasks]
        for done_cnt, fut in enumerate(as_completed(futures), 1):
            if fut.result():
                ok += 1
            if done_cnt % 25 == 0 or done_cnt == total_conv:
                print_live_progress("4/4 WAV", done_cnt, total_conv, t_conv, f"ok={ok}")
    end_live_progress()

    for char_id, lines in char_lists.items():
        list_path = OUT_ROOT / char_id / "metadata.list"
        list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  -> {char_id}: {len(lines)} samples | {list_path}")

    (OUT_ROOT / "all_characters.list").write_text("\n".join(all_list) + "\n", encoding="utf-8")
    print(f"\nSelesai! {ok}/{len(ffmpeg_tasks)} WAV Extra tersimpan di {OUT_ROOT}")


if __name__ == "__main__":
    main()