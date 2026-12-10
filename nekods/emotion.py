"""Label emosi giliran asisten terakhir dengan LLM + antrean review (guide §9)."""
from __future__ import annotations

import json
import random
from pathlib import Path

from .common import EMOTIONS, read_jsonl
from .llm import LLM

SYSTEM = (
    "You annotate a visual-novel dialogue for a desktop companion app. Choose the ONE emotion that best fits "
    "the LAST assistant line, using the earlier turns as context. Allowed labels: "
    + ", ".join(EMOTIONS) + ". Meanings: NEUTRAL=calm/plain; HAPPY=joy, excitement, affection; SHY=embarrassed, "
    "flustered, bashful; SAD=hurt, lonely, worried, apologetic; ANGRY=annoyed, sulking, scolding; CURIOUS=asking, "
    "puzzled, interested; SURPRISED=shocked, startled. Reply ONLY with JSON: "
    '{"emotion": "<LABEL>", "confidence": <1-5>, "reason": "<max 12 words>"}'
)


def base_id(conv_id: str) -> str:
    return conv_id[:-3] if conv_id.endswith("/en") else conv_id


def build_prompt(conv: dict, en_twin: dict | None) -> list[dict]:
    lines = []
    for i, m in enumerate(conv["messages"]):
        en = en_twin["messages"][i]["content"] if en_twin and i < len(en_twin["messages"]) else ""
        who = "USER (Kashou)" if m["role"] == "user" else f"ASSISTANT ({conv['character']})"
        lines.append(f"{who}: {m['content']}" + (f"\n    [EN] {en}" if en else ""))
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n".join(lines)}]


def label(convs: list[dict], llm: LLM, cache_path: Path, limit: int | None = None, log=print) -> dict:
    """Isi emotion/emotion_source/emotion_conf pada conv JA; salin ke kembaran EN. Bisa dilanjutkan (cache)."""
    cache = {r["conv_id"]: r for r in read_jsonl(cache_path)} if Path(cache_path).exists() else {}
    en_by_base = {base_id(c["conv_id"]): c for c in convs if c["lang"] == "en"}
    todo = [c for c in convs if c["lang"] == "ja" and c["conv_id"] not in cache]
    if limit:
        todo = todo[:limit]
    Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "a", encoding="utf-8") as f:
        for n, c in enumerate(todo, 1):
            try:
                out = llm.chat_json(build_prompt(c, en_by_base.get(c["conv_id"])))
                emo = str(out.get("emotion", "")).upper().strip("[] ")
                rec = {"conv_id": c["conv_id"], "emotion": emo if emo in EMOTIONS else None,
                       "confidence": int(out.get("confidence", 0) or 0), "reason": str(out.get("reason", ""))[:120]}
            except Exception as e:  # noqa: BLE001
                rec = {"conv_id": c["conv_id"], "emotion": None, "confidence": 0, "reason": f"error: {e}"[:120]}
            cache[c["conv_id"]] = rec
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            if n % 25 == 0:
                log(f"  {n}/{len(todo)}")
    for c in convs:
        rec = cache.get(base_id(c["conv_id"]))
        if rec:
            c["emotion"], c["emotion_source"] = rec["emotion"], "llm" if rec["emotion"] else "needs_relabel"
            c["emotion_conf"], c["emotion_reason"] = rec["confidence"], rec["reason"]
    ja = [c for c in convs if c["lang"] == "ja"]
    return {"labelled": sum(1 for c in ja if c.get("emotion")), "ja_total": len(ja),
            "invalid": sum(1 for c in ja if c.get("emotion_source") == "needs_relabel"),
            "low_conf": sum(1 for c in ja if 0 < (c.get("emotion_conf") or 0) <= 3)}


def queue(convs: list[dict], sample: float = 0.07, seed: int = 11) -> list[dict]:
    """Semua yang ragu (conf ≤ 3 / tidak valid) + sampel acak per karakter (5–10%)."""
    rnd = random.Random(seed)
    items = []
    for c in convs:
        if c["lang"] != "ja" or c.get("emotion_source") not in ("llm", "needs_relabel"):
            continue
        conf = c.get("emotion_conf") or 0
        flags = []
        if c.get("emotion_source") == "needs_relabel":
            flags.append("invalid_or_error")
        elif conf <= 3:
            flags.append(f"low_confidence_{conf}")
        if not flags and rnd.random() >= sample:
            continue
        ctx = [{"label": m["role"], "text": m["content"]} for m in c["messages"]]
        ctx.append({"label": "alasan LLM", "text": f"{c.get('emotion_reason', '')} (yakin {conf}/5)"})
        items.append({
            "rid": f"emotion:{c['conv_id']}", "kind": "emotion", "character": c["character"],
            "title": f"{c['conv_id']} → {c.get('emotion') or '?'}", "flags": flags or ["random_sample"],
            "context": ctx, "audio": None, "fields": {"emotion": c.get("emotion") or "NEUTRAL"},
            "options": {"emotion": EMOTIONS}, "ref": {"conv_id": c["conv_id"]},
        })
    return items
