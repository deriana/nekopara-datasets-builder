"""Banding buta dua model: pasangkan jawaban untuk butir yang sama, acak A/B, pemilik memilih di halaman review.

    python eval/compare.py build --a <run_dir_model1> <run_dir_model1_lain>... --b <run_dir_model2>... \
        --sets eval/sets/context_ja.jsonl dataset/chat_v2/export/heldout_ja.jsonl ... --n 60
    python eval/compare.py score --decisions <decisions_compare_....json>

`build` memasangkan baris outputs.jsonl berdasarkan (persona, item) dari run dir --a[i] dan --b[i], membuang pasangan
yang jawabannya identik, mengambil sampel acak seimbang per karakter, lalu menulis dataset/chat_v2/review/compare.html
dan kunci A/B di eval/outputs/compare_key_<id>.json (lokal; halaman tidak menyebut nama model).
`score` menghitung menang/seri/kalah per model dari keputusan yang diekspor halaman itu.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
REPO = EVAL_DIR.parent
sys.path.insert(0, str(REPO))
from nekods import review  # noqa: E402

PICK = {"field": "pick", "choices": [
    {"value": "A", "label": "A lebih baik (A)", "key": "a", "status": "accept", "cls": "b-ok"},
    {"value": "B", "label": "B lebih baik (B)", "key": "b", "status": "reject", "cls": "b-bad"},
    {"value": "=", "label": "Sama saja (S)", "key": "s", "status": "edit", "cls": ""}]}


def load_rows(run_dir: Path) -> tuple[str, dict]:
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    rows = {}
    for line in (run_dir / "outputs.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        rows[(r["persona"], r["item"])] = r
    return summary["model"], rows


def build(a_dirs: list[Path], b_dirs: list[Path], sets: list[Path], n: int, seed: int) -> Path:
    assert len(a_dirs) == len(b_dirs), "--a dan --b harus berpasangan"
    items = {}
    for s in sets:
        for line in s.read_text(encoding="utf-8").splitlines():
            if line.strip():
                it = json.loads(line)
                items[it["id"]] = it
    pairs, models = [], set()
    for da, db in zip(a_dirs, b_dirs):
        ma, ra = load_rows(da)
        mb, rb = load_rows(db)
        models |= {ma, mb}
        for key in sorted(set(ra) & set(rb)):
            if ra[key]["content"].strip() != rb[key]["content"].strip() and key[1] in items:
                pairs.append((key, ma, ra[key]["content"], mb, rb[key]["content"]))
    assert len(models) == 2, f"butuh tepat 2 model, dapat {models}"
    rnd = random.Random(seed)
    by_char = defaultdict(list)
    for p in pairs:
        by_char[p[0][0]].append(p)
    for v in by_char.values():
        rnd.shuffle(v)
    pick, i = [], 0
    while len(pick) < n and any(by_char.values()):  # seimbang per karakter
        for ch in sorted(by_char):
            if by_char[ch] and len(pick) < n:
                pick.append(by_char[ch].pop())
        i += 1
    rnd.shuffle(pick)
    qid = hashlib.sha256(json.dumps([p[0] for p in pick]).encode()).hexdigest()[:8]
    key, out_items = {}, []
    for k, ((persona, item_id), ma, ta, mb, tb) in enumerate(pick):
        flip = rnd.random() < 0.5
        left, right = ((mb, tb), (ma, ta)) if flip else ((ma, ta), (mb, tb))
        rid = f"compare:{qid}:{k}"
        key[rid] = {"A": left[0], "B": right[0], "persona": persona, "item": item_id}
        it = items[item_id]
        ctx = [{"label": "▶ kamu" if m["role"] == "user" else f"▶ {persona}", "text": m["content"]}
               for m in it["messages"]]
        if it.get("expect", {}).get("must_contain_any"):
            ctx.append({"label": "yang harus diingat", "text": " / ".join(it["expect"]["must_contain_any"])})
        ctx += [{"label": "A", "text": left[1]}, {"label": "B", "text": right[1]}]
        out_items.append({"rid": rid, "kind": "compare", "character": persona,
                          "title": f"{persona} · {it['lang']} · {it['category']} · {k + 1}/{len(pick)}",
                          "flags": [it["category"]], "context": ctx, "audio": None, "fields": {"pick": ""},
                          "options": {}, "buttons": PICK, "ref": {"item": item_id}})
    (EVAL_DIR / "outputs" / f"compare_key_{qid}.json").write_text(
        json.dumps({"models": sorted(models), "key": key}, ensure_ascii=False, indent=1), encoding="utf-8")
    out = review.write_review(out_items, REPO / "dataset/chat_v2/review/compare.html", "compare",
                              f"Banding buta — {len(out_items)} pasang (pilih jawaban yang lebih nyambung & berkarakter)")
    print(f"{len(pairs)} pasangan berbeda, {len(out_items)} ditampilkan -> {out}; kunci compare_key_{qid}.json")
    return out


QUEUE = REPO / "dataset/chat_v2/review/compare.jsonl"
TEXT = REPO / "dataset/chat_v2/review/compare_isian.txt"


def to_text(queue: Path = QUEUE, out: Path = TEXT) -> Path:
    """Versi isian ringkas halaman banding buta: tiap pasang diisi A / B / S di baris `pilih:`."""
    items = [json.loads(l) for l in queue.read_text(encoding="utf-8").splitlines() if l.strip()]
    if out.exists():  # isian lama (berisi pilihan pemilik, bahan DPO) jangan ditimpa: simpan dengan qid-nya
        import re
        old = re.search(r"\[compare:([0-9a-f]+):", out.read_text(encoding="utf-8"))
        new_q = items[0]["rid"].split(":")[1] if items else None
        if old and old.group(1) != new_q:
            out.replace(out.with_name(f"compare_isian_{old.group(1)}.txt"))
    lines = ["# Banding buta — isi baris 'pilih:' dengan A, B, atau S (sama saja). Simpan, lalu kirim file ini.",
             "# Pilih jawaban yang lebih nyambung dengan obrolan dan lebih terasa karakternya.", ""]
    for n, it in enumerate(items, 1):
        lines.append(f"#{n}  {it['title'].rsplit(' · ', 1)[0]}   [{it['rid']}]")
        for c in it["context"]:
            lines.append(f"{c['label']}: {c['text']}")
        lines += ["pilih: ", ""]
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(items)} pasang -> {out}")
    return out


def from_text(path: Path) -> dict:
    """Isian ringkas -> keputusan (format sama dengan ekspor halaman review)."""
    import re
    dec, rid = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"#\d+\s.*\[(compare:[^\]]+)\]", line)
        if m:
            rid = m.group(1)
        elif line.lower().startswith("pilih:") and rid:
            v = line.split(":", 1)[1].strip().upper()[:1]
            if v in ("A", "B", "S"):
                pick = "=" if v == "S" else v
                dec[rid] = {"status": {"A": "accept", "B": "reject", "=": "edit"}[pick], "values": {"pick": pick}}
            rid = None
    return dec


def score(decisions: Path) -> dict:
    if decisions.suffix == ".txt":
        dec = from_text(decisions)
        print(f"{len(dec)} pilihan terbaca dari isian")
    else:
        dec = json.loads(decisions.read_text(encoding="utf-8"))
        dec = dec.get("decisions", dec)
    qids = {rid.split(":")[1] for rid in dec if rid.startswith("compare:")}
    res = {}
    for qid in qids:
        k = json.loads((EVAL_DIR / "outputs" / f"compare_key_{qid}.json").read_text(encoding="utf-8"))
        win, cat = Counter(), defaultdict(Counter)
        for rid, d in dec.items():
            if not rid.startswith(f"compare:{qid}:") or rid not in k["key"]:
                continue
            v = (d.get("values") or {}).get("pick") or {"accept": "A", "reject": "B", "edit": "="}.get(d.get("status"))
            info = k["key"][rid]
            who = "seri" if v == "=" else info.get(v)
            if who:
                win[who] += 1
                cat[info["item"].split("-")[2] if info["item"].startswith("ctx-") else "heldout"][who] += 1
        total = sum(win.values())
        res[qid] = {"n": total, "menang": dict(win),
                    "win_rate": {m: round(100 * (win[m] + win["seri"] / 2) / total, 1) for m in k["models"]} if total else {},
                    "per_kategori": {c: dict(v) for c, v in cat.items()}}
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--a", nargs="+", type=Path, required=True)
    b.add_argument("--b", nargs="+", type=Path, required=True)
    b.add_argument("--sets", nargs="+", type=Path, required=True)
    b.add_argument("--n", type=int, default=60)
    b.add_argument("--seed", type=int, default=3)
    s = sub.add_parser("score", help="--decisions: JSON ekspor halaman, atau isian .txt")
    s.add_argument("--decisions", type=Path, required=True)
    sub.add_parser("text", help="tulis isian ringkas dari halaman banding buta terakhir")
    a = ap.parse_args()
    {"build": lambda: build(a.a, a.b, a.sets, a.n, a.seed), "score": lambda: score(a.decisions),
     "text": to_text}[a.cmd]()
