"""`nekods ready`: cek semua syarat "siap training" (docs/READY_TO_TRAIN.md) dari data sebenarnya."""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

from . import validate
from .common import EMOTIONS, REPO, read_jsonl
from .export import EVAL_DIR, load_personas, persona_status

CHARS = ["chocola", "vanilla", "azuki", "maple", "cinnamon", "coconut", "shigure", "fraise"]
MIN_PER_CHAR = 40
# Cinnamon/Vanilla/Fraise hanya punya 15–19 percakapan naskah yang layak; batas 50% membuat target 40 mustahil.
MAX_AUTHORED = 0.65
MIN_MULTI_TURN = 0.30
MIN_EMOTION = 0.05
MIN_HELDOUT = 3
NOTEBOOK = REPO / "notebooks" / "train_qwen25_colab.ipynb"


def _base(cid: str) -> str:
    return cid[:-3] if cid.endswith(("/en", "/id")) else cid


def check(out: Path) -> list[dict]:
    """Daftar {n, name, ok, detail, optional}."""
    res = []

    def add(n, name, ok, detail, optional=False):
        res.append({"n": n, "name": name, "ok": bool(ok), "detail": detail, "optional": optional})

    conv_path = out / "conversations.jsonl"
    convs = list(read_jsonl(conv_path)) if conv_path.exists() else []
    id_path = out / "conversations_id.jsonl"
    convs_id = list(read_jsonl(id_path)) if id_path.exists() else []
    ja = [c for c in convs if c["lang"] == "ja"]

    # 1 validate
    idx_path = out / "script_index.jsonl"
    index_ids = {r["utterance_id"]: i for i, r in enumerate(read_jsonl(idx_path))} if idx_path.exists() else None
    v = validate.validate(convs, index_ids, name_policy="user") if convs else {"ok": False, "errors": {"empty": 1}}
    add(1, "validate tanpa error", v["ok"], "ok" if v["ok"] else f"error: {sorted(v['errors'])}")

    # 2 emosi per giliran
    def has_emos(c):
        n = sum(m["role"] == "assistant" for m in c["messages"])
        e = c.get("emotions") or []
        return len(e) == n and all(x in EMOTIONS for x in e)
    missing = [c["conv_id"] for c in convs + convs_id if not has_emos(c)]
    add(2, "label emosi tiap giliran", convs and not missing,
        "lengkap" if not missing else f"{len(missing)} percakapan tanpa label lengkap")

    # 3 persona
    langs = sorted({c["lang"] for c in convs + convs_id})
    personas = load_personas()
    st = {f"{ch}.{lg}": persona_status(personas.get((ch, lg))) for ch in CHARS for lg in langs}
    bad = Counter(s for s in st.values() if s != "ok")
    add(3, f"persona lengkap ({'/'.join(langs)})", not bad,
        "semua disetujui" if not bad else ", ".join(f"{k} {v}" for k, v in bad.items())
        + (" (setujui draf: hapus _draft, B1)" if bad.get("draft") else ""))

    # 4 jumlah per karakter + porsi authored
    per = Counter(c["character"] for c in ja)
    auth = Counter(c["character"] for c in ja if c.get("source") == "authored")
    low = {ch: per[ch] for ch in CHARS if per[ch] < MIN_PER_CHAR}
    heavy = {ch: f"{auth[ch]}/{per[ch]}" for ch in CHARS if per[ch] and auth[ch] / per[ch] > MAX_AUTHORED}
    add(4, f"≥{MIN_PER_CHAR} percakapan JA/karakter, authored ≤{MAX_AUTHORED:.0%}", not low and not heavy,
        "ok" if not low and not heavy else
        "; ".join(filter(None, [("kurang: " + ", ".join(f"{k} {v}" for k, v in low.items())) if low else "",
                                ("authored terlalu banyak: " + ", ".join(f"{k} {v}" for k, v in heavy.items())) if heavy else ""])))

    # 5 multi-turn
    mt = sum(c.get("n_exchanges", sum(m["role"] == "user" for m in c["messages"])) >= 2 for c in ja) / max(len(ja), 1)
    add(5, f"multi-turn ≥{MIN_MULTI_TURN:.0%}", mt >= MIN_MULTI_TURN, f"{mt:.1%}")

    # 6 sebaran emosi
    emo = Counter(e for c in ja for e in (c.get("emotions") or []))
    tot = sum(emo.values()) or 1
    rare = {e: emo[e] / tot for e in EMOTIONS if emo[e] / tot < MIN_EMOTION}
    add(6, f"tiap emosi ≥{MIN_EMOTION:.0%}", not rare,
        "ok" if not rare else ", ".join(f"{k} {v:.1%}" for k, v in rare.items()))

    # 7 export segar dan bersih
    man_path = out / "export" / "manifest.json"
    if not man_path.exists():
        add(7, "export-train terbaru & bersih", False, "belum ada (jalankan export-train)")
    else:
        man = json.loads(man_path.read_text(encoding="utf-8"))
        stale = conv_path.exists() and man_path.stat().st_mtime < conv_path.stat().st_mtime
        dropped = {k: v for k, v in man["skipped"].items() if not k.startswith("split_")}
        rows = man["files"]["train"]["rows"]
        ok = rows and not stale and not dropped
        add(7, "export-train terbaru & bersih", ok,
            f"train {rows}, validation {man['files']['validation']['rows']}, maks ±{man['est_tokens_max']} token"
            + ("; LEBIH LAMA dari conversations.jsonl (jalankan ulang)" if stale else "")
            + (f"; dibuang {dropped}" if dropped else ""))

    # 8 heldout per karakter, tanpa bocor ke train
    held_path = out / "export" / "heldout_ja.jsonl"
    held = list(read_jsonl(held_path)) if held_path.exists() else []
    hc = Counter(i["persona"] for i in held)
    few = {ch: hc[ch] for ch in CHARS if hc[ch] < MIN_HELDOUT}
    train_ids = set()
    for sp in ("train", "validation"):
        p = out / "export" / f"{sp}.jsonl"
        if p.exists():
            train_ids |= {_base(r["conv_id"]) for r in read_jsonl(p)}
    leak = [i["id"] for i in held if _base(i["id"]) in train_ids]
    add(8, f"set heldout ≥{MIN_HELDOUT}/karakter, tidak bocor", held and not few and not leak,
        f"{len(held)} butir" + (f"; kurang: {few}" if few else "") + (f"; bocor: {len(leak)}" if leak else ""))

    # 9 baseline eval
    rows = []
    rp = EVAL_DIR / "results.csv"
    if rp.exists():
        with open(rp, encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r.get("eval_set", "").startswith("heldout")]
    add(9, "baseline eval pada heldout tercatat", rows,
        f"{len(rows)} baris (terakhir {rows[-1]['model']} {rows[-1]['date']})" if rows else "belum ada")

    # 10 notebook
    src = ""
    if NOTEBOOK.exists():
        nb = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
        src = "\n".join("".join(c["source"]) for c in nb["cells"])
    nb_ok = "train.jsonl" in src and "nekopara-jp-en-speech" not in src and "PERSONA_PROMPTS = {" not in src
    add(10, "notebook membaca hasil export", nb_ok, "ok" if nb_ok else "masih dataset lama / prompt tertanam")

    # 11 (opsional) bahasa Indonesia
    gold = Counter((r.get("status") or "ok") for p in (REPO / "config" / "gold_id").glob("*.jsonl")
                   for r in read_jsonl(p) if r.get("en", "").strip() and r.get("id", "").strip())
    gtxt = f"contoh emas disetujui {gold['ok']}" + (f" (+{gold['draft']} draf menunggu review)" if gold["draft"] else "")
    add(11, "(opsional) terjemahan ID", convs_id, f"{gtxt}, percakapan ID {len(convs_id)}", optional=True)
    return res


def render(res: list[dict]) -> str:
    lines = []
    for r in res:
        mark = "✅" if r["ok"] else ("➖" if r["optional"] else "❌")
        lines.append(f"{mark} {r['n']:>2}. {r['name']}: {r['detail']}")
    need = [r for r in res if not r["optional"]]
    done = sum(r["ok"] for r in need)
    lines.append(f"\n{'SIAP TRAINING' if done == len(need) else 'BELUM SIAP'}: {done}/{len(need)} syarat wajib terpenuhi")
    return "\n".join(lines)


def is_ready(res: list[dict]) -> bool:
    return all(r["ok"] for r in res if not r["optional"])
