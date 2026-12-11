"""Kandidat naskah tambahan dari aturan build yang dilonggarkan (docs/IMPROVEMENT_PLAN.md P3.1).

Build ulang dengan `grup_keep_named` (pembuka Kashou menyebut nama target) + `narration_gap=1` (satu baris narasi
di sela giliran boleh), lalu ambil HANYA percakapan yang tidak berbagi satu ucapan pun dengan kandidat lama
(dipakai maupun dibuang review). Dataset lama tidak disentuh; kandidat ditulis ke `<out>/rescue/candidates.jsonl`
(teks naskah -> lokal) dan menunggu review isi + label emosi sebelum digabung.
"""
from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path

from . import conversations
from .common import EMOTIONS, read_jsonl
from .review import KEEP_BUTTONS

# porsi split kandidat baru (hash conv_id -> stabil). test lebih besar dari 5% supaya heldout ikut bertambah (P2).
SPLIT_RATIOS = (("train", 0.85), ("validation", 0.05), ("test", 0.10))

RESCUE_OPTS = dict(grup_keep_named=True, narration_gap=1)


def known_utterances(out: Path) -> set[str]:
    seen = set()
    for name in ("conversations_before_review.jsonl", "conversations.jsonl"):
        p = out / name
        if p.exists():
            for c in read_jsonl(p):
                seen.update(c.get("utterance_ids") or [])
    return seen


def candidates(records: list[dict], known: set[str], base: conversations.Options | None = None) -> tuple[list[dict], dict]:
    base = base or conversations.Options()
    opts = conversations.Options(**{**base.__dict__, **RESCUE_OPTS})
    convs, st = conversations.build(records, opts=opts)
    ja_new = {c["conv_id"] for c in convs if c["lang"] == "ja" and not (set(c["utterance_ids"]) & known)}
    out = []
    for c in convs:
        base_id = c["conv_id"][:-3] if c["conv_id"].endswith("/en") else c["conv_id"]
        if base_id not in ja_new:
            continue
        sid, target, k = base_id.rsplit("/", 2)
        new_id = f"{sid}/{target}/r{k}" + ("/en" if c["lang"] == "en" else "")
        out.append({**c, "conv_id": new_id, "rescue": "grup_named+narasi1", "review": "pending"})
    stats = {"candidates_ja": len(ja_new),
             "per_char": dict(Counter(c["character"] for c in out if c["lang"] == "ja").most_common()),
             "en_twins": sum(c["lang"] == "en" for c in out),
             "drops": {k: v for k, v in st["drops"].items() if k.startswith("grup")}}
    return out, stats


def _base(cid: str) -> str:
    return cid[:-3] if cid.endswith("/en") else cid


def split_of(base_id: str) -> str:
    x = int(hashlib.sha256(base_id.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    acc = 0.0
    for name, r in SPLIT_RATIOS:
        acc += r
        if x <= acc:
            return name
    return "train"


def scene_splits(convs: list[dict]) -> dict[str, str]:
    """scene_id -> split yang sudah dipakai percakapan lama (split dibagi per adegan; validate: scene_split_leak)."""
    return {c["scene_id"]: c["split"] for c in convs if c.get("scene_id") and c.get("split")}


def assign_splits(cands: list[dict], existing: dict[str, str]) -> int:
    """Kandidat ikut split adegannya bila adegan itu sudah punya percakapan; adegan baru dibagi lewat hash scene_id."""
    n = 0
    for c in cands:
        if c.get("review") not in ("claude_ok", "ok"):
            continue
        new = existing.get(c["scene_id"]) or split_of(c["scene_id"])
        n += new != c.get("split")
        c["split"] = new
    return n


def apply_labels(cands: list[dict], labels: dict) -> dict:
    """Review isi + label emosi oleh Claude. labels: {conv_id JA: {"keep": bool, "emos": [...], "reason": str}}.
    Kembaran EN mengikuti keputusan JA."""
    cnt = Counter()
    for c in cands:
        lab = labels.get(_base(c["conv_id"]))
        if not lab:
            continue
        n_asst = sum(m["role"] == "assistant" for m in c["messages"])
        if lab["keep"]:
            emos = lab["emos"]
            assert len(emos) == n_asst and all(e in EMOTIONS for e in emos), (c["conv_id"], emos)
            c.update(review="claude_ok", emotions=list(emos), emotion=emos[-1], emotion_source="claude",
                     split=split_of(c["scene_id"]))  # merge() menyelaraskan lagi dengan split adegan yang sudah ada
        else:
            c.update(review="claude_drop", drop_reason=lab.get("reason", ""))
        cnt[f"{c['lang']}_{c['review']}"] += 1
    return dict(cnt)


def queue(cands: list[dict]) -> list[dict]:
    """Halaman review Y/N untuk pemilik: kandidat yang lolos review Claude, teks EN + JA + label emosi."""
    en = {_base(c["conv_id"]): c for c in cands if c["lang"] == "en"}
    items = []
    for c in cands:
        if c["lang"] != "ja" or c.get("review") != "claude_ok":
            continue
        e, k, ctx = en.get(c["conv_id"]), 0, []
        for i, m in enumerate(c["messages"]):
            en_t = e["messages"][i]["content"] if e else ""
            if m["role"] == "user":
                ctx.append({"label": "▶ Kashou (user)", "text": f"{en_t}\n{m['content']}"})
            else:
                ctx.append({"label": f"▶ {c['character']} [{c['emotions'][k]}]", "text": f"{en_t}\n{m['content']}"})
                k += 1
        items.append({
            "rid": f"rescue:{c['conv_id']}", "kind": "rescue", "character": c["character"],
            "title": f"{c['character']} · {c['n_exchanges']} pertukaran · {c['split']} · {c['conv_id'][-30:]}",
            "flags": [c["rescue"]] + ([] if e else ["en_missing"]), "context": ctx, "audio": None,
            "fields": {"keep": "ya"}, "options": {}, "buttons": KEEP_BUTTONS, "ref": {"conv_id": c["conv_id"]},
        })
    return items


def apply(cands: list[dict], decisions: dict) -> dict:
    cnt = Counter()
    for c in cands:
        d = decisions.get(f"rescue:{_base(c['conv_id'])}")
        if not d or c.get("review") != "claude_ok":
            continue
        c["review"] = "ok" if d["status"] in ("accept", "edit") else "rejected"
        if d.get("note"):
            c["note"] = d["note"]
        cnt[f"{c['lang']}_{c['review']}"] += 1
    return dict(cnt)


def merge(convs: list[dict], cands: list[dict]) -> tuple[list[dict], dict]:
    """Tambahkan kandidat berstatus ok (JA + kembaran EN) ke dataset; idempoten (conv_id yang sudah ada dilewati)."""
    have = {c["conv_id"] for c in convs}
    assign_splits(cands, scene_splits([c for c in convs if not c.get("rescue")]))
    add = [{**{k: v for k, v in c.items() if k not in ("review", "drop_reason")},
            "review": "ok", "reviewed_by": "claude+pemilik"}
           for c in cands if c.get("review") == "ok" and c["conv_id"] not in have]
    # kandidat yang sudah tergabung sebelumnya ikut diselaraskan (split adegan)
    by_id = {c["conv_id"]: c for c in cands}
    for c in convs:
        if c.get("rescue") and c["conv_id"] in by_id:
            c["split"] = by_id[c["conv_id"]]["split"]
    return convs + add, {"added": len(add), "per_char": dict(Counter(c["character"] for c in add if c["lang"] == "ja"))}
