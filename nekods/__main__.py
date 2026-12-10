"""CLI: python -m nekods <perintah>. Urutan lengkap di docs/RUN_ON_PC.md."""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from . import conversations, emotion, report, review, scan_terms, script_index, split, translate, validate
from .common import CONFIG, load_config, read_jsonl, write_jsonl
from .llm import LLM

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


REVIEW_KINDS = ["conversation", "adult", "address", "song", "emotion", "translation"]


def _review_path(a, kind: str) -> Path:
    return a.out / "review" / f"{kind}.html"


def _llm(a) -> LLM:
    return LLM(url=a.url, model=a.model, api=a.api, temperature=a.temperature)


def cmd_review(a):
    kinds = REVIEW_KINDS if a.kind == "all" else [a.kind]
    for kind in kinds:
        if kind == "conversation":
            items = review.conversation_queue(list(read_jsonl(a.out / "conversations.jsonl")), sample=a.sample)
        elif kind in ("adult", "song"):
            recs = list(read_jsonl(a.out / "script_index.jsonl"))
            if kind == "adult":
                meta = json.loads((a.out / "index_meta.json").read_text(encoding="utf-8"))
                items = review.adult_queue(recs, meta["adult"]["keyword_hits_not_flagged"])
            else:
                items = review.song_queue(recs)
        elif kind == "address":
            scan = json.loads((a.out / "address_terms.json").read_text(encoding="utf-8"))
            items = review.address_queue(scan, load_config("relations.json"), min_count=a.min_count)
        elif kind == "emotion":
            items = emotion.queue(list(read_jsonl(a.out / "conversations.jsonl")), sample=a.sample or 0.07)
        else:
            id_path = a.out / "conversations_id.jsonl"
            if not id_path.exists():
                print("  (lewati translation: jalankan translate-id dulu)")
                continue
            convs = list(read_jsonl(a.out / "conversations.jsonl"))
            items = translate.queue(list(read_jsonl(id_path)),
                                    {c["conv_id"]: c for c in convs if c["lang"] == "en"},
                                    {c["conv_id"]: c for c in convs if c["lang"] == "ja"}, sample=a.sample or 0.10)
        if not items:
            print(f"  {kind}: tidak ada item")
            continue
        out = review.write_review(items, _review_path(a, kind), kind, f"Review {kind} — {len(items)} item")
        print(f"  {kind}: {len(items)} item -> {out}")


def cmd_label_emotions(a):
    path = a.out / "conversations.jsonl"
    convs = list(read_jsonl(path))
    stats = emotion.label(convs, _llm(a), a.out / "cache" / "emotion_cache.jsonl", limit=a.limit)
    write_jsonl(path, convs)
    items = emotion.queue(convs)
    review.write_review(items, _review_path(a, "emotion"), "emotion", f"Review emosi — {len(items)} item")
    print(json.dumps(stats, ensure_ascii=False), f"\nreview: {_review_path(a, 'emotion')} ({len(items)} item)")


def cmd_translate(a):
    convs = list(read_jsonl(a.out / "conversations.jsonl"))
    chars = a.chars.split(",") if a.chars else None
    id_convs, stats = translate.translate(convs, _llm(a), a.out / "cache" / "translate_cache.jsonl",
                                          characters=chars, limit=a.limit)
    write_jsonl(a.out / "conversations_id.jsonl", id_convs)
    items = translate.queue(id_convs, {c["conv_id"]: c for c in convs if c["lang"] == "en"},
                            {c["conv_id"]: c for c in convs if c["lang"] == "ja"})
    review.write_review(items, _review_path(a, "translation"), "translation", f"Review terjemahan ID — {len(items)} item")
    print(json.dumps(stats, ensure_ascii=False), f"\nreview: {_review_path(a, 'translation')} ({len(items)} item)")


