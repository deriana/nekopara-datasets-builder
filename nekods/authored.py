"""Percakapan authored (ditulis sendiri, bukan naskah) untuk menyeimbangkan karakter, multi-turn, dan emosi.

File: config/authored/<karakter>.jsonl — satu baris = satu percakapan, JA + EN sekaligus:

    {"id": "vanilla-a001", "character": "vanilla", "split": "train", "status": "draft", "note": "",
     "turns": [{"user": {"ja": "...", "en": "..."}, "emo": "NEUTRAL", "reply": {"ja": "...", "en": "..."}}, ...]}

status: draft (belum direview) | ok (disetujui) | rejected. Hanya `ok` yang digabung ke dataset (`merge`).
Bukan teks naskah, jadi boleh di-commit. `{user}` = nama pengguna (diganti aplikasi).
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from .common import CONFIG, EMOTIONS, SUGGESTIVE_RE, jaccard
from .review import KEEP_BUTTONS

AUTHORED_DIR = CONFIG / "authored"
STATUSES = ("draft", "ok", "rejected")
JA_RE = re.compile(r"[぀-ヿ一-鿿]")
FEMININE_END = re.compile(r"(わよ|のよ|かしら|だわ)[。！？!?…〜ー♪]*$")
JA_MIN, JA_MAX = 8, 120
LEAK_JACCARD = 0.3  # = validate.validate(leak_jaccard)


def load(directory: Path = AUTHORED_DIR) -> list[dict]:
    rows = []
    for p in sorted(Path(directory).glob("*.jsonl")):
        rows += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows


def save(rows: list[dict], directory: Path = AUTHORED_DIR) -> None:
    """Tulis kembali per karakter, urutan dipertahankan."""
    by = {}
    for r in rows:
        by.setdefault(r["character"], []).append(r)
    Path(directory).mkdir(parents=True, exist_ok=True)
    for ch, rs in by.items():
        (Path(directory) / f"{ch}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rs), encoding="utf-8")


def problems(row: dict) -> list[str]:
    """Cek format dan aturan dataset sebelum direview/digabung."""
    out = []
    if row.get("status", "draft") not in STATUSES:
        out.append("status")
    if row.get("split") not in ("train", "validation", "test"):
        out.append("split")
    turns = row.get("turns") or []
    if not turns:
        out.append("no_turns")
    for i, t in enumerate(turns):
        if t.get("emo") not in EMOTIONS:
            out.append(f"t{i}:emo")
        for side in ("user", "reply"):
            ja, en = (t.get(side) or {}).get("ja", ""), (t.get(side) or {}).get("en", "")
            if not ja.strip() or not en.strip():
                out.append(f"t{i}:{side}_empty")
                continue
            if not JA_RE.search(ja) or JA_RE.search(en):
                out.append(f"t{i}:{side}_lang")
            if SUGGESTIVE_RE.search(ja) or SUGGESTIVE_RE.search(en):
                out.append(f"t{i}:{side}_suggestive")
        reply_ja = (t.get("reply") or {}).get("ja", "")
        if reply_ja and not JA_MIN <= len(reply_ja) <= JA_MAX:
            out.append(f"t{i}:reply_length")
        if FEMININE_END.search((t.get("user") or {}).get("ja", "")):
            out.append(f"t{i}:user_feminine")
        for lang in ("ja", "en"):  # sama dengan validate: jawaban tidak boleh menggemakan ucapan user
            u, a = (t.get("user") or {}).get(lang, ""), (t.get("reply") or {}).get(lang, "")
            if u and a and jaccard(u, a) >= LEAK_JACCARD:
                out.append(f"t{i}:answer_leak_{lang}")
    return out


def to_convs(rows: list[dict], statuses: tuple[str, ...] = ("ok",)) -> list[dict]:
    """Baris authored → percakapan JA + kembaran EN dengan skema conversations.jsonl."""
    out = []
    for r in rows:
        if r.get("status", "draft") not in statuses:
            continue
        emos = [t["emo"] for t in r["turns"]]
        for lang in ("ja", "en"):
            msgs = []
            for t in r["turns"]:
                msgs.append({"role": "user", "content": t["user"][lang]})
                msgs.append({"role": "assistant", "content": t["reply"][lang]})
            cid = f"authored/{r['id']}" + ("" if lang == "ja" else "/en")
            out.append({
                "conv_id": cid, "character": r["character"], "lang": lang, "source": "authored",
                "scene_id": f"authored/{r['id']}", "utterance_ids": [], "messages": msgs,
                "n_exchanges": len(r["turns"]), "emotion": emos[-1], "emotions": emos, "emotion_source": "authored",
                "context_dependent": False, "mentions_protagonist_name": False, "is_adult_scene": False,
                "persona_ver": "1", "split": r["split"], "review": "ok", "reviewed_by": "user",
            })
    return out


def merge(convs: list[dict], rows: list[dict]) -> tuple[list[dict], dict]:
    """Ganti semua percakapan authored di dataset dengan yang berstatus ok saat ini (idempoten)."""
    kept = [c for c in convs if c.get("source") != "authored"]
    bad = {r["id"]: p for r in rows if r.get("status") == "ok" and (p := problems(r))}
    add = to_convs([r for r in rows if r["id"] not in bad])
    return kept + add, {"removed_old": len(convs) - len(kept), "added": len(add), "skipped_problems": bad}


def queue(rows: list[dict], statuses: tuple[str, ...] = ("draft",)) -> list[dict]:
    """Halaman review Y/N: teks EN (bahasa yang dibaca pemilik) + tag emosi per giliran."""
    items = []
    for r in rows:
        if r.get("status", "draft") not in statuses:
            continue
        ctx = []
        for t in r["turns"]:
            ctx.append({"label": "▶ kamu (user)", "text": t["user"]["en"]})
            ctx.append({"label": f"▶ {r['character']} [{t['emo']}]", "text": t["reply"]["en"]})
        flags = problems(r) or [r["split"]]
        items.append({
            "rid": f"authored:{r['id']}", "kind": "authored", "character": r["character"],
            "title": f"{r['character']} · {len(r['turns'])} pertukaran · {r['id']}" + (f" · {r['note']}" if r.get("note") else ""),
            "flags": flags, "context": ctx, "audio": None,
            "fields": {"keep": "ya"}, "options": {}, "buttons": KEEP_BUTTONS, "ref": {"id": r["id"]},
        })
    return items


def to_text(rows: list[dict], statuses: tuple[str, ...] = ("draft",)) -> str:
    """Isian ringkas review authored: tiap percakapan EN (+JA rujukan), satu baris `ok:` diisi Y atau N."""
    lines = ["# Review authored — isi baris 'ok:' dengan Y (pakai) atau N (buang). Boleh tambah catatan setelahnya,",
             "# mis. 'ok: N terlalu kaku'. Baris kosong = belum diputuskan. Simpan lalu bilang 'sudah'.", ""]
    n = 0
    for r in rows:
        if r.get("status", "draft") not in statuses:
            continue
        n += 1
        lines.append(f"#{n}  {r['character']}   [{r['id']}]")
        for t in r["turns"]:
            lines.append(f"  kamu: {t['user']['en']}")
            lines.append(f"  {r['character']} [{t['emo']}]: {t['reply']['en']}")
            lines.append(f"      JA: {t['reply']['ja']}")
        lines += ["ok: ", ""]
    return "\n".join(lines)


def from_text(text: str) -> dict:
    """Isian ringkas -> keputusan {authored:<id>: {status, note}} (format sama dengan ekspor halaman review)."""
    dec, rid = {}, None
    for line in text.splitlines():
        m = re.match(r"#\d+\s.*\[([^\]]+)\]\s*$", line)
        if m:
            rid = m.group(1)
        elif line.lower().startswith("ok:") and rid:
            v = line.split(":", 1)[1].strip()
            if v[:1].upper() in ("Y", "N"):
                dec[f"authored:{rid}"] = {"status": "accept" if v[:1].upper() == "Y" else "reject",
                                          "note": v[1:].strip()}
            rid = None
    return dec


def apply(rows: list[dict], decisions: dict) -> dict:
    cnt = Counter()
    for r in rows:
        d = decisions.get(f"authored:{r['id']}")
        if not d:
            continue
        r["status"] = "ok" if d["status"] in ("accept", "edit") else "rejected"
        if d.get("note"):
            r["note"] = d["note"]
        cnt[r["status"]] += 1
    return dict(cnt)


def stats(rows: list[dict]) -> dict:
    return {
        "per_char_status": {ch: dict(Counter(r.get("status", "draft") for r in rows if r["character"] == ch))
                            for ch in sorted({r["character"] for r in rows})},
        "emotions": dict(Counter(t["emo"] for r in rows for t in r["turns"]).most_common()),
        "multi_turn": round(sum(len(r["turns"]) >= 2 for r in rows) / max(len(rows), 1), 3),
        "problems": {r["id"]: p for r in rows if (p := problems(r))},
    }
