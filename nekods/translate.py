"""Terjemahan EN -> ID bahasa sehari-hari + cek otomatis + antrean review (docs/ID_LANGUAGE_GUIDE.md §3–4)."""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

from .common import CONFIG, load_config, read_jsonl
from .llm import LLM

GENERIC_EN_ADDRESS = re.compile(r"\b(Master|Big Brother|Brother|Onii-?chan|Nii-?sama|Nii-?san)\b", re.I)


def _filled(v) -> str:
    return v if isinstance(v, str) and v.strip() and not v.startswith("TODO") else ""


class Style:
    def __init__(self, relations: dict | None = None, id_style: dict | None = None):
        self.rel = (relations if relations is not None else load_config("relations.json")).get("characters", {})
        self.st = id_style if id_style is not None else load_config("id_style.json")
        words = self.st.get("formal_markers", [])
        self.formal_re = re.compile(r"\b(" + "|".join(map(re.escape, words)) + r")\b", re.I) if words else None
        av = self.st.get("avoid_unless_decided", [])
        self.avoid_re = re.compile(r"\b(" + "|".join(map(re.escape, av)) + r")\b", re.I) if av else None

    def char(self, c: str) -> dict:
        return self.rel.get(c, {})

    def get(self, c: str, slot: str, lang: str) -> str:
        return _filled(self.char(c).get(slot, {}).get(lang))

    def call(self, c: str, other: str, lang: str) -> str:
        return _filled(self.char(c).get("calls", {}).get(other, {}).get(lang))

    def name(self, c: str, lang: str) -> str:
        return _filled(self.char(c).get("name", {}).get(lang)) or c.capitalize()

    def card(self, c: str) -> str:
        r = self.char(c)
        lines = [f"- name: {self.name(c, 'id')}",
                 f"- refers to self as: {self.get(c, 'self_ref', 'id') or '(decide naturally, keep consistent)'}",
                 f"- register: {r.get('register_id', 'santai')}, slang level {r.get('slang_level', 1)} of 3",
                 f"- speech habits: {', '.join(r.get('tics_id', [])) or '-'}"]
        addr = self.get(c, "address_user", "id")
        if addr:
            lines.append(f"- calls the protagonist/user: \"{addr}\" (EN: {self.get(c, 'address_user', 'en') or 'Master/etc.'})")
        calls = [f"{self.name(o, 'id')}=\"{self.call(c, o, 'id')}\"" for o in self.rel if self.call(c, o, "id") and o != c]
        if calls:
            lines.append("- calls others: " + ", ".join(calls))
        return "\n".join(lines)

    def formal_hits(self, text: str) -> list[str]:
        return sorted({m.lower() for m in self.formal_re.findall(text)}) if self.formal_re else []


def gold_examples(char: str, n: int = 12) -> list[dict]:
    p = CONFIG / "gold_id" / f"{char}.jsonl"
    if not p.exists():
        return []
    # baris template kosong dilewati; draf Claude (status draft) dan yang ditolak tidak dipakai sampai disetujui pemilik
    rows = [r for r in read_jsonl(p) if str(r.get("en", "")).strip() and str(r.get("id", "")).strip()
            and (r.get("status") or "ok") == "ok"]
    return rows[:n]


def build_prompt(en_conv: dict, ja_conv: dict | None, style: Style) -> list[dict]:
    ch = en_conv["character"]
    casual = "; ".join(f"{k}→{v}" for k, v in style.st.get("formal_to_casual", {}).items())
    sys_lines = [
        "You translate visual-novel dialogue from English into natural, everyday spoken Indonesian (bahasa sehari-hari),",
        "the way Indonesians actually chat — NOT formal/textbook Indonesian and NOT a word-for-word translation.",
        "Translate meaning and tone; you may restructure sentences. Use the Japanese original only to check meaning.",
        "Keep character names as given. Never use 'Anda'. Keep emotion markers like ~ or … where natural.",
        "The placeholder {user} stands for the user's name: copy it exactly, never translate or drop it "
        "(e.g. '{user}-san' stays '{user}-san').",
        f"Casual word choices (formal→casual): {casual}.",
        "",
        f"ASSISTANT turns are spoken by this character — follow the card exactly:\n{style.card(ch)}",
        "",
        "USER turns are spoken by Kashou, a young man: casual, uses 'aku'/'kamu', masculine-neutral, never feminine particles.",
        "If the character's register is 'semi-formal', keep polite elegant Indonesian (saya, tentu saja) but not stiff.",
        "",
        'Reply ONLY with JSON: {"id": ["<turn 1>", "<turn 2>", ...]} — exactly one string per input turn, same order.',
    ]
    gold = gold_examples(ch)
    if gold:
        sys_lines += ["", "Reference translations written by the project owner (imitate this style):"]
        sys_lines += [f"EN: {g['en']}\nID: {g['id']}" for g in gold]
    turns = []
    for i, m in enumerate(en_conv["messages"]):
        ja = ja_conv["messages"][i]["content"] if ja_conv and i < len(ja_conv["messages"]) else ""
        turns.append({"turn": i + 1, "speaker": "Kashou" if m["role"] == "user" else style.name(ch, "en"),
                      "en": m["content"], "ja": ja})
    return [{"role": "system", "content": "\n".join(sys_lines)},
            {"role": "user", "content": json.dumps(turns, ensure_ascii=False)}]