def cmd_vol3_audio(a):
    from . import vol3_audio
    idx = a.out / "script_index.jsonl"
    recs = [r for r in read_jsonl(idx) if r["vol"] == "vol3"] if idx.exists() else None
    voice_dirs = [Path(v) for v in a.voice_dir] if a.voice_dir else None
    rows, stats = vol3_audio.audit(a.raw, a.vol3_out, voice_dirs, recs)
    if not rows:
        sys.exit("tidak ada data: periksa --raw (asr_cache.json, voice/) dan --vol3-out (matched_report.json)")
    rdir = a.out / "review"
    write_jsonl(rdir / "vol3_audio_audit.jsonl", rows)
    _dump(rdir / "vol3_audio_stats.json", stats)
    items = vol3_audio.queue(rows, rdir / "audio_vol3", matched_sample=a.sample, copy_audio=not a.no_copy)
    review.write_review(items, _review_path(a, "vol3_audio"), "vol3_audio", f"Review audio Vol. 3 — {len(items)} item")
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    print(f"review: {_review_path(a, 'vol3_audio')} ({len(items)} item)")


def cmd_speech(a):
    from . import speech
    opts = speech.SpeechOptions(min_align=a.min_align, use_librosa=not a.no_librosa)
    idx = a.index or (a.out / "script_index.jsonl")
    stats = speech.run(a.parquet, a.out / "speech", idx if Path(idx).exists() else None, opts,
                       review_sample=a.sample, write_audio=not a.no_audio)
    items = list(read_jsonl(a.out / "speech" / "review" / "queue_speech.jsonl"))
    html = review.write_review(items, a.out / "speech" / "review" / "speech.html", "speech",
                               f"Review speech — {len(items)} item")
    print(json.dumps({k: stats[k] for k in ("rows", "index_used", "librosa_used", "flags_total",
                                             "excluded_by_reason", "split", "review_queue")}, ensure_ascii=False, indent=1))
    print(f"review: {html}")


def _append_lines(path: Path, lines: list[str], header: str) -> int:
    existing = set(script_index.read_lines_config(path))
    new = [l for l in lines if l not in existing]
    if new:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"\n# {header}\n" + "\n".join(new) + "\n")
    return len(new)


