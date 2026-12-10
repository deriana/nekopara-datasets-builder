"""Validasi dataset percakapan — gagal keras (docs/EVAL_PLAN_BASE_MODEL.md Langkah 1, guide §12)."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .common import EMOTIONS, jaccard, norm_for_dedup

FEMININE_END = re.compile(r"(わよ|のよ|かしら|だわ)[。！？!?…〜ー♪]*$")
JA_SCRIPT = re.compile(r"[぀-ヿ一-鿿]")
SOURCES = {"script", "authored", "synthetic_reviewed"}
SPLITS = {"train", "validation", "test"}


def validate(convs: list[dict], index_ids: dict[str, int] | None = None, min_len: int = 8,
             max_len: int = 120, leak_jaccard: float = 0.3, balance_max: float = 1.5,
             multiturn_min: float = 0.30, name_policy: str = "user") -> dict:
    """index_ids: utterance_id -> urutan global (dari script_index) untuk cek jejak & urutan."""
    errors: dict[str, list[str]] = defaultdict(list)
    warnings: dict[str, list[str]] = defaultdict(list)
    seen: dict[tuple, str] = {}
    scene_splits: dict[str, set] = defaultdict(set)

    for c in convs:
        cid = c.get("conv_id", "?")
        msgs = c.get("messages") or []
        # skema
        for f in ("conv_id", "character", "lang", "source", "messages"):
            if f not in c:
                errors["schema_missing_field"].append(f"{cid}:{f}")
        if c.get("source") not in SOURCES:
            errors["schema_source"].append(cid)
        if c.get("emotion") is not None and c["emotion"] not in EMOTIONS:
            errors["schema_emotion"].append(cid)
        # emotions: satu label per giliran assistant (tag emosi di depan tiap jawaban saat training)
        if c.get("emotions") is not None:
            emos = c["emotions"]
            n_asst = sum(1 for m in msgs if m.get("role") == "assistant")
            if (not isinstance(emos, list) or len(emos) != n_asst or any(e not in EMOTIONS for e in emos)
                    or (c.get("emotion") is not None and emos and emos[-1] != c["emotion"])):
                errors["schema_emotions"].append(cid)
        if c.get("split") is not None and c["split"] not in SPLITS:
            errors["schema_split"].append(cid)
        if not msgs or msgs[0]["role"] != "user" or msgs[-1]["role"] != "assistant":
            errors["turn_order"].append(cid)
        if any(a["role"] == b["role"] for a, b in zip(msgs, msgs[1:])):
            errors["turn_alternation"].append(cid)
        # konten
        users = [m["content"] for m in msgs if m["role"] == "user"]
        assts = [m["content"] for m in msgs if m["role"] == "assistant"]
        # Batas panjang (guide §6) diukur pada teks Jepang; EN/ID adalah terjemahan baris yang sama dan secara
        # alami 2–3x lebih panjang dalam karakter -> hanya batas atas longgar.
        lo, hi = (min_len, max_len) if c.get("lang") == "ja" else (1, max_len * 4)
        if any(not (lo <= len(a) <= hi) for a in assts):
            errors["assistant_length"].append(cid)
        if c.get("lang") == "ja":
            if any(norm_for_dedup(t) and not JA_SCRIPT.search(t) for t in users + assts):
                errors["lang_mismatch"].append(cid)
            if c.get("source") in ("script", "authored") and any(FEMININE_END.search(u) for u in users):
                errors["user_feminine_ending"].append(cid)
            if name_policy != "keep" and any("嘉祥" in a for a in assts):
                (errors if name_policy in ("drop", "user") else warnings)["assistant_mentions_kashou"].append(cid)
        if c.get("source") != "script" and any(jaccard(u, a) >= leak_jaccard for u, a in zip(users, assts)):
            errors["answer_leak"].append(cid)
        if c.get("is_adult_scene"):
            errors["adult_scene"].append(cid)
        if c.get("context_dependent"):
            warnings["context_dependent_review"].append(cid)
        # duplikat
        k = (c.get("character"), c.get("lang"), norm_for_dedup(" ".join(m["content"] for m in msgs)))
        if k in seen:
            errors["duplicate"].append(f"{cid}=={seen[k]}")
        else:
            seen[k] = cid
        # jejak ke naskah
        if index_ids is not None and c.get("source") == "script":
            pos = [index_ids.get(u) for u in c.get("utterance_ids", [])]
            if any(p is None for p in pos):
                errors["utterance_missing_in_index"].append(cid)
            elif pos != sorted(pos):
                errors["utterance_order"].append(cid)
        if c.get("scene_id") and c.get("split"):
            scene_splits[c["scene_id"]].add(c["split"])

    for sid, sp in scene_splits.items():
        if len(sp) > 1:
            errors["scene_split_leak"].append(sid)

    per_char = Counter(c["character"] for c in convs if c.get("lang") == "ja")
    if per_char:
        ratio = max(per_char.values()) / max(1, min(per_char.values()))
        if ratio > balance_max:
            warnings["character_balance"].append(f"rasio {ratio:.2f} > {balance_max}: {dict(per_char)}")
    mt = sum(1 for c in convs if sum(m["role"] == "assistant" for m in c["messages"]) >= 2)
    mt_ratio = mt / len(convs) if convs else 0
    if mt_ratio < multiturn_min:
        warnings["multi_turn_ratio"].append(f"{mt_ratio:.2%} < {multiturn_min:.0%}")

    return {
        "ok": not errors,
        "n": len(convs),
        "errors": {k: {"count": len(v), "examples": v[:5]} for k, v in errors.items()},
        "warnings": {k: {"count": len(v), "examples": v[:5]} for k, v in warnings.items()},
    }