def _detect_lang(text: str) -> str | None:
    try:
        from lingua import Language, LanguageDetectorBuilder
    except ImportError:
        return None
    global _DET
    try:
        _DET
    except NameError:
        _DET = LanguageDetectorBuilder.from_languages(Language.INDONESIAN, Language.MALAY,
                                                      Language.ENGLISH, Language.JAPANESE).build()
    lang = _DET.detect_language_of(text)
    return lang.iso_code_639_1.name.lower() if lang else None


def check(en_conv: dict, id_texts: list[str], style: Style) -> dict:
    """Kembalikan {msg_index: [flag, ...], -1: [flag struktur]}."""
    ch = en_conv["character"]
    flags: dict[int, list[str]] = {}
    msgs = en_conv["messages"]
    if len(id_texts) != len(msgs):
        return {-1: [f"structure_{len(id_texts)}_vs_{len(msgs)}"]}
    slang = style.char(ch).get("slang_level", 1)
    for i, (m, idt) in enumerate(zip(msgs, id_texts)):
        f = []
        en = m["content"]
        if not idt.strip():
            f.append("empty")
        is_user = m["role"] == "user"
        if (is_user or slang >= 1) and style.formal_hits(idt):
            f.append("formal:" + ",".join(style.formal_hits(idt)))
        if re.search(r"\bAnda\b", idt):
            f.append("anda")
        # ID santai sering lebih ringkas dari EN (nggak/udah/gitu); hanya rasio ekstrem yang menandakan kalimat hilang
        if len(en) >= 25 and not (0.55 <= len(idt) / max(1, len(en)) <= 1.8):
            f.append(f"length_ratio_{len(idt) / max(1, len(en)):.2f}")
        if not is_user:
            addr = style.get(ch, "address_user", "id")
            if addr and GENERIC_EN_ADDRESS.search(en) and addr.lower() not in idt.lower():
                f.append(f"address_missing:{addr}")
            for other in style.rel:
                if other in (ch, "kashou"):
                    continue
                en_name = style.name(other, "en")
                want = style.call(ch, other, "id") or style.name(other, "id")
                if en_name and re.search(rf"\b{re.escape(en_name)}\b", en) and want.lower() not in idt.lower():
                    f.append(f"call_mismatch:{other}->{want}")
        if style.avoid_re and style.avoid_re.search(idt):
            f.append("avoid_word")
        # lingua sering salah menebak ID santai sebagai Melayu (ms): ms dianggap lolos. Kalimat pendek / penuh nama
        # dan bunyi ("Purrr~", "Vanilla mana?") juga sering tertebak EN, jadi cek bahasa hanya untuk kalimat >= 25 huruf.
        lang = _detect_lang(idt) if len(idt) >= 25 else None
        if lang and lang not in ("id", "ms"):
            f.append(f"lang_{lang}")
        if f:
            flags[i] = f
    return flags


