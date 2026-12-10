"""Langkah 0–1: inspeksi .scn dan ekspor indeks naskah lengkap (tanpa filter).

Struktur yang diketahui dari builder lama (lihat docs/DATASET_REBUILD_GUIDE.md §2):
    root["scenes"][i]["texts"][j] = entry
    entry[0] = nama penutur (JP) | None untuk narasi
    entry[2] = [[nama_jp, teks_jp], [nama_en, teks_en], ...]
    entry[3:] = list/dict {"voice": id, "name": ...}
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

import psb_parser

from . import catscene

import re

from .common import (CONFIG, clean_text, key, load_config, norm_for_dedup, norm_name, outer_bracket,
                     read_lines_config)

JA_SCRIPT = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
SONG_VOICE = re.compile(r"(song|sing|uta|kashi|lyric)", re.I)
LYRIC_SYL = re.compile(r"(ラ[ー〜～]?ラ|ル[ー〜～]?ル|ら[ー〜～]?ら|る[ー〜～]?る)")


def song_hint(jp_raw: str, en: str, voice_ids: list[str]) -> bool:
    """Petunjuk lemah untuk nyanyian — hanya untuk diperiksa manusia, bukan keputusan.
    '♪' saja tidak cukup (dipakai sebagai nada bicara)."""
    if any(SONG_VOICE.search(v) for v in voice_ids):
        return True
    t = (jp_raw or "").strip()
    e = (en or "").strip()
    both_ends = t.startswith("♪") and t.rstrip("」").endswith("♪")
    en_lyric = e.startswith("♪") and e.endswith("♪")
    many_lines = t.count("\\n") >= 2 and t.count("♪") >= 2
    syllables = "♪" in t and bool(LYRIC_SYL.search(t))
    return both_ends or en_lyric or many_lines or syllables


def en_suspect(en: str) -> bool:
    """Teks EN yang tampak terpotong di awal (masalah vol0 di dataset speech lama)."""
    e = (en or "").strip()
    if not e:
        return False
    if e[0] in "~♪…." or e.startswith("..."):
        return False
    return e[0].islower() or e[0] in ",;:!?)'’-" or e.startswith(" ")


# --------------------------------------------------------------------------- speakers

class SpeakerMap:
    def __init__(self, cfg: dict | None = None):
        cfg = cfg if cfg is not None else load_config("speakers.json")
        self.alias = {norm_name(a): c for c, names in cfg.get("aliases", {}).items() for a in names}
        self.prefixes = [(p, c) for c, ps in cfg.get("voice_prefixes", {}).items() for p in ps]
        self.protagonist = cfg.get("protagonist", "kashou")
        self.targets = cfg.get("targets", [])

    def by_name(self, name: str | None) -> str | None:
        return self.alias.get(norm_name(name)) if name else None

    def by_voice(self, voice_id: str) -> str | None:
        for p, c in self.prefixes:
            if voice_id.lower().startswith(p):
                return c
        return None

    def resolve(self, speaker_raw: str, voices: list[dict]) -> str:
        if not speaker_raw and not voices:
            return "narration"
        c = self.by_name(speaker_raw)
        if c:
            return c
        if len(voices) == 1:  # nama tampilan "？？？" dll: coba dari voice
            v = voices[0]
            return self.by_name(v.get("name")) or self.by_voice(v.get("voice", "")) or "other"
        return "other"


# --------------------------------------------------------------------------- parsing

def _is_lang_block(v: Any) -> bool:
    """[[nama, teks], ...] — blok bahasa; item pertama berisi teks string."""
    return (isinstance(v, list) and bool(v) and isinstance(v[0], list) and len(v[0]) > 1
            and isinstance(v[0][1], str))


def _lang_idx(entry: list) -> int:
    """Posisi blok bahasa di entry.

    Vol. 0–2 / Extra: entry[2] = blok bahasa, entry[3:] = voice.
    Vol. 4 / After (builder lama build_vol4_dataset.py): entry[1] = blok bahasa, entry[2:] = voice.
    entry[2] diutamakan; entry[1] hanya dipakai bila entry[2] bukan blok bahasa.
    """
    if len(entry) > 2 and _is_lang_block(entry[2]):
        return 2
    if len(entry) > 1 and _is_lang_block(entry[1]):
        return 1
    return 2


def _voices(entry: list) -> list[dict]:
    out = []
    for item in entry[_lang_idx(entry) + 1:]:
        items = item if isinstance(item, list) else [item]
        for sub in items:
            if isinstance(sub, dict):
                v = key(sub, "voice")
                if isinstance(v, str) and v.strip():
                    out.append({"voice": v.strip(), "name": norm_name(key(sub, "name")) or None})
    return out


def _lang_block(entry: list) -> list[tuple[str, str]]:
    i = _lang_idx(entry)
    block = entry[i] if len(entry) > i and isinstance(entry[i], list) else []
    out = []
    for item in block:
        if isinstance(item, list):
            name = item[0] if item and isinstance(item[0], str) else ""
            text = item[1] if len(item) > 1 and isinstance(item[1], str) else ""
            out.append((name, text))
        else:
            out.append(("", ""))
    return out


def _scene_label(scene: dict) -> str:
    for k in ("label", "title", "name", "storage"):
        v = key(scene, k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def iter_scn_files(scn_dirs: list[tuple[str, Path]]) -> Iterator[tuple[str, Path]]:
    """File naskah: *.scn (PSB/MDF, KiriKiri) dan file CatScene (.cst / tanpa ekstensi, Vol. 3)."""
    for vol, d in scn_dirs:
        for p in sorted(Path(d).rglob("*")):
            if not p.is_file():
                continue
            if p.suffix.lower() == ".scn":
                yield vol, p
                continue
            try:
                with open(p, "rb") as f:
                    if catscene.is_catscene(f.read(8)):
                        yield vol, p
            except OSError:
                pass


class CstlEn:
    """Terjemahan EN Vol. 3 dari file CSTL (tabel cn/en/jp di samping CatScene, nama file ber-stem sama).

    Dicocokkan lewat teks JP ternormalisasi: dulu dicari maju di CSTL ber-stem sama (urutan naskah,
    menangani kalimat kembar seperti 「はい」), lalu jatuh ke peta global volume itu.
    """

    WINDOW = 60

    def __init__(self):
        self.by_stem: dict[str, list[tuple[str, str, str]]] = {}
        self.glob: dict[str, tuple[str, str]] = {}
        self.files = 0
        self.entries = 0

    @staticmethod
    def key(jp: str) -> str:
        return norm_for_dedup(clean_text(catscene.clean(jp or "")))

    def add(self, stem: str, data: bytes) -> None:
        langs, entries = catscene.cstl_entries(data)
        if "en" not in langs or "jp" not in langs:
            return
        rows = []
        for e in entries:
            k = self.key(e["jp"]["text"])
            if not k:
                continue
            rows.append((k, e["en"]["name"], e["en"]["text"]))
            self.glob.setdefault(k, (e["en"]["name"], e["en"]["text"]))
        self.by_stem.setdefault(stem, []).extend(rows)
        self.files += 1
        self.entries += len(rows)

    def matcher(self, stem: str):
        rows, pos = self.by_stem.get(stem, []), 0

        def find(jp: str) -> tuple[str, str] | None:
            nonlocal pos
            k = self.key(jp)
            if not k:
                return None
            for j in range(pos, min(len(rows), pos + self.WINDOW)):
                if rows[j][0] == k:
                    pos = j + 1
                    return rows[j][1], rows[j][2]
            return self.glob.get(k)
        return find


def records_from_cst(data: bytes, vol: str, name: str, speakers: "SpeakerMap",
                     cstl: CstlEn | None = None) -> Iterator[dict]:
    """Satu file CatScene = satu adegan (scene_idx 0, label = nama file). EN dari CSTL bila ada."""
    stem = Path(name).stem
    find = cstl.matcher(stem) if cstl else (lambda _jp: None)
    for li, ln in enumerate(catscene.lines(catscene.strings(data))):
        jp_raw = ln["text_raw"]
        text = catscene.clean(jp_raw)
        voices = [{"voice": v, "name": None} for v in ln["voices"]]
        speaker_raw = norm_name(ln["speaker"])
        char = speakers.resolve(speaker_raw, voices)
        bracket = outer_bracket(text)
        kind = "narration" if char == "narration" else "thought" if bracket in ("（）", "()") else "speech"
        hit = find(jp_raw)
        en_raw = hit[1] if hit else ""
        en = clean_text(catscene.clean(en_raw))
        yield {
            "utterance_id": f"{vol}/{stem}/0/{li}", "vol": vol, "scn": name, "scene_idx": 0,
            "scene_id": f"{vol}/{stem}#0", "scene_label": stem, "line_idx": li,
            "speaker_raw": speaker_raw, "speaker_en": norm_name(hit[0]) if hit else "", "char": char,
            "kind": kind, "bracket": bracket,
            "text_jp_raw": jp_raw, "text_en_raw": en_raw, "text_jp": clean_text(text), "text_en": en,
            "voice_ids": ln["voices"], "voice_names": [], "is_multi_voice": len(ln["voices"]) > 1,
            "song_hint": song_hint(jp_raw, en, ln["voices"]) or any(
                c and SONG_VOICE.search(c) for c in ln["commands"]),
            "en_suspect": en_suspect(en),
            "no_ja_text": bool(text) and not JA_SCRIPT.search(text),
            "commands_before": ln["commands"],
        }


def parse_root(path: Path) -> Any:
    return psb_parser.parse_psb_file(path)


def records_from_root(root: Any, vol: str, scn_name: str, speakers: SpeakerMap) -> Iterator[dict]:
    scn_stem = Path(scn_name).stem
    scenes = key(root, "scenes") or []
    for si, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        label = _scene_label(scene)
        texts = key(scene, "texts") or []
        if not isinstance(texts, list):
            continue
        for li, entry in enumerate(texts):
            if not isinstance(entry, list) or not entry:
                continue
            speaker_raw = norm_name(entry[0]) if isinstance(entry[0], str) else ""
            langs = _lang_block(entry)
            jp_raw = langs[0][1] if langs else ""
            en_raw = langs[1][1] if len(langs) > 1 else ""
            voices = _voices(entry)
            char = speakers.resolve(speaker_raw, voices)
            bracket = outer_bracket(clean_text_keep_brackets(jp_raw))
            if char == "narration":
                kind = "narration"
            elif bracket in ("（）", "()"):
                kind = "thought"
            else:
                kind = "speech"
            yield {
                "utterance_id": f"{vol}/{scn_stem}/{si}/{li}",
                "vol": vol, "scn": scn_name, "scene_idx": si,
                "scene_id": f"{vol}/{scn_stem}#{si}", "scene_label": label, "line_idx": li,
                "speaker_raw": speaker_raw, "speaker_en": norm_name(langs[1][0]) if len(langs) > 1 else "",
                "char": char, "kind": kind, "bracket": bracket,
                "text_jp_raw": jp_raw, "text_en_raw": en_raw,
                "text_jp": clean_text(jp_raw), "text_en": clean_text(en_raw),
                "voice_ids": [v["voice"] for v in voices],
                "voice_names": [v["name"] for v in voices if v["name"]],
                "is_multi_voice": len({v["voice"] for v in voices}) > 1,
                "song_hint": song_hint(jp_raw, clean_text(en_raw), [v["voice"] for v in voices]),
                "en_suspect": en_suspect(clean_text(en_raw)),
                "no_ja_text": bool(clean_text(jp_raw)) and not JA_SCRIPT.search(clean_text(jp_raw)),
            }


def clean_text_keep_brackets(raw: str) -> str:
    """Seperti clean_text tetapi kurung luar dipertahankan (untuk deteksi ucapan/monolog)."""
    import re
    s = re.sub(r"\[ruby\s+text=\"[^\"]*\"\]", "", raw or "")
    s = re.sub(r"%[A-Za-z0-9_\-]*;|\[[a-z]+[^\]]*\]", "", s)
    return s.replace("\\n", "").replace("\n", "").strip()


# --------------------------------------------------------------------------- adult

class AdultRules:
    def __init__(self, patterns: list[str] | None = None, keywords: list[str] | None = None):
        self.patterns = patterns if patterns is not None else read_lines_config(CONFIG / "adult_scenes.txt")
        self.keywords = keywords if keywords is not None else read_lines_config(CONFIG / "adult_keywords.txt")

    def scene_flag(self, scene_id: str, scn: str, label: str) -> bool:
        return any(fnmatch.fnmatch(scene_id, p) or fnmatch.fnmatch(scn, p) or (label and fnmatch.fnmatch(label, p))
                   for p in self.patterns)

    def keyword_hit(self, text: str) -> bool:
        return any(k and k in text for k in self.keywords)


def apply_adult_flags(records: list[dict], rules: AdultRules) -> dict:
    """is_adult_scene per adegan: satu indikasi -> seluruh adegan. Kembalikan ringkasan review."""
    by_scene: dict[str, list[dict]] = {}
    for r in records:
        by_scene.setdefault(r["scene_id"], []).append(r)
    review = []
    for sid, rows in by_scene.items():
        flagged = rules.scene_flag(sid, rows[0]["scn"], rows[0]["scene_label"])
        kw = any(rules.keyword_hit(r["text_jp"]) or rules.keyword_hit(r["text_en"]) for r in rows)
        for r in rows:
            r["is_adult_scene"] = flagged
            r["adult_keyword_hit"] = kw
        if kw and not flagged:
            review.append(sid)
    return {"scenes": len(by_scene), "adult_scenes": sum(1 for rs in by_scene.values() if rs[0]["is_adult_scene"]),
            "keyword_hits_not_flagged": review}


# --------------------------------------------------------------------------- commands

def apply_song_lines(records: list[dict], patterns: list[str] | None = None) -> int:
    """Baris yang cocok config/song_lines.txt -> kind = 'song' (keluar dari percakapan)."""
    patterns = patterns if patterns is not None else read_lines_config(CONFIG / "song_lines.txt")
    n = 0
    for r in records:
        keys = [r["utterance_id"], r["scene_id"], *r["voice_ids"]]
        if patterns and any(fnmatch.fnmatch(k, p) for k in keys for p in patterns):
            r["kind"] = "song"
            n += 1
    return n


def load_cstl(scn_dirs: list[tuple[str, Path]], sources: list | None = None,
              errors: list | None = None) -> dict[str, CstlEn]:
    """Kumpulkan tabel terjemahan CSTL (Vol. 3) per volume dari folder naskah."""
    out: dict[str, CstlEn] = {}
    for vol, d in scn_dirs:
        for p in sorted(Path(d).rglob("*")):
            if not p.is_file():
                continue
            try:
                with open(p, "rb") as f:
                    if not catscene.is_cstl(f.read(4)):
                        continue
                data = p.read_bytes()
                out.setdefault(vol, CstlEn()).add(p.stem, data)
                if sources is not None:
                    sources.append({"vol": vol, "file": p.name, "sha256": hashlib.sha256(data).hexdigest(),
                                    "kind": "cstl"})
            except Exception as e:  # noqa: BLE001
                if errors is not None:
                    errors.append({"file": str(p), "error": f"CSTL: {e}"})
    return out


def build_index(scn_dirs: list[tuple[str, Path]], speakers: SpeakerMap | None = None,
                rules: AdultRules | None = None, song_patterns: list[str] | None = None) -> tuple[list[dict], dict]:
    speakers = speakers or SpeakerMap()
    rules = rules or AdultRules()
    records, sources, errors = [], [], []
    cstl = load_cstl(scn_dirs, sources, errors)
    for vol, path in iter_scn_files(scn_dirs):
        data = path.read_bytes()
        sources.append({"vol": vol, "file": path.name, "sha256": hashlib.sha256(data).hexdigest()})
        try:
            if catscene.is_catscene(data):
                records.extend(records_from_cst(data, vol, path.name, speakers, cstl.get(vol)))
                continue
            root = psb_parser.parse_psb_bytes(data)
        except Exception as e:  # noqa: BLE001 — catat dan lanjut
            errors.append({"file": str(path), "error": str(e)})
            continue
        records.extend(records_from_root(root, vol, path.name, speakers))
    adult = apply_adult_flags(records, rules)
    songs = apply_song_lines(records, song_patterns)
    hint_scenes = Counter(r["scene_id"] for r in records if r["song_hint"] and r["kind"] != "song")
    meta = {"sources": sources, "errors": errors, "adult": adult,
            "cstl_en": {v: {"files": c.files, "entries": c.entries,
                            "lines_with_en": sum(1 for r in records if r["vol"] == v and r["text_en"]),
                            "speech_without_en": sum(1 for r in records if r["vol"] == v and r["kind"] == "speech"
                                                     and r["text_jp"] and not r["text_en"])}
                        for v, c in cstl.items()},
            "song": {"lines_marked": songs, "hint_lines": sum(hint_scenes.values()),
                     "hint_scenes_top": dict(hint_scenes.most_common(30))},
            "quality": {"en_suspect_start": dict(Counter(r["vol"] for r in records if r["en_suspect"])),
                        "no_ja_text": dict(Counter(r["vol"] for r in records if r["no_ja_text"])),
                        "speech_without_en": dict(Counter(r["vol"] for r in records
                                                          if r["kind"] == "speech" and not r["text_en"]))},
            "counts": {"records": len(records),
                       "by_char": dict(Counter(r["char"] for r in records).most_common()),
                       "by_kind": dict(Counter(r["kind"] for r in records)),
                       "by_vol": dict(Counter(r["vol"] for r in records))}}
    return records, meta


def inspect(scn_dirs: list[tuple[str, Path]], out_dir: Path, scenes_per_vol: int = 1) -> dict:
    """Langkah 0: dump adegan mentah per volume + statistik penutur untuk verifikasi manual."""
    out_dir.mkdir(parents=True, exist_ok=True)
    speakers = SpeakerMap()
    raw_names: Counter = Counter()
    voice_names: Counter = Counter()
    entry_shapes: Counter = Counter()
    layouts: Counter = Counter()
    scene_keys: Counter = Counter()
    unvoiced_by_speaker: Counter = Counter()
    dumped: dict[str, int] = {}
    cst_cmds: Counter = Counter()
    for vol, path in iter_scn_files(scn_dirs):
        data = path.read_bytes()
        if catscene.is_catscene(data):
            try:
                strs = catscene.strings(data)
            except Exception as e:  # noqa: BLE001
                print(f"[WARN] {path}: {e}")
                continue
            cst_cmds.update(catscene.command_stats(strs))
            for ln in catscene.lines(strs):
                name = norm_name(ln["speaker"])
                raw_names[name or "(kosong)"] += 1
                if name and not ln["voices"]:
                    unvoiced_by_speaker[name] += 1
            if dumped.get(vol, 0) < scenes_per_vol:
                dumped[vol] = dumped.get(vol, 0) + 1
                (out_dir / f"inspect_{vol}_{path.stem}_catscene.json").write_text(json.dumps(
                    {"strings_first_300": strs[:300], "lines_first_80": catscene.lines(strs)[:80]},
                    ensure_ascii=False, indent=1), encoding="utf-8")
            continue
        try:
            root = psb_parser.parse_psb_bytes(data)
        except Exception as e:  # noqa: BLE001
            print(f"[WARN] {path}: {e}")
            continue
        scenes = key(root, "scenes") or []
        for si, scene in enumerate(scenes):
            if not isinstance(scene, dict):
                continue
            scene_keys.update(k.strip("\x00") for k in scene.keys())
            for entry in key(scene, "texts") or []:
                if not isinstance(entry, list):
                    continue
                entry_shapes[f"len={len(entry)} types={[type(x).__name__ for x in entry[:4]]}"] += 1
                layouts[f"{vol}:teks_di_entry[{_lang_idx(entry)}]"] += 1
                name = norm_name(entry[0]) if entry and isinstance(entry[0], str) else ""
                raw_names[name or "(kosong)"] += 1
                vs = _voices(entry)
                voice_names.update(v["name"] or "(none)" for v in vs)
                if name and not vs:
                    unvoiced_by_speaker[name] += 1
            if dumped.get(vol, 0) < scenes_per_vol and key(scene, "texts"):
                dumped[vol] = dumped.get(vol, 0) + 1
                (out_dir / f"inspect_{vol}_{path.stem}_scene{si}.json").write_text(
                    json.dumps(scene, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    unmapped = {n: c for n, c in raw_names.items() if n != "(kosong)" and not speakers.by_name(n)}
    report = {
        "scene_keys": dict(scene_keys.most_common()),
        "catscene_commands": dict(cst_cmds.most_common(60)),
        "entry_shapes_top": dict(entry_shapes.most_common(10)),
        "layout_per_vol": dict(sorted(layouts.items())),
        "speaker_raw_unik": dict(raw_names.most_common()),
        "speaker_belum_dipetakan": dict(sorted(unmapped.items(), key=lambda x: -x[1])),
        "voice_names": dict(voice_names.most_common()),
        "baris_tanpa_voice_per_penutur": dict(unvoiced_by_speaker.most_common()),
        "hipotesis_kashou": {
            "baris_kashou_tanpa_voice": sum(c for n, c in unvoiced_by_speaker.items() if speakers.by_name(n) == speakers.protagonist),
            "catatan": "Jika > 0, user turn bisa diambil dari dialog asli (docs/DATASET_REBUILD_GUIDE.md §3).",
        },
    }
    (out_dir / "inspect_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
