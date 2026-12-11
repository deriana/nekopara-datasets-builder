"""Bangun percakapan multi-turn dari script_index (docs/DATASET_REBUILD_GUIDE.md §6–7).

Aturan:
- user = ucapan protagonis (Kashou), assistant = ucapan karakter target; hanya kind == speech.
- ucapan berurutan dari penutur yang sama digabung jadi satu giliran.
- jendela = giliran bergantian protagonis -> target dalam satu adegan; narasi / penutur lain /
  baris dibuang memutus jendela (opsi --narration-gap mengizinkan N narasi di sela).
- jendela dipotong per maks. N pertukaran; harus diawali user dan diakhiri assistant.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .common import SUGGESTIVE_RE, load_config, norm_for_dedup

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
    min_core: int = 5  # minimal huruf isi (tanpa tanda baca) di jawaban karakter
    max_exchanges: int = 6
    narration_gap: int = 0
    name_policy: str = "user"  # user ({user}) | replace | drop | keep
    build_en: bool = True
    # Aturan grup dilonggarkan: pembuka Kashou yang MENYEBUT nama target (mis. 「ショコラ、…」) jelas ditujukan ke
    # target walau tepat sebelumnya ada karakter lain bicara -> pertukaran pertama dipertahankan.
    grup_keep_named: bool = False


class ProtagonistName:
    """Kebijakan penyebutan nama protagonis di jawaban karakter (guide §7.3)."""

    JA = ["水無月嘉祥", "嘉祥さん", "嘉祥様", "嘉祥"]
    EN = ["Kashou"]
    PLACEHOLDER = "{user}"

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
        if policy == "user":  # nama -> {user}, embel-embel tetap: 嘉祥さん -> {user}さん, Kashou-san -> {user}-san
            for n in (["水無月嘉祥", "嘉祥"] if lang == "ja" else self.EN):
                text = text.replace(n, self.PLACEHOLDER)
            return text, False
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
        if r["char"] == protagonist and len(_core(r["text_jp"])) < 2:  # ucapan user tanpa isi ("……", "っ!?")
            drops["user_no_content"] += 1
            out.append(("break", "user_no_content"))
            continue
        last = out[-1] if out else None
        if isinstance(last, Turn) and last.char == r["char"]:
            last.jp.append(r["text_jp"]); last.en.append(r["text_en"]); last.uids.append(r["utterance_id"])
        else:
            out.append(Turn(r["char"], [r["text_jp"]], [r["text_en"]], [r["utterance_id"]]))
    return out


class Vocative:
    """Deteksi jawaban yang MENYAPA karakter lain dengan namanya (bukan bicara ke Kashou/user).

    Nama diambil dari alias speakers.json + panggilan di relations.json (JA/EN), mis. ナッツ / Nuts, ココちゃん.
    Pola: nama di awal kalimat diikuti koma/seru ("Nuts, ...", "ナッツ、..."), atau di akhir setelah koma
    ("..., Chocola.", "…、ショコラ！").
    """

    SUF_JA = r"(?:ちゃん|さん|さま|様|お姉ちゃん)?"
    SUF_EN = r"(?:-(?:chan|san|sama|nee))?"

    def __init__(self, speakers_cfg: dict, relations: dict, protagonist: str):
        rel = relations.get("characters", {})
        names: dict[str, set[str]] = {}
        for ch in speakers_cfg.get("targets", []):
            n = set(speakers_cfg.get("aliases", {}).get(ch, []))
            n |= {v for v in rel.get(ch, {}).get("name", {}).values() if v and not str(v).startswith("TODO")}
            for other in rel.values():
                n |= {v for k, v in other.get("calls", {}).get(ch, {}).items()
                      if k in ("ja", "en") and v and not str(v).startswith("TODO")}
            names[ch] = {x for x in n if x}
        self.names = names
        self._re: dict[str, tuple[re.Pattern, re.Pattern]] = {}

    def _patterns(self, target: str) -> tuple[re.Pattern, re.Pattern]:
        if target not in self._re:
            others = sorted({x for ch, ns in self.names.items() if ch != target for x in ns}, key=len, reverse=True)
            ja = "|".join(re.escape(x) for x in others if not x.isascii()) or "(?!)"
            en = "|".join(re.escape(x) for x in others if x.isascii()) or "(?!)"
            self._re[target] = (
                re.compile(rf"^(?:{ja}){self.SUF_JA}[、！!]|、(?:{ja}){self.SUF_JA}[。！？!?…～〜]*$"),
                re.compile(rf"^(?:{en}){self.SUF_EN}[,!]|[.!?…] (?:{en}){self.SUF_EN}[,!]|, (?:{en}){self.SUF_EN}[.!?~…]*$"),
            )
        return self._re[target]

    def addresses(self, turn: "Turn", target: str) -> bool:
        ja, en = self._patterns(target)
        return any(ja.search(t.strip()) for t in turn.jp if t) or any(en.search(t.strip()) for t in turn.en if t)


def _core(text: str) -> str:
    """Isi kalimat tanpa tanda baca dan tanpa nama protagonis (untuk mengukur apakah ada isinya)."""
    core = norm_for_dedup(text)
    for name in ProtagonistName.JA:
        core = core.replace(name, "")
    return core


def _other_speaker(item, protagonist: str, target: str) -> bool:
    """Elemen stream adalah ucapan penutur selain protagonis dan target (karakter lain / figuran / multi-voice)."""
    if isinstance(item, Turn):
        return item.char not in (protagonist, target)
    return item is not None and item[1] in ("other", "multi_voice")


def _names_target(turn: "Turn", names: set[str]) -> bool:
    """Ucapan (Kashou) menyebut salah satu nama/panggilan target."""
    ja = [n for n in names if not n.isascii()]
    en = [n for n in names if n.isascii() and len(n) >= 3]
    return any(n in t for t in turn.jp if t for n in ja) or \
        any(re.search(rf"\b{re.escape(n)}\b", t) for t in turn.en if t for n in en)


def _windows(stream: list, target: str, protagonist: str, opts: Options, drops: Counter,
             target_names: set[str] | None = None):
    """Jendela bergantian protagonis -> target.

    Aturan GRUP (review langkah 7, 2026-12-10): bila tepat sebelum ucapan pembuka Kashou ada ucapan karakter
    LAIN, Kashou sedang menanggapi karakter itu (obrolan grup) -> pertukaran pertama dibuang; sisa jendela
    (bila ada) tetap dipakai.
    """
    windows, cur, gap, grup = [], [], 0, False

    def close():
        nonlocal cur, grup
        while cur and cur[-1].char == protagonist:
            cur.pop()
        if grup and cur:
            cur = cur[2:]
            drops["grup_start_trimmed" if len(cur) >= 2 else "grup_start_dropped"] += 1
        if len(cur) >= 2:
            windows.append(cur)
        cur, grup = [], False

    prev = None
    for item in stream:
        last, prev = prev, item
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
            if not cur:
                grup = _other_speaker(last, protagonist, target)
                if grup and opts.grup_keep_named and target_names and _names_target(item, target_names):
                    grup = False
                    drops["grup_start_kept_named"] += 1
            cur.append(item)
        elif item.char == target:
            if not (cur and cur[-1].char == protagonist):
                close()
                continue
            n = len(item.text_jp)
            core = _core(item.text_jp)
            if len(core) < 2:  # hanya nama protagonis + tanda baca (mis. 「嘉祥……」): bukan isi
                drops["assistant_no_content"] += 1
                close()
                continue
            if len(core) < opts.min_core:  # "すごーい～♪", "えっ!?" — terlalu tipis walau panjang karakter cukup
                drops["assistant_too_thin"] += 1
                close()
                continue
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
    vocative = Vocative(cfg, relations if relations is not None else load_config("relations.json"), protagonist)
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
            for k, win in enumerate(_windows(stream, target, protagonist, opts, drops, vocative.names.get(target))):
                # jawaban yang menyapa karakter lain ("Nuts, ...", "..., Chocola.") -> potong sebelum giliran itu
                cut = next((i for i, t in enumerate(win) if t.char == target and vocative.addresses(t, target)), None)
                if cut is not None:
                    win = win[:cut - 1]
                    drops["addresses_other"] += 1
                    if len(win) < 2:
                        continue
                if any(SUGGESTIVE_RE.search(t.text_jp) or SUGGESTIVE_RE.search(t.text_en) for t in win):
                    drops["suggestive"] += 1
                    continue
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
