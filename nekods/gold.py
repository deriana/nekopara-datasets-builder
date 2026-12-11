"""Contoh emas terjemahan EN -> ID (`config/gold_id/<karakter>.jsonl`): cek, halaman review, terapkan keputusan.

Baris: {"en", "id", "sumber", "ja"?, "status": "draft|ok|rejected", "_by"?}. Baris tanpa `status` dianggap
ditulis pemilik (ok). Penerjemah (`translate.gold_examples`) hanya memakai baris ok — draf Claude baru dipakai
setelah disetujui/diedit pemilik lewat review/gold_id.html. File berisi kalimat EN asli game -> di-.gitignore.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from .common import CONFIG, read_jsonl
from .translate import GENERIC_EN_ADDRESS, Style

GOLD_DIR = CONFIG / "gold_id"
CHARS = ["chocola", "vanilla", "azuki", "maple", "cinnamon", "coconut", "shigure", "fraise"]


def status(r: dict) -> str:
    return r.get("status") or "ok"


def load(gold_dir: Path = GOLD_DIR) -> dict[str, list[dict]]:
    return {p.stem: [r for r in read_jsonl(p) if str(r.get("en", "")).strip() and str(r.get("id", "")).strip()]
            for p in sorted(gold_dir.glob("*.jsonl"))}


def save(rows: dict[str, list[dict]], gold_dir: Path = GOLD_DIR) -> None:
    for ch, rs in rows.items():
        (gold_dir / f"{ch}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rs),
                                              encoding="utf-8")


def problems(ch: str, r: dict, style: Style) -> list[str]:
    """Cek ringan yang sama semangatnya dengan cek terjemahan: kata baku, 'Anda', panggilan ke user hilang."""
    out, idt = [], r["id"]
    if style.char(ch).get("slang_level", 1) >= 1 and style.formal_hits(idt):
        out.append("formal:" + ",".join(style.formal_hits(idt)))
    if re.search(r"\bAnda\b", idt):
        out.append("anda")
    addr = style.get(ch, "address_user", "id")
    if addr and GENERIC_EN_ADDRESS.search(r["en"]) and addr.lower() not in idt.lower():
        out.append(f"address_missing:{addr}")
    if "{user}" in r["en"] and "{user}" not in idt:
        out.append("user_placeholder_hilang")
    return out


def queue(rows: dict[str, list[dict]], style: Style | None = None, statuses: tuple[str, ...] = ("draft",)) -> list[dict]:
    style = style or Style()
    items = []
    for ch in sorted(rows, key=lambda c: CHARS.index(c) if c in CHARS else 99):
        for i, r in enumerate(rows[ch]):
            if status(r) not in statuses:
                continue
            ctx = [{"label": "kartu gaya ID", "text": style.card(ch)}] if i == 0 else []
            items.append({
                "rid": f"gold_id:{ch}:{r.get('sumber') or i}", "kind": "gold_id", "character": ch,
                "title": f"{ch} · {i + 1}/{len(rows[ch])}", "flags": problems(ch, r, style) or ["draft"],
                "context": ctx, "audio": None,
                "fields": {"id": r["id"]}, "labels": {"id": "terjemahan ID (edit bila perlu)"},
                "field_help": {"id": f"EN: {r['en']}" + (f"\nJA: {r['ja']}" if r.get("ja") else "")},
                "options": {}, "ref": {"character": ch, "sumber": r.get("sumber"), "index": i},
            })
    return items


def apply(rows: dict[str, list[dict]], decisions: dict, stamp: str = "") -> dict:
    cnt = Counter()
    for ch, rs in rows.items():
        for i, r in enumerate(rs):
            d = decisions.get(f"gold_id:{ch}:{r.get('sumber') or i}")
            if not d:
                continue
            if d["status"] == "reject":
                r["status"] = "rejected"
            else:
                new = (d.get("values") or {}).get("id")
                if d["status"] == "edit" and new and new.strip() and new.strip() != r["id"]:
                    r["id"] = new.strip()
                    cnt["edited"] += 1
                r["status"] = "ok"
            if d.get("note"):
                r["note"] = d["note"]
            if stamp:
                r["_review"] = stamp
            cnt[r["status"]] += 1
    return dict(cnt)


def stats(rows: dict[str, list[dict]]) -> dict:
    return {ch: dict(Counter(status(r) for r in rs)) for ch, rs in rows.items()}
