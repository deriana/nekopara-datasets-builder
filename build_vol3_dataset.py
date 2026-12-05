import difflib
import json
import pathlib
import re
import struct
import subprocess
import sys
import time
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
from faster_whisper import WhisperModel
from scipy.optimize import linear_sum_assignment

RAW_DIR = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol3\_raw_dump")
SCN_DIRS = [RAW_DIR / "scn", RAW_DIR / "update"]
VOICE_DIRS = [RAW_DIR / "voice", RAW_DIR / "update"]
PARSED_JSON = RAW_DIR / "parsed_dialogues.json"
ASR_CACHE = RAW_DIR / "asr_cache.json"
OUT_ROOT = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol3\gpt_sovits")

# Gunakan "small" agar ~3x lebih cepat di CPU (tetap akurat karena dicocokkan ke teks CatScene resmi)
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

VOICE_PREFIX_MAP = {
    "a": "chocola",
    "b": "vanilla",
    "c": "maple",
    "d": "cinnamon",
    "e": "azuki",
    "f": "coconut",
    "g": "shigure",
}


def norm_jp(text: str) -> str:
    text = re.sub(r"[「」『』（）\(\)\[\]…・、。！？!?\s 〜～ー－―—♪♡★☆]", "", text)
    return text.strip()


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


def clean_cst_text(text: str) -> str:
    text = text.replace("\\@", "").replace("\\n", "").replace("\r", "").replace("\n", "")
    text = re.sub(r"\\[a-zA-Z]+", "", text)
    return text.strip()


def parse_cst_files() -> list[dict]:
    if PARSED_JSON.exists():
        data = json.loads(PARSED_JSON.read_text(encoding="utf-8"))
        if data:
            print(f"[1/4] Loaded {len(data)} dialogue rows from {PARSED_JSON.name}")
            return data

    cst_files: list[pathlib.Path] = []
    for d in SCN_DIRS:
        if not d.exists():
            continue
        for p in sorted(d.rglob("*")):
            if p.is_file():
                try:
                    if p.read_bytes()[:8] == b"CatScene":
                        cst_files.append(p)
                except OSError:
                    pass

    if not cst_files:
        raise FileNotFoundError(f"Tidak ada file CatScene ditemukan di {SCN_DIRS}")

    print(f"[1/4] Parsing {len(cst_files)} CatScene files...")
    rows: list[dict] = []
    for cst_path in cst_files:
        raw = cst_path.read_bytes()
        comp_sz, _uncomp_sz = struct.unpack_from("<II", raw, 8)
        try:
            body = zlib.decompress(raw[16 : 16 + comp_sz]) if comp_sz else raw[16:]
        except zlib.error as exc:
            print(f"  [WARN] Gagal decompress {cst_path.name}: {exc}")
            continue

        if len(body) < 16:
            continue
        str_off = 16 + struct.unpack_from("<IIII", body, 0)[3]
        strings = [s.decode("cp932", "replace") for s in body[str_off:].split(b"\x00") if s]

        pending_voices: list[str] = []
        current_speaker = ""
        text_parts: list[str] = []

        def flush_dialogue() -> None:
            nonlocal pending_voices, current_speaker, text_parts
            if pending_voices and text_parts:
                full_text = clean_cst_text("".join(text_parts))
                if full_text:
                    is_multi = len(set(pending_voices)) > 1
                    for vid in dict.fromkeys(pending_voices):
                        rows.append({
                            "scn_file": cst_path.name,
                            "voice_id": vid,
                            "speaker_jp": current_speaker,
                            "text_jp": full_text,
                            "is_multi_voice": is_multi,
                        })
            pending_voices = []
            current_speaker = ""
            text_parts = []

        for s in strings:
            if s.startswith("\x010pcm "):
                if text_parts:
                    flush_dialogue()
                vid = s[6:].strip().split()[0]
                if vid:
                    pending_voices.append(vid)
            elif s.startswith("\x01!"):
                current_speaker = s[2:].strip()
            elif s.startswith("\x01 "):
                text_parts.append(s[2:])
            elif s == "\x01\x02":
                flush_dialogue()
            elif s.startswith("\x010") and text_parts:
                flush_dialogue()

        flush_dialogue()

    PARSED_JSON.parent.mkdir(parents=True, exist_ok=True)
    PARSED_JSON.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  -> Saved {len(rows)} rows to {PARSED_JSON}")
    return rows


def collect_ogg_files() -> list[pathlib.Path]:
    found: dict[str, pathlib.Path] = {}
    for d in VOICE_DIRS:
        if not d.exists():
            continue
        for p in sorted(d.rglob("*")):
            if not p.is_file():
                continue
            try:
                with open(p, "rb") as f:
                    if f.read(4) == b"OggS":
                        found[p.name] = p
            except OSError:
                pass
    return [found[k] for k in sorted(found)]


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

    print(f"[2/4] Loading Faster-Whisper ({WHISPER_MODEL}) for {len(missing)}/{len(ogg_files)} files...")
    t_load = time.monotonic()
    model = WhisperModel(WHISPER_MODEL, device="auto", compute_type="int8")
    print(f"  -> Model loaded in {time.monotonic() - t_load:.1f}s. Transcribing...")

    t_start = time.monotonic()
    for idx, p in enumerate(missing, 1):
        try:
            audio = decode_ogg_16k_mono(p)
        except subprocess.CalledProcessError:
            cached[p.name] = {"asr_text": "", "norm": "", "duration": 0.0}
            print_live_progress("2/4 ASR", idx, len(missing), t_start, f"skip(err) {p.name[:14]}")
            continue

        dur = round(len(audio) / 16000.0, 3)
        if dur < 0.2:
            cached[p.name] = {"asr_text": "", "norm": "", "duration": dur}
            print_live_progress("2/4 ASR", idx, len(missing), t_start, f"skip({dur:.2f}s) {p.name[:14]}")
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
        print_live_progress("2/4 ASR", idx, len(missing), t_start, f"{p.name[:12]} ({dur:.1f}s) {snippet}")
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


def resolve_speaker(row: dict) -> str:
    sp = row.get("speaker_jp", "")
    if sp in CHAR_MAP:
        return CHAR_MAP[sp]
    prefix = row["voice_id"].split("_")[0].lower()
    return VOICE_PREFIX_MAP.get(prefix, prefix or "unknown")


def main():
    if not any(d.exists() for d in VOICE_DIRS) or not any(d.exists() for d in SCN_DIRS):
        raise FileNotFoundError(f"Pastikan folder {RAW_DIR}\\voice dan {RAW_DIR}\\scn sudah ada!")

    all_rows = parse_cst_files()
    uniq: dict[str, dict] = {}
    for row in all_rows:
        if row["voice_id"] not in uniq:
            uniq[row["voice_id"]] = row
    solo_rows = [r for r in uniq.values() if not r.get("is_multi_voice") and r.get("text_jp")]

    ogg_files = collect_ogg_files()
    print(f"  -> Unique solo dialogues: {len(solo_rows)} | Total OggS files: {len(ogg_files)}")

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
        speaker_en = resolve_speaker(row)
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
    print(f"\nSelesai! {ok}/{len(ffmpeg_tasks)} WAV Vol. 3 tersimpan di {OUT_ROOT}")


if __name__ == "__main__":
    main()