def translate(convs: list[dict], llm: LLM, cache_path: Path, style: Style | None = None,
              characters: list[str] | None = None, limit: int | None = None, log=print) -> tuple[list[dict], dict]:
    style = style or Style()
    cache = {r["conv_id"]: r for r in read_jsonl(cache_path)} if Path(cache_path).exists() else {}
    ja_by = {c["conv_id"]: c for c in convs if c["lang"] == "ja"}
    en_convs = [c for c in convs if c["lang"] == "en" and (not characters or c["character"] in characters)]
    todo = [c for c in en_convs if c["conv_id"] not in cache]
    if limit:
        todo = todo[:limit]
    Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "a", encoding="utf-8") as f:
        for n, c in enumerate(todo, 1):
            ja = ja_by.get(c["conv_id"][:-3])
            try:
                out = llm.chat_json(build_prompt(c, ja, style))
                texts = [str(t).strip() for t in out.get("id", [])]
                rec = {"conv_id": c["conv_id"], "id": texts, "error": None}
            except Exception as e:  # noqa: BLE001
                rec = {"conv_id": c["conv_id"], "id": [], "error": str(e)[:200]}
            cache[c["conv_id"]] = rec
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            if n % 20 == 0:
                log(f"  {n}/{len(todo)}")

    out_convs, n_flag = [], 0
    for c in en_convs:
        rec = cache.get(c["conv_id"])
        if not rec:
            continue
        texts = rec["id"]
        fl = check(c, texts, style) if not rec["error"] else {-1: ["llm_error"]}
        n_flag += bool(fl)
        base = c["conv_id"][:-3]
        msgs = [{"role": m["role"], "content": texts[i] if i < len(texts) else ""} for i, m in enumerate(c["messages"])]
        out_convs.append({**{k: v for k, v in c.items() if k not in ("messages", "conv_id", "lang")},
                          "conv_id": base + "/id", "lang": "id", "source": "synthetic_reviewed",
                          "translated_from": c["conv_id"], "messages": msgs,
                          "check_flags": {str(k): v for k, v in fl.items()}, "review": "pending"})
    return out_convs, {"translated": len(out_convs), "flagged": n_flag,
                       "errors": sum(1 for c in out_convs if "-1" in c["check_flags"])}


def queue(id_convs: list[dict], en_by_id: dict[str, dict], ja_by_id: dict[str, dict],
          sample: float = 0.10, seed: int = 13) -> list[dict]:
    """Semua yang ditandai + 10% acak dari yang lolos, per karakter."""
    rnd = random.Random(seed)
    items = []
    for c in id_convs:
        flags = sorted({f for fs in c["check_flags"].values() for f in fs})
        if not flags and rnd.random() >= sample:
            continue
        en = en_by_id.get(c["translated_from"], {})
        ja = ja_by_id.get(c["translated_from"][:-3], {})
        fields, labels, helps = {}, {}, {}
        en_msgs = en.get("messages", []) if en else []
        ja_msgs = ja.get("messages", []) if ja else []
        for i, m in enumerate(c["messages"]):
            en_t = en_msgs[i]["content"] if i < len(en_msgs) else ""
            ja_t = ja_msgs[i]["content"] if i < len(ja_msgs) else ""
            mf = c["check_flags"].get(str(i), [])
            who = "Kashou (user)" if m["role"] == "user" else f"{c['character']} (assistant)"
            fields[f"msg_{i}"] = m["content"]
            labels[f"msg_{i}"] = f"{i} · {who} — ID" + (f"   ⚑ {', '.join(mf)}" if mf else "")
            helps[f"msg_{i}"] = f"EN: {en_t}" + (f"\nJA: {ja_t}" if ja_t else "")
        ctx = [{"label": "struktur", "text": ", ".join(c["check_flags"]["-1"])}] if "-1" in c["check_flags"] else []
        items.append({
            "rid": f"translation:{c['conv_id']}", "kind": "translation", "character": c["character"],
            "title": f"{c['conv_id']}", "flags": flags or ["random_sample"], "context": ctx, "audio": None,
            "fields": fields, "labels": labels, "field_help": helps, "options": {}, "ref": {"conv_id": c["conv_id"]},
        })
    return items


def add_user_noise(convs: list[dict], ratio: float = 0.2, seed: int = 5, id_style: dict | None = None) -> int:
    """±20% user turn dibuat seperti ketikan chat nyata (huruf kecil, singkatan, tanpa tanda baca)."""
    st = (id_style if id_style is not None else load_config("id_style.json")).get("user_turn_noise", {})
    abbrev = {}
    for k, v in st.get("abbrev", {}).items():
        for src in k.split("/"):
            abbrev[src.strip()] = v.split("/")[0].strip()
    rnd = random.Random(seed)
    n = 0
    for c in convs:
        if c.get("lang") != "id":
            continue
        for m in c["messages"]:
            if m["role"] != "user" or rnd.random() >= ratio:
                continue
            t = m["content"].lower() if st.get("lowercase", True) else m["content"]
            for src, dst in abbrev.items():
                t = re.sub(rf"\b{re.escape(src.lower())}\b", dst, t)
            if st.get("drop_punctuation", True):
                t = re.sub(r"[.!,;:]+", "", t).strip()
            m["content"], m["noised"] = t, True
            n += 1
    return n
