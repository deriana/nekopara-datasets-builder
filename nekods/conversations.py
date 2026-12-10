"""Bangun percakapan multi-turn dari script_index (docs/DATASET_REBUILD_GUIDE.md §6–7).

Aturan:
- user = ucapan protagonis (Kashou), assistant = ucapan karakter target; hanya kind == speech.
- ucapan berurutan dari penutur yang sama digabung jadi satu giliran.
- jendela = giliran bergantian protagonis -> target dalam satu adegan; narasi / penutur lain /
  baris dibuang memutus jendela (opsi --narration-gap mengizinkan N narasi di sela).
- jendela dipotong per maks. N pertukaran; harus diawali user dan diakhiri assistant.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .common import load_config, norm_for_dedup

DEIXIS_JA = ["これ", "それ", "あれ", "見て", "ほら", "こっち", "そっち", "あっち"]


@dataclass
class Turn:
    char: str
    jp: list[str] = field(default_factory=list)
    en: list[str] = field(default_factory=list)
    uids: list[str] = field(default_factory=list)

    @property
    def text_jp(self) -> str:
        return " ".join(t for t in self.jp if t)

    @property
    def text_en(self) -> str:
        return " ".join(t for t in self.en if t)


@dataclass
class Options:
    min_len: int = 8
    max_len: int = 120
    max_exchanges: int = 6
    narration_gap: int = 0
    name_policy: str = "replace"  # replace | drop | keep
    build_en: bool = True


class ProtagonistName:
    """Kebijakan penyebutan nama protagonis di jawaban karakter (guide §7.3)."""

    JA = ["水無月嘉祥", "嘉祥さん", "嘉祥様", "嘉祥"]
    EN = ["Kashou"]

    def __init__(self, relations: dict | None = None):
        self.rel = (relations if relations is not None else load_config("relations.json")).get("characters", {})

    def address(self, char: str, lang: str) -> str:
        v = self.rel.get(char, {}).get("address_user", {}).get(lang, "")
        return v if v and not v.startswith("TODO") else ""

    def apply(self, text: str, char: str, lang: str, policy: str) -> tuple[str | None, bool]:
        """Kembalikan (teks baru | None bila dibuang, ada_nama)."""
        names = self.JA if lang == "ja" else self.EN
        hit = any(n in text for n in names)
        if not hit or policy == "keep":
            return text, hit
        if policy == "drop":
            return None, True
        addr = self.address(char, lang)
        if not addr:
            return text, True  # tidak tahu panggilannya: biarkan, ditandai
        for n in names:
            text = text.replace(n, addr)
        return text, False


def _stream(rows: list[dict], protagonist: str, targets: set[str], opts: Options, drops: Counter):
    """Ubah baris adegan menjadi urutan Turn dan pemutus ('break', alasan)."""
    out: list = []
    for r in sorted(rows, key=lambda x: x["line_idx"]):
        if r["kind"] == "narration":
            out.append(("break", "narration"))
            continue
        if r["kind"] != "speech":
            drops[f"break_{r['kind']}"] += 1
            out.append(("break", r["kind"]))
            continue
        if r["is_multi_voice"]:
            drops["break_multi_voice"] += 1
            out.append(("break", "multi_voice"))
            continue
        if r["char"] != protagonist and r["char"] not in targets:
            drops["break_other_speaker"] += 1
            out.append(("break", "other"))
            continue
        if not r["text_jp"]:
            out.append(("break", "empty"))
            continue
        last = out[-1] if out else None
        if isinstance(last, Turn) and last.char == r["char"]:
            last.jp.append(r["text_jp"]); last.en.append(r["text_en"]); last.uids.append(r["utterance_id"])
        else:
            out.append(Turn(r["char"], [r["text_jp"]], [r["text_en"]], [r["utterance_id"]]))
    return out


def _windows(stream: list, target: str, protagonist: str, opts: Options, drops: Counter):
    windows, cur, gap = [], [], 0

    def close():
        nonlocal cur
        while cur and cur[-1].char == protagonist:
            cur.pop()
        if len(cur) >= 2:
            windows.append(cur)
        cur = []

    for item in stream:
        if not isinstance(item, Turn):
            if item[1] == "narration" and cur and gap < opts.narration_gap:
                gap += 1
                continue
            close(); gap = 0
            continue
        gap = 0
        if item.char == protagonist:
            if cur and cur[-1].char == protagonist:
                close()
            cur.append(item)
        elif item.char == target:
            if not (cur and cur[-1].char == protagonist):
                close()
                continue
            n = len(item.text_jp)
            if n < opts.min_len or n > opts.max_len:
                drops["assistant_too_short" if n < opts.min_len else "assistant_too_long"] += 1
                close()
                continue
            cur.append(item)
        else:
            close()
    close()

    chunks = []
    step = opts.max_exchanges * 2
    for w in windows:
        for i in range(0, len(w), step):
            part = w[i:i + step]
            if len(part) >= 2:
                chunks.append(part)
    return chunks


def build(records: list[dict], speakers_cfg: dict | None = None, opts: Options | None = None,
          relations: dict | None = None) -> tuple[list[dict], dict]:
    opts = opts or Options()
    cfg = speakers_cfg if speakers_cfg is not None else load_config("speakers.json")
    protagonist = cfg.get("protagonist", "kashou")
    targets = set(cfg.get("targets", []))
    pname = ProtagonistName(relations)
    drops: Counter = Counter()

    scenes: dict[str, list[dict]] = {}
    for r in records:
        scenes.setdefault(r["scene_id"], []).append(r)

    convs, seen = [], set()
    for sid, rows in scenes.items():
        if rows[0].get("is_adult_scene"):
            drops["adult_scene"] += 1
            continue
        stream = _stream(rows, protagonist, targets, opts, drops)
        for target in sorted(targets):
            for k, win in enumerate(_windows(stream, target, protagonist, opts, drops)):
                for lang in (["ja", "en"] if opts.build_en else ["ja"]):
                    if lang == "en" and not all(t.text_en for t in win):
                        drops["en_missing"] += 1
                        continue
                    msgs, name_flag, dropped = [], False, False
                    for t in win:
                        text = t.text_jp if lang == "ja" else t.text_en
                        role = "user" if t.char == protagonist else "assistant"
                        if role == "assistant":
                            text, hit = pname.apply(text, target, lang, opts.name_policy)
                            if text is None:
                                dropped = True
                                break
                            name_flag |= hit
                        msgs.append({"role": role, "content": text})
                    if dropped:
                        drops["protagonist_name_drop"] += 1
                        continue
                    dkey = (target, lang, norm_for_dedup(" ".join(m["content"] for m in msgs)))
                    if dkey in seen:
                        drops["duplicate"] += 1
                        continue
                    seen.add(dkey)
                    first_asst = next(m["content"] for m in msgs if m["role"] == "assistant")
                    convs.append({
                        "conv_id": f"{sid}/{target}/{k}" + ("/en" if lang == "en" else ""),
                        "character": target, "lang": lang, "source": "script", "scene_id": sid,
                        "utterance_ids": [u for t in win for u in t.uids],
                        "messages": msgs,
                        "n_exchanges": sum(1 for m in msgs if m["role"] == "assistant"),
                        "emotion": None, "emotion_source": None,
                        "context_dependent": lang == "ja" and any(d in first_asst for d in DEIXIS_JA),
                        "mentions_protagonist_name": name_flag,
                        "is_adult_scene": False, "persona_ver": "1", "split": None,
                    })
    stats = {
        "conversations": len(convs),
        "by_char_lang": dict(Counter(f"{c['character']}/{c['lang']}" for c in convs).most_common()),
        "multi_turn_ratio": round(sum(c["n_exchanges"] >= 2 for c in convs) / len(convs), 3) if convs else 0.0,
        "context_dependent": sum(c["context_dependent"] for c in convs),
        "mentions_protagonist_name": sum(c["mentions_protagonist_name"] for c in convs),
        "drops": dict(drops.most_common()),
        "options": opts.__dict__,
    }
    return convs, stats
