"""Audit audio Vol. 3: ogg mana yang cocok, perlu review, atau TIDAK terpasang ke naskah sama sekali.

Builder lama (scripts/vol_builders/build_vol3_dataset.py) mencocokkan ogg ke baris naskah dengan
Whisper small + Hungarian 1-ke-1. Akibatnya:
- ogg tanpa pasangan (lebih banyak ogg daripada baris bersuara) dibuang diam-diam, tidak tercatat;
- Whisper dijalankan dengan vad_filter=True: nyanyian / musik bisa terpotong -> asr_text kosong;
- kecocokan < 0,55 atau durasi di luar 1–20 s masuk needs_review.json dan tidak dipakai.

Arc utama Vol. 3: Maple ingin jadi penyanyi tapi minder karena catgirl -> klip nyanyian kemungkinan ada.
Modul ini mengumpulkan semua ogg + statusnya, memberi petunjuk (bukan keputusan), dan membuat antrean
review dengan pemutar audio. Keputusan -> vol3_audio_overrides.json.
"""
from __future__ import annotations

import json
import random
import re
import shutil
from collections import Counter
from pathlib import Path

HALLUCINATION = re.compile(r"(ご視聴|ありがとうございました|チャンネル登録|字幕|お疲れ様でした)$")
LYRIC_CUES = re.compile(r"(♪|〜{2,}|～{2,}|ラ[ー〜～]?ラ|ルル|らら)")
LABELS = ["speech", "song", "nonverbal", "wrong_match", "unknown"]


def _load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).exists() else None


def find_oggs(voice_dirs: list[Path]) -> dict[str, Path]:
    out = {}
    for d in voice_dirs:
        if not Path(d).exists():
            continue
        for p in sorted(Path(d).rglob("*")):
            if p.is_file():
                try:
                    with open(p, "rb") as f:
                        if f.read(4) == b"OggS":
                            out[p.name] = p
                except OSError:
                    pass
    return out


def hints(asr: str, dur: float, sim: float | None, status: str) -> list[str]:
    h = []
    if not asr.strip():
        h.append("asr_empty")  # VAD membuang semua: nyanyian/musik/nonverbal/terlalu pendek
    if HALLUCINATION.search(asr.strip()):
        h.append("asr_hallucination")
    if LYRIC_CUES.search(asr):
        h.append("lyric_cue")
    if dur > 12:
        h.append("long_>12s")
    if dur and dur < 1.0:
        h.append("short_<1s")
    if asr and dur and len(re.sub(r"\s", "", asr)) / dur < 2.0:
        h.append("few_chars_per_sec")  # banyak bunyi, sedikit kata: nyanyian / desahan
    if status == "needs_review" and sim is not None and sim < 0.3:
        h.append("very_low_match")
    return h


def audit(raw_dir: Path, out_vol3: Path, voice_dirs: list[Path] | None = None,
          index_records: list[dict] | None = None) -> tuple[list[dict], dict]:
    raw_dir, out_vol3 = Path(raw_dir), Path(out_vol3)
    asr = _load(raw_dir / "asr_cache.json") or {}
    matched = _load(out_vol3 / "matched_report.json") or []
    review = _load(out_vol3 / "needs_review.json") or []
    oggs = find_oggs(voice_dirs or [raw_dir / "voice", raw_dir / "update"])
    m_by = {m["ogg_file"]: m for m in matched}
    r_by = {r["ogg_file"]: r for r in review}
    text_by_voice = {}
    for r in index_records or []:
        for v in r.get("voice_ids", []):
            text_by_voice.setdefault(v, r)

    rows = []
    for name in sorted(set(asr) | set(oggs)):
        a = asr.get(name, {})
        m = m_by.get(name) or r_by.get(name)
        status = "matched" if name in m_by else "needs_review" if name in r_by else "unmatched"
        dur = float(a.get("duration") or (m or {}).get("duration") or 0.0)
        sim = (m or {}).get("similarity")
        rec = text_by_voice.get((m or {}).get("voice_id", ""), {})
        rows.append({
            "ogg_file": name, "path": str(oggs.get(name, "")), "status": status,
            "asr_text": a.get("asr_text", ""), "duration": dur, "similarity": sim,
            "voice_id": (m or {}).get("voice_id", ""), "speaker": (m or {}).get("speaker_en", ""),
            "script_text": (m or {}).get("text_jp", ""), "scene_id": rec.get("scene_id", ""),
            "hints": hints(a.get("asr_text", ""), dur, sim, status),
        })
    stats = {
        "ogg_total": len(rows), "asr_entries": len(asr), "ogg_files_found": len(oggs),
        "by_status": dict(Counter(r["status"] for r in rows)),
        "asr_empty_by_status": dict(Counter(r["status"] for r in rows if "asr_empty" in r["hints"])),
        "hints": dict(Counter(h for r in rows for h in r["hints"])),
        "unmatched_with_hint": sum(1 for r in rows if r["status"] == "unmatched" and r["hints"]),
    }
    return rows, stats


