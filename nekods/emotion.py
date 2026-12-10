"""Label emosi giliran asisten terakhir dengan LLM + antrean review (guide §9)."""
from __future__ import annotations

import json
import random
from pathlib import Path

from .common import EMOTIONS, read_jsonl
from .llm import LLM

ISSUES = ["ok", "plot", "situation", "cut", "group", "suggestive", "empty"]
SYSTEM = (
    "You annotate a visual-novel dialogue for a desktop companion app. Two tasks.\n"
    "1) Choose the ONE emotion that best fits the LAST assistant line, using the earlier turns as context. "
    "Allowed labels: " + ", ".join(EMOTIONS) + ". Meanings: NEUTRAL=calm/plain; HAPPY=joy, excitement, affection; "
    "SHY=embarrassed, flustered, bashful; SAD=hurt, lonely, worried, apologetic; ANGRY=annoyed, sulking, scolding; "
    "CURIOUS=asking, puzzled, interested; SURPRISED=shocked, startled.\n"
    "2) Decide if this exchange works as a STANDALONE chat between a user and the character, read with no game "
    "screen and no story knowledge. standalone=false if ANY of these: plot = needs story-specific knowledge "
    "(family business, a mentor, a trip, a concert, past events); situation = reacts to something only visible on "
    "screen or a physical event (spills, hugs, injuries, objects shown); cut = the first user line answers something "
    "not shown, or a line is cut off; group = the user or the character is really talking to a third person; "
    "suggestive = sexual or lewd innuendo; empty = a turn has almost no content (just a name, 'Huh?', a sound). "
    "Everyday small talk, teasing, affection, work at the cafe and feelings are fine (issue \"ok\").\n"
    'Reply ONLY with JSON: {"emotion": "<LABEL>", "confidence": <1-5>, "reason": "<max 12 words>", '
    '"standalone": true|false, "issue": "' + "|".join(ISSUES) + '"}'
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
                issue = str(out.get("issue", "")).lower().strip()
                sa = out.get("standalone")
                sa = sa if isinstance(sa, bool) else str(sa).lower() in ("true", "yes", "1") if sa is not None else None
                rec = {"conv_id": c["conv_id"], "emotion": emo if emo in EMOTIONS else None,
                       "confidence": int(out.get("confidence", 0) or 0), "reason": str(out.get("reason", ""))[:120],
                       "standalone": sa, "issue": issue if issue in ISSUES else None}
            except Exception as e:  # noqa: BLE001
                rec = {"conv_id": c["conv_id"], "emotion": None, "confidence": 0, "reason": f"error: {e}"[:120],
                       "standalone": None, "issue": None}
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
            # penilaian "bisa berdiri sendiri" (plot/situasi/terpotong/grup/sugestif/kosong) — dipakai `prune`
            c["standalone"], c["standalone_issue"] = rec.get("standalone"), rec.get("issue")
    ja = [c for c in convs if c["lang"] == "ja"]
    issues = {}
    for c in ja:
        if c.get("standalone") is False:
            issues[c.get("standalone_issue") or "?"] = issues.get(c.get("standalone_issue") or "?", 0) + 1
    return {"labelled": sum(1 for c in ja if c.get("emotion")), "ja_total": len(ja),
            "invalid": sum(1 for c in ja if c.get("emotion_source") == "needs_relabel"),
            "low_conf": sum(1 for c in ja if 0 < (c.get("emotion_conf") or 0) <= 3),
            "not_standalone": sum(1 for c in ja if c.get("standalone") is False), "not_standalone_by_issue": issues}


def prune(convs: list[dict], issues: set[str] | None = None) -> tuple[list[dict], dict]:
    """Buang percakapan JA yang dinilai LLM tidak bisa berdiri sendiri (standalone=False), beserta kembaran
    EN/ID-nya. `issues`: hanya buang alasan tertentu (default semua)."""
    drop = {c["conv_id"] for c in convs if c["lang"] == "ja" and c.get("standalone") is False
            and (not issues or (c.get("standalone_issue") or "?") in issues)}
    keep = [c for c in convs if base_id(c["conv_id"]).removesuffix("/id") not in drop]
    by_issue: dict[str, int] = {}
    for c in convs:
        if c["conv_id"] in drop:
            k = c.get("standalone_issue") or "?"
            by_issue[k] = by_issue.get(k, 0) + 1
    return keep, {"dropped_ja": len(drop), "dropped_total": len(convs) - len(keep), "by_issue": by_issue,
                  "kept": len(keep)}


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
