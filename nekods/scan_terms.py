"""Riset panggilan: siapa memanggil siapa dengan apa, kata ganti diri, panggilan ke protagonis.

Mengisi docs/RELATIONS_WORKSHEET.md dengan bukti: jumlah kemunculan + contoh baris + lokasi + text_en.
Keluaran berisi kutipan naskah -> tulis ke folder yang di-.gitignore (default dataset/).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .common import load_config

SUFFIXES = ["お姉ちゃん", "姉さん", "ちゃん", "さん", "さま", "様", "くん", "君", "姉", "先輩", ""]
FIRST_PERSON = ["わたくし", "わたし", "私", "あたし", "アタシ", "ボク", "僕", "ぼく", "俺", "オレ", "うち", "ウチ", "自分"]
PROTAGONIST_ADDRESS = ["ご主人様", "ご主人さま", "ご主人", "兄様", "兄さま", "お兄様", "お兄ちゃん", "兄さん", "お兄さん",
                       "嘉祥さん", "嘉祥様", "嘉祥", "店長", "旦那様"]
EN_ADDRESS = re.compile(r"\b(Master|Big Brother|Brother|Onii-?chan|Nii-?sama|Nii-?san|Mr\.? Kashou|Kashou)\b", re.I)
EN_HONORIFIC = re.compile(r"\b([A-Z][a-z]+)-(chan|san|sama|kun|nee)\b")


def _names(speakers_cfg: dict) -> dict[str, list[str]]:
    return {c: sorted(a, key=len, reverse=True) for c, a in speakers_cfg.get("aliases", {}).items()}


def scan(records: list[dict], speakers_cfg: dict | None = None, max_examples: int = 3) -> dict:
    cfg = speakers_cfg if speakers_cfg is not None else load_config("speakers.json")
    names = _names(cfg)
    chars = list(names)
    calls: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    first_person: dict[str, Counter] = defaultdict(Counter)
    addr_prot: dict[str, Counter] = defaultdict(Counter)
    en_addr: dict[str, Counter] = defaultdict(Counter)
    en_hon: dict[str, Counter] = defaultdict(Counter)
    examples: dict[str, list] = defaultdict(list)
    vols: dict[str, set] = defaultdict(set)

    def ex(k: str, r: dict):
        if len(examples[k]) < max_examples:
            examples[k].append({"loc": r["utterance_id"], "jp": r["text_jp"], "en": r["text_en"]})
        vols[k].add(r["vol"])

    for r in records:
        sp = r["char"]
        if r["kind"] != "speech" or sp in ("other", "narration") or r.get("is_adult_scene"):
            continue
        jp, en = r["text_jp"], r["text_en"]
        for tgt in chars:
            if tgt == sp:
                continue
            for alias in names[tgt]:
                for suf in SUFFIXES:
                    term = alias + suf
                    if term in jp:
                        calls[sp][tgt][term] += 1
                        ex(f"{sp}->{tgt}:{term}", r)
                        break
                else:
                    continue
                break
        for fp in FIRST_PERSON:
            if fp in jp:
                first_person[sp][fp] += 1
                ex(f"{sp}:self:{fp}", r)
                break
        own = names.get(sp, [])
        if any(jp.startswith(o) or f"{o}は" in jp or f"{o}も" in jp for o in own):
            first_person[sp]["(nama sendiri)"] += 1
        for a in PROTAGONIST_ADDRESS:
            if a in jp:
                addr_prot[sp][a] += 1
                ex(f"{sp}->protagonist:{a}", r)
                break
        for m in EN_ADDRESS.findall(en or ""):
            en_addr[sp][m] += 1
        for nm, hon in EN_HONORIFIC.findall(en or ""):
            en_hon[sp][f"{nm}-{hon}"] += 1

    return {
        "calls": {s: {t: dict(c.most_common()) for t, c in d.items()} for s, d in calls.items()},
        "first_person": {s: dict(c.most_common()) for s, c in first_person.items()},
        "address_protagonist": {s: dict(c.most_common()) for s, c in addr_prot.items()},
        "en_address": {s: dict(c.most_common()) for s, c in en_addr.items()},
        "en_honorifics": {s: dict(c.most_common()) for s, c in en_hon.items()},
        "examples": examples,
        "volumes": {k: sorted(v) for k, v in vols.items()},
    }


def to_markdown(res: dict, min_count: int = 1) -> str:
    out = ["# Hasil pindai panggilan (LOKAL — berisi kutipan naskah, jangan di-commit)\n",
           "Angka = jumlah baris. `(jarang)` bila ≤ 2. Contoh: lokasi `vol/scn/adegan/baris`.\n"]

    def fmt(counter: dict) -> str:
        return ", ".join(f"`{k}` {v}{' (jarang)' if v <= 2 else ''}" for k, v in counter.items() if v >= min_count) or "-"

    def exs(prefix: str) -> list[str]:
        lines = []
        for k, items in res["examples"].items():
            if k.startswith(prefix):
                vol = ",".join(res["volumes"].get(k, []))
                for it in items:
                    lines.append(f"  - `{k.split(':', 1)[-1]}` [{vol}] `{it['loc']}` — {it['jp']}  /  _{it['en']}_")
        return lines

    speakers = sorted(set(res["calls"]) | set(res["first_person"]) | set(res["address_protagonist"]))
    for sp in speakers:
        out.append(f"\n## {sp}\n")
        out.append(f"- **Kata ganti diri:** {fmt(res['first_person'].get(sp, {}))}")
        out += exs(f"{sp}:self:")
        out.append(f"- **Ke protagonis (JA):** {fmt(res['address_protagonist'].get(sp, {}))}")
        out.append(f"- **Ke protagonis (EN resmi):** {fmt(res['en_address'].get(sp, {}))}")
        out += exs(f"{sp}->protagonist:")
        out.append(f"- **Honorifik di EN resmi:** {fmt(res['en_honorifics'].get(sp, {}))}")
        for tgt, c in sorted(res["calls"].get(sp, {}).items()):
            out.append(f"- **→ {tgt}:** {fmt(c)}")
            out += exs(f"{sp}->{tgt}:")
    return "\n".join(out) + "\n"
