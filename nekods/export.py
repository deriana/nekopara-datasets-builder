"""Ekspor percakapan bersih → file training (format `messages` untuk SFT).

- System prompt dirakit dengan fungsi yang SAMA dengan eval (`eval/run_eval.py`: compile_system_prompt,
  mode relasi dynamic), jadi model dilatih dengan prompt yang identik dengan yang dipakai saat eval/aplikasi.
- Setiap jawaban karakter diawali tag emosi giliran itu: `[HAPPY] ...` (dari field `emotions`).
- `{user}` dibiarkan apa adanya; aplikasi menggantinya dengan nama pengguna saat runtime.
- Contoh few-shot persona TIDAK ikut (hanya untuk eval model dasar).
- Split `test` tidak pernah diekspor (dipakai set eval).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from .common import EMOTIONS, REPO

EVAL_DIR = REPO / "eval"
PERSONA_DIR = EVAL_DIR / "personas"
EXPORT_SPLITS = ("train", "validation")
MAX_SEQ_LENGTH = 1024  # sama dengan notebook (Colab T4)
_JA = re.compile(r"[぀-ヿ一-鿿＀-￯]")

_run_eval = None


def run_eval():
    """Modul eval/run_eval.py (bukan paket) — dimuat dari path agar prompt-nya satu sumber."""
    global _run_eval
    if _run_eval is None:
        spec = importlib.util.spec_from_file_location("nekods_run_eval", EVAL_DIR / "run_eval.py")
        _run_eval = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_run_eval)
    return _run_eval


def persona_status(p: dict | None) -> str:
    """ok | draft | todo | missing. Persona `todo` (template kosong) tidak boleh dipakai training."""
    if p is None:
        return "missing"
    if not (p.get("role") and p.get("personality") and p.get("first_person") and p.get("address_user_as")):
        return "todo"
    if p.get("_todo") or p.get("_draft"):
        return "draft"
    return "ok"


def load_personas(persona_dir: Path = PERSONA_DIR) -> dict[tuple[str, str], dict]:
    out = {}
    for path in sorted(persona_dir.glob("*.*.json")):
        char, lang = path.stem.split(".", 1)
        out[(char, lang)] = json.loads(path.read_text(encoding="utf-8"))
    return out


def est_tokens(text: str) -> int:
    """Perkiraan token Qwen2.5 yang sengaja berlebih: aksara Jepang ±1 token/huruf, lainnya ±1 token/3 huruf."""
    ja = len(_JA.findall(text))
    return ja + (len(text) - ja + 2) // 3


def to_example(conv: dict, persona: dict) -> dict:
    ev = run_eval()
    msgs = conv["messages"]
    users = [m for m in msgs if m["role"] == "user"]
    context = "\n".join(m["content"] for m in msgs[-ev.CONTEXT_TURNS:])
    system = ev.compile_system_prompt(persona, None, "dynamic", context)
    emos = conv.get("emotions") or []
    out, k = [{"role": "system", "content": system}], 0
    for m in msgs:
        if m["role"] == "assistant":
            out.append({"role": "assistant", "content": f"[{emos[k]}] {m['content']}"})
            k += 1
        else:
            out.append({"role": "user", "content": m["content"]})
    n_tok = sum(est_tokens(m["content"]) + 4 for m in out)
    return {"conv_id": conv["conv_id"], "character": conv["character"], "lang": conv["lang"],
            "source": conv.get("source"), "split": conv["split"], "n_user": len(users),
            "est_tokens": n_tok, "messages": out}


def heldout_item(conv: dict) -> dict:
    """Butir eval dari split test: riwayat (jawaban lama diberi tag seperti saat training) → giliran terakhir
    dijawab model; kunci = emosi giliran terakhir. Berisi teks naskah → hanya lokal (dataset/, tidak di-commit)."""
    emos = conv["emotions"]
    hist, k = [], 0
    for m in conv["messages"][:-1]:
        if m["role"] == "assistant":
            hist.append({"role": "assistant", "content": f"[{emos[k]}] {m['content']}"})
            k += 1
        else:
            hist.append({"role": "user", "content": m["content"]})
    return {"id": conv["conv_id"], "lang": conv["lang"], "category": "heldout", "persona": conv["character"],
            "messages": hist, "memory": None,
            "expect": {"emotion_any_of": [emos[-1]], "max_sentences": 3},
            "reference": conv["messages"][-1]["content"]}


def translation_usable(conv: dict) -> bool:
    """Terjemahan (`source` synthetic_reviewed): boleh dipakai bila sudah diterima/diedit pemilik di
    review/translation.html, atau lolos semua cek otomatis. Yang ditandai cek tetapi belum direview tidak dipakai —
    termasuk sebagai butir heldout."""
    if conv.get("source") != "synthetic_reviewed":
        return True
    if conv.get("review") in ("accepted", "edited"):
        return True
    return not conv.get("check_flags")


def export(convs: list[dict], out_dir: Path, personas: dict | None = None,
           max_tokens: int = MAX_SEQ_LENGTH, allow_draft: bool = True) -> dict:
    personas = load_personas() if personas is None else personas
    rows = defaultdict(list)
    skipped = Counter()
    persona_use = defaultdict(Counter)
    heldout = defaultdict(list)
    for c in convs:
        if not translation_usable(c):
            skipped["translation_unreviewed"] += 1
            continue
        split = c.get("split")
        emos = c.get("emotions")
        n_asst = sum(m["role"] == "assistant" for m in c["messages"])
        has_emos = bool(emos) and len(emos) == n_asst and all(e in EMOTIONS for e in emos)
        if split == "test" and has_emos:
            heldout[c["lang"]].append(heldout_item(c))
        if split not in EXPORT_SPLITS:
            skipped[f"split_{split}"] += 1
            continue
        if not has_emos:
            skipped["no_emotions"] += 1
            continue
        p = personas.get((c["character"], c["lang"]))
        st = persona_status(p)
        persona_use[st][f"{c['character']}.{c['lang']}"] += 1
        if st in ("missing", "todo") or (st == "draft" and not allow_draft):
            skipped[f"persona_{st}"] += 1
            continue
        ex = to_example(c, p)
        if ex["est_tokens"] > max_tokens:
            skipped["too_long"] += 1
            continue
        rows[split].append(ex)

    out_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for split in EXPORT_SPLITS:
        path = out_dir / f"{split}.jsonl"
        data = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows[split])
        path.write_text(data, encoding="utf-8")
        files[split] = {"rows": len(rows[split]), "sha256": hashlib.sha256(data.encode("utf-8")).hexdigest()}
    # prompt dasar per karakter.bahasa untuk inferensi/demo (blok relasi tanpa konteks = baris panggilan saja)
    ev = run_eval()
    prompts = {f"{ch}.{lg}": ev.compile_system_prompt(p, None, "dynamic", "")
               for (ch, lg), p in sorted(personas.items()) if persona_status(p) in ("ok", "draft")}
    (out_dir / "system_prompts.json").write_text(json.dumps(prompts, ensure_ascii=False, indent=1), encoding="utf-8")
    for lang, items in heldout.items():
        (out_dir / f"heldout_{lang}.jsonl").write_text(
            "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8")
    every = rows["train"] + rows["validation"]
    emo = Counter(m["content"][1:m["content"].index("]")] for r in every for m in r["messages"]
                  if m["role"] == "assistant")
    manifest = {
        "files": files,
        "heldout": {lang: len(items) for lang, items in heldout.items()},
        "max_tokens": max_tokens,
        "skipped": dict(skipped),
        "per_char_lang": dict(Counter(f"{r['character']}.{r['lang']}" for r in every)),
        "per_source": dict(Counter(r["source"] for r in every)),
        "multi_turn": round(sum(r["n_user"] >= 2 for r in every) / max(len(every), 1), 3),
        "emotions": dict(emo.most_common()),
        "est_tokens_max": max((r["est_tokens"] for r in every), default=0),
        "persona_status": {k: dict(v) for k, v in persona_use.items()},
        "relations_mode": "dynamic",
        "user_placeholder": "{user}",
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest
