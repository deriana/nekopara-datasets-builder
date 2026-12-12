"""Hitung ulang metrik run lama setelah aturan skor berubah (tanpa memanggil model lagi).

    python eval/rescore.py eval/outputs/<run_dir> ... --set eval/sets/context_ja.jsonl [--set ...]

Membaca outputs.jsonl, menilai ulang tiap jawaban dengan run_eval.score_reply memakai `expect` dari file set,
menulis ulang outputs.jsonl + summary.json, dan memperbarui baris run itu di eval/results.csv.
"""
import argparse
import csv
import importlib.util
import json
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("run_eval", EVAL_DIR / "run_eval.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

METRICS = ["tag_ok", "len_ok", "lang_leak", "think_leak", "markup", "repetition", "truncated",
           "memory_ok", "relation_ok", "address_ok"]


def rescore(run_dir: Path, items: dict) -> dict:
    rows = [json.loads(l) for l in (run_dir / "outputs.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    for r in rows:
        it = items[r["item"]]
        for k in ("memory_ok", "relation_ok", "address_ok", "formal"):
            r.pop(k, None)
        r.update(ev.score_reply(r, it["lang"], it.get("expect", {}), r["persona"]))
    (run_dir / "outputs.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                           encoding="utf-8")
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    emo_rows = [r for r in rows if r.get("category") in ("emotional", "heldout")]
    summary.update({k: ev.pct(rows, k) for k in METRICS})
    summary["emo_acc"] = ev.pct(emo_rows, "emo_ok")
    summary["formal_rate"] = ev.pct(rows, "formal")
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--set", action="append", type=Path, required=True)
    a = ap.parse_args()
    items = {}
    for s in a.set:
        for line in s.read_text(encoding="utf-8").splitlines():
            if line.strip():
                it = json.loads(line)
                items[it["id"]] = it
    new = {}
    for d in a.runs:
        s = rescore(d, items)
        new[s["run_id"]] = s
        print(d.name, {k: s[k] for k in ("memory_ok", "relation_ok", "address_ok", "len_ok")})
    path = EVAL_DIR / "results.csv"
    with open(path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    for r in rows:
        if r["run_id"] in new:
            r.update({k: ("" if v is None else v) for k, v in new[r["run_id"]].items() if k in fields})
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