def queue(rows: list[dict], audio_dir: Path, matched_sample: float = 0.02, seed: int = 3,
          copy_audio: bool = True) -> list[dict]:
    """unmatched + needs_review semua; matched hanya sampel acak (kontrol kualitas)."""
    rnd = random.Random(seed)
    audio_dir = Path(audio_dir)
    if copy_audio:
        audio_dir.mkdir(parents=True, exist_ok=True)
    order = {"unmatched": 0, "needs_review": 1, "matched": 2}
    items = []
    for r in sorted(rows, key=lambda r: (order[r["status"]], -len(r["hints"]), r["ogg_file"])):
        if r["status"] == "matched" and not r["hints"] and rnd.random() >= matched_sample:
            continue
        rel = None
        if copy_audio and r["path"] and Path(r["path"]).exists():
            dst = audio_dir / (r["ogg_file"] if r["ogg_file"].lower().endswith(".ogg") else r["ogg_file"] + ".ogg")
            if not dst.exists():
                shutil.copy2(r["path"], dst)
            rel = f"{audio_dir.name}/{dst.name}"
        guess = "song" if {"lyric_cue", "few_chars_per_sec"} & set(r["hints"]) or (
            "asr_empty" in r["hints"] and r["duration"] > 3) else "speech"
        items.append({
            "rid": f"vol3_audio:{r['ogg_file']}", "kind": "vol3_audio", "character": r["speaker"] or None,
            "title": f"[{r['status']}] {r['ogg_file']} {r['duration']:.1f}s",
            "flags": [r["status"], *r["hints"]],
            "context": [{"label": "Whisper", "text": r["asr_text"] or "(kosong)"},
                        {"label": "naskah", "text": r["script_text"] or "-"},
                        {"label": "info", "text": f"voice_id={r['voice_id'] or '-'} similarity={r['similarity']} "
                                                  f"scene={r['scene_id'] or '-'}"}],
            "audio": rel,
            "fields": {"label": guess, "text": r["script_text"] or r["asr_text"], "voice_id": r["voice_id"],
                       "speaker": r["speaker"]},
            "options": {"label": LABELS},
            "ref": {"ogg_file": r["ogg_file"], "status": r["status"]},
        })
    return items


def apply(decisions: dict, items: dict[str, dict]) -> dict:
    """-> overrides {ogg_file: {label, text, voice_id, speaker, note, decided}} untuk rebuild speech."""
    out = {}
    for rid, d in decisions.items():
        if not rid.startswith("vol3_audio:") or rid not in items:
            continue
        it = items[rid]
        vals = {**it["fields"], **(d.get("values") or {})}
        if d["status"] == "reject":
            vals["label"] = "wrong_match" if it["ref"]["status"] != "unmatched" else "unknown"
        out[it["ref"]["ogg_file"]] = {**vals, "status_before": it["ref"]["status"], "note": d.get("note", ""),
                                      "decided": d["status"]}
    return out
