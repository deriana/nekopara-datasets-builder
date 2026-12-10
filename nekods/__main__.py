"""CLI: python -m nekods <perintah>. Urutan lengkap di docs/RUN_ON_PC.md."""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from . import conversations, report, scan_terms, script_index, split, validate
from .common import read_jsonl, write_jsonl

DEFAULT_OUT = Path("dataset/chat_v2")


def _dirs(values: list[str]) -> list[tuple[str, Path]]:
    out = []
    for v in values:
        if "=" not in v:
            sys.exit(f"--scn harus berbentuk VOL=PATH, mis. vol1=D:/nekopara/vol1/scn (dapat: {v})")
        vol, p = v.split("=", 1)
        if not Path(p).is_dir():
            sys.exit(f"Folder tidak ada: {p}")
        out.append((vol, Path(p)))
    return out


def _dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def cmd_inspect(a):
    rep = script_index.inspect(_dirs(a.scn), a.out / "inspect", a.scenes_per_vol)
    print(json.dumps({k: rep[k] for k in ("speaker_belum_dipetakan", "baris_tanpa_voice_per_penutur", "hipotesis_kashou")},
                     ensure_ascii=False, indent=2))
    print(f"\nLaporan lengkap + dump adegan: {a.out / 'inspect'}")


def cmd_index(a):
    recs, meta = script_index.build_index(_dirs(a.scn))
    n = write_jsonl(a.out / "script_index.jsonl", recs)
    _dump(a.out / "index_meta.json", meta)
    print(f"{n} baris -> {a.out / 'script_index.jsonl'}")
    print(json.dumps(meta["counts"], ensure_ascii=False, indent=2))
    if meta["adult"]["keyword_hits_not_flagged"]:
        print(f"REVIEW: {len(meta['adult']['keyword_hits_not_flagged'])} adegan kena kata kunci dewasa tapi belum di adult_scenes.txt")


def cmd_scan_terms(a):
    recs = list(read_jsonl(a.out / "script_index.jsonl"))
    res = scan_terms.scan(recs, max_examples=a.examples)
    _dump(a.out / "address_terms.json", res)
    (a.out / "address_terms.md").write_text(scan_terms.to_markdown(res), encoding="utf-8")
    print(f"-> {a.out / 'address_terms.md'} (isi lembar docs/RELATIONS_WORKSHEET.md dari sini)")


def cmd_build(a):
    recs = list(read_jsonl(a.out / "script_index.jsonl"))
    opts = conversations.Options(min_len=a.min_len, max_len=a.max_len, max_exchanges=a.max_exchanges,
                                 narration_gap=a.narration_gap, name_policy=a.name_policy, build_en=not a.no_en)
    convs, stats = conversations.build(recs, opts=opts)
    sstats = split.assign(convs, seed=a.seed)
    write_jsonl(a.out / "conversations.jsonl", convs)
    _dump(a.out / "build_stats.json", {"conversations": stats, "split": sstats})
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print(json.dumps(sstats["by_split"], ensure_ascii=False))


def cmd_validate(a):
    convs = list(read_jsonl(a.out / "conversations.jsonl"))
    idx_path = a.out / "script_index.jsonl"
    index_ids = {r["utterance_id"]: i for i, r in enumerate(read_jsonl(idx_path))} if idx_path.exists() else None
    res = validate.validate(convs, index_ids, name_policy=a.name_policy)
    _dump(a.out / "validation.json", res)
    print(json.dumps(res, ensure_ascii=False, indent=2)[:4000])
    meta = json.loads((a.out / "index_meta.json").read_text(encoding="utf-8")) if (a.out / "index_meta.json").exists() else {}
    stats = json.loads((a.out / "build_stats.json").read_text(encoding="utf-8")) if (a.out / "build_stats.json").exists() else {}
    (a.out / "build_report.md").write_text(
        report.render(meta, stats.get("conversations", {}), stats.get("split", {}), res, convs), encoding="utf-8")
    print(f"\nLaporan: {a.out / 'build_report.md'}")
    sys.exit(0 if res["ok"] else 1)


def cmd_sample(a):
    convs = [c for c in read_jsonl(a.out / "conversations.jsonl") if c["lang"] == a.lang]
    rnd = random.Random(a.seed)
    lines = []
    for ch in sorted({c["character"] for c in convs}):
        pool = [c for c in convs if c["character"] == ch]
        lines.append(f"\n## {ch} ({len(pool)})\n")
        for c in rnd.sample(pool, min(a.n, len(pool))):
            flags = [f for f in ("context_dependent", "mentions_protagonist_name") if c.get(f)]
            lines.append(f"### {c['conv_id']} {flags or ''}")
            lines += [f"- **{m['role']}**: {m['content']}" for m in c["messages"]]
            lines.append("- catatan review: ")
    out = a.out / f"sample_{a.lang}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"-> {out}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m nekods", description=__doc__)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"folder keluaran (default {DEFAULT_OUT}, di-.gitignore)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("inspect", help="Langkah 0: dump adegan mentah + statistik penutur")
    p.add_argument("--scn", nargs="+", required=True, metavar="VOL=PATH")
    p.add_argument("--scenes-per-vol", type=int, default=1)
    p.set_defaults(fn=cmd_inspect)

    p = sub.add_parser("index", help="ekspor script_index.jsonl (semua baris, tanpa filter)")
    p.add_argument("--scn", nargs="+", required=True, metavar="VOL=PATH")
    p.set_defaults(fn=cmd_index)

    p = sub.add_parser("scan-terms", help="riset panggilan / kata ganti -> address_terms.md")
    p.add_argument("--examples", type=int, default=3)
    p.set_defaults(fn=cmd_scan_terms)

    p = sub.add_parser("build", help="script_index -> conversations.jsonl (+ split)")
    p.add_argument("--min-len", type=int, default=8)
    p.add_argument("--max-len", type=int, default=120)
    p.add_argument("--max-exchanges", type=int, default=6)
    p.add_argument("--narration-gap", type=int, default=0, help="jumlah narasi yang boleh disela tanpa memutus jendela")
    p.add_argument("--name-policy", choices=["replace", "drop", "keep"], default="replace")
    p.add_argument("--no-en", action="store_true", help="jangan bangun versi EN dari text_en")
    p.add_argument("--seed", type=int, default=42)
    p.set_defaults(fn=cmd_build)

    p = sub.add_parser("validate", help="validasi gagal-keras + build_report.md")
    p.add_argument("--name-policy", choices=["replace", "drop", "keep"], default="replace")
    p.set_defaults(fn=cmd_validate)

    p = sub.add_parser("sample", help="sampel acak per karakter untuk dibaca manual")
    p.add_argument("--n", type=int, default=20)
    p.add_argument("--lang", default="ja")
    p.add_argument("--seed", type=int, default=7)
    p.set_defaults(fn=cmd_sample)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
