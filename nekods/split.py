"""Split per scene_id (atau conv_id untuk data tanpa adegan), deterministik dan bebas dependensi."""
from __future__ import annotations

import hashlib
from collections import Counter


def bucket(group: str, seed: int) -> float:
    h = hashlib.sha256(f"{seed}:{group}".encode()).digest()
    return int.from_bytes(h[:8], "big") / 2**64


def assign(convs: list[dict], ratios=(0.90, 0.05, 0.05), seed: int = 42) -> dict:
    """Isi field `split`. Satu scene_id selalu berada di satu split (semua karakter & bahasa)."""
    tr, va = ratios[0], ratios[0] + ratios[1]
    for c in convs:
        g = c.get("scene_id") or c["conv_id"]
        b = bucket(g, seed)
        c["split"] = "train" if b < tr else "validation" if b < va else "test"
    return {
        "seed": seed, "ratios": list(ratios),
        "by_split": dict(Counter(c["split"] for c in convs)),
        "by_split_char": dict(Counter(f"{c['split']}/{c['character']}" for c in convs).most_common()),
    }
