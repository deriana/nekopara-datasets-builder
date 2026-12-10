"""build_report.md — statistik tanpa kutipan naskah (boleh di-commit)."""
from __future__ import annotations

from collections import Counter

STYLE_MARKERS = {  # penanda dari audit PDF 05; maple & fraise dikoreksi dari scan-terms 2026-12-10
    "chocola": ["にゃ"], "maple": ["あたし", "嘉祥"], "shigure": ["兄様"], "coconut": ["お兄ちゃん"],
    "azuki": ["あたし", "アタシ", "わよ"], "cinnamon": ["ですよ"], "fraise": ["兄さん"], "vanilla": [],
}
# Angka dataset lama hanya sebanding untuk penanda yang sama dengan audit (maple/fraise diganti -> tidak ada).
OLD_DATASET = {"chocola": 17.5, "shigure": 24.9, "coconut": 16.4, "azuki": 10.2, "cinnamon": 32.6}


def style_coverage(convs: list[dict]) -> dict:
    out = {}
    for ch, marks in STYLE_MARKERS.items():
        assts = [m["content"] for c in convs if c["character"] == ch and c["lang"] == "ja"
                 for m in c["messages"] if m["role"] == "assistant"]
        if assts and marks:
            out[ch] = round(100 * sum(any(k in a for k in marks) for a in assts) / len(assts), 1)
    return out


def render(index_meta: dict, conv_stats: dict, split_stats: dict, validation: dict, convs: list[dict]) -> str:
    L = ["# Build report — dataset percakapan\n", "_Statistik saja, tanpa kutipan naskah._\n"]
    c = index_meta.get("counts", {})
    L += ["## Indeks naskah", f"- Baris: {c.get('records')}", f"- Per volume: {c.get('by_vol')}",
          f"- Per jenis: {c.get('by_kind')}", f"- Per penutur: {c.get('by_char')}",
          f"- File gagal parse: {len(index_meta.get('errors', []))}",
          f"- Adegan dewasa: {index_meta.get('adult', {}).get('adult_scenes')} / {index_meta.get('adult', {}).get('scenes')}; "
          f"kena kata kunci tapi belum ditandai (review): {len(index_meta.get('adult', {}).get('keyword_hits_not_flagged', []))}", ""]
    L += ["## Percakapan", f"- Total: {conv_stats.get('conversations')}",
          f"- Per karakter/bahasa: {conv_stats.get('by_char_lang')}",
          f"- Proporsi multi-turn (≥2 pertukaran): {conv_stats.get('multi_turn_ratio')}",
          f"- Perlu review konteks (deiksis): {conv_stats.get('context_dependent')}",
          f"- Masih menyebut nama protagonis: {conv_stats.get('mentions_protagonist_name')}",
          f"- Dibuang per alasan: {conv_stats.get('drops')}", f"- Opsi: {conv_stats.get('options')}", ""]
    cov = style_coverage(convs)
    L += ["## Cakupan penanda gaya (% jawaban JA)", "| Karakter | Baru | Dataset lama |", "|---|---|---|"]
    L += [f"| {k} | {v} | {OLD_DATASET.get(k, '-')} |" for k, v in cov.items()]
    L += ["", "## Split", f"- {split_stats.get('by_split')}", "",
          "## Validasi", f"- Lolos: **{validation.get('ok')}**",
          f"- Error: { {k: v['count'] for k, v in validation.get('errors', {}).items()} }",
          f"- Peringatan: { {k: v['count'] for k, v in validation.get('warnings', {}).items()} }", "",
          "## Langkah manual", "- Baca 20 percakapan acak per karakter (`python -m nekods sample`).",
          "- Review adegan `keyword_hits_not_flagged` dan percakapan `context_dependent`."]
    return "\n".join(L) + "\n"