def cmd_apply(a):
    raw = json.loads(Path(a.decisions).read_text(encoding="utf-8"))
    kind, dec = raw.get("kind"), raw.get("decisions", raw)
    kind = {"address": "address_term", "song": "song_line", "adult_scene": "adult"}.get(kind, kind)
    print(f"{kind}: {review.summarize(dec)}")
    stamp = f"dari review {kind} {Path(a.decisions).name}"
    if kind in ("conversation", "emotion"):
        path = a.out / "conversations.jsonl"
        convs, cnt = review.apply_conversations(list(read_jsonl(path)), dec)
        write_jsonl(path, convs)
        print(cnt)
    elif kind == "translation":
        path = a.out / "conversations_id.jsonl"
        convs, cnt = review.apply_conversations(list(read_jsonl(path)), dec)
        if a.noise:
            cnt["user_noised"] = translate.add_user_noise([c for c in convs if c.get("review")], a.noise)
        for c in convs:  # hanya yang sudah direview yang boleh dipakai training
            c["usable"] = bool(c.get("review"))
        write_jsonl(path, convs)
        print(cnt, f"usable={sum(c['usable'] for c in convs)}")
    elif kind == "adult":
        res = review.apply_adult(dec)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        if a.write_config:
            print("ditambahkan:", _append_lines(CONFIG / "adult_scenes.txt", res["add_to_adult_scenes"], stamp),
                  "-> jalankan ulang `index` dan `build`")
    elif kind == "song_line":
        items = review.load_queue(_review_path(a, "song").with_suffix(".jsonl"))
        res = review.apply_song(dec, items)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        if a.write_config:
            print("ditambahkan:", _append_lines(CONFIG / "song_lines.txt", res["add_to_song_lines"], stamp),
                  "-> jalankan ulang `index` dan `build`")
    elif kind == "address_term":
        items = review.load_queue(_review_path(a, "address").with_suffix(".jsonl"))
        rel_path = CONFIG / "relations.json"
        rel, applied = review.apply_address(dec, items, json.loads(rel_path.read_text(encoding="utf-8")))
        print(f"{len(applied)} entri relasi")
        if a.write_config:
            rel_path.with_suffix(".json.bak").write_text(rel_path.read_text(encoding="utf-8"), encoding="utf-8")
            rel_path.write_text(json.dumps(rel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"-> {rel_path} diperbarui (cadangan .bak)")
        else:
            _dump(a.out / "review" / "relations_suggested.json", rel)
            print(f"-> usulan di {a.out / 'review' / 'relations_suggested.json'} (pakai --write-config untuk menulis)")
    elif kind == "vol3_audio":
        from . import vol3_audio
        items = review.load_queue(_review_path(a, "vol3_audio").with_suffix(".jsonl"))
        res = vol3_audio.apply(dec, items)
        out = a.out / "review" / "vol3_audio_overrides.json"
        old = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        old.update(res)
        _dump(out, old)
        from collections import Counter
        print(f"{len(res)} keputusan -> {out}", dict(Counter(v["label"] for v in res.values())))
    elif kind == "speech":
        from . import speech
        print(speech.apply_decisions(a.out / "speech", dec))
    else:
        sys.exit(f"jenis keputusan tidak dikenal: {kind}")


def _add_llm_args(p):
    p.add_argument("--url", default="http://localhost:11434", help="Ollama atau server OpenAI-compatible")
    p.add_argument("--model", required=True, help="pakai model yang jelas lebih kuat dari kandidat brain")
    p.add_argument("--api", choices=["ollama", "openai"], default="ollama")
    p.add_argument("--temperature", type=float, default=0.2)
    p.add_argument("--limit", type=int, help="uji coba: proses N item saja")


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

    p = sub.add_parser("review", help="buat halaman HTML review (lokal) untuk item yang meragukan")
    p.add_argument("--kind", choices=REVIEW_KINDS + ["all"], default="all")
    p.add_argument("--sample", type=float, default=0.0, help="porsi sampel acak dari item yang tidak ditandai")
    p.add_argument("--min-count", type=int, default=1, help="address: varian dengan kemunculan minimal ini")
    p.set_defaults(fn=cmd_review)

    p = sub.add_parser("label-emotions", help="label emosi via LLM + review/emotion.html")
    _add_llm_args(p)
    p.set_defaults(fn=cmd_label_emotions)

    p = sub.add_parser("translate-id", help="terjemahan EN->ID sehari-hari + cek + review/translation.html")
    _add_llm_args(p)
    p.add_argument("--chars", help="batasi karakter, mis. chocola,vanilla")
    p.set_defaults(fn=cmd_translate)

    p = sub.add_parser("apply-review", help="terapkan keputusan yang diekspor dari halaman review")
    p.add_argument("--decisions", required=True, type=Path)
    p.add_argument("--write-config", action="store_true", help="tulis ke config/ (adult_scenes, song_lines, relations)")
    p.add_argument("--noise", type=float, default=0.0, help="translation: porsi user turn dibuat seperti ketikan chat (mis. 0.2)")
    p.set_defaults(fn=cmd_apply)

    p = sub.add_parser("speech", help="perbaiki dataset speech (parquet HF lama): flag, trim/loudness, split, review audio")
    p.add_argument("--parquet", nargs="+", required=True, type=Path, help="shard parquet speech lama")
    p.add_argument("--index", type=Path, help="script_index.jsonl (default: <out>/script_index.jsonl bila ada)")
    p.add_argument("--min-align", type=float, default=0.8)
    p.add_argument("--sample", type=float, default=0.05, help="sampel acak baris bersih per penutur untuk review")
    p.add_argument("--no-librosa", action="store_true", help="lewati analisis pitch (cepat; deteksi nyanyian hanya dari teks)")
    p.add_argument("--no-audio", action="store_true", help="jangan salin audio ke halaman review")
    p.set_defaults(fn=cmd_speech)

    p = sub.add_parser("vol3-audio", help="audit ogg Vol. 3 yang tak tertranskrip/tak terpasang + review audio")
    p.add_argument("--raw", required=True, type=Path, help="folder _raw_dump vol3 (asr_cache.json, voice/, update/)")
    p.add_argument("--vol3-out", required=True, type=Path, help="folder gpt_sovits vol3 lama (matched_report.json, needs_review.json)")
    p.add_argument("--voice-dir", action="append", help="folder ogg tambahan (bisa berulang)")
    p.add_argument("--sample", type=float, default=0.02, help="sampel acak dari yang sudah matched")
    p.add_argument("--no-copy", action="store_true", help="jangan salin audio ke review/audio_vol3")
    p.set_defaults(fn=cmd_vol3_audio)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
