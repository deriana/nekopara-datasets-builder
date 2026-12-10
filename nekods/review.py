"""Antrean review + halaman HTML lokal untuk memutuskan mana yang benar / salah / perlu diperbaiki.

Format item antrean (JSONL), dipakai semua jenis (speech, emotion, translation, conversation,
adult_scene, address_term):

    {"rid": "...", "kind": "...", "character": "...", "title": "...", "flags": [...],
     "context": [{"label": "...", "text": "..."}], "audio": "audio/x.wav" | null,
     "fields": {"nama": "nilai usulan"}, "options": {"nama": ["pilihan", ...]}, "ref": {...},
     "labels": {"nama": "label tampilan"}?, "field_help": {"nama": "teks rujukan di atas isian"}?}

Keputusan (diekspor dari HTML):
    {"queue_id": "...", "kind": "...", "decisions": {rid: {"status": "accept|reject|edit",
     "values": {...}, "note": "..."}}}

HTML berisi teks naskah -> tetap lokal (folder di-.gitignore), jangan diunggah.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

from .common import EMOTIONS, SUGGESTIVE_RE, read_jsonl

# --------------------------------------------------------------------------- queue builders


def conversation_queue(convs: list[dict], sample: float = 0.03, seed: int = 7) -> list[dict]:
    """Percakapan yang ditandai (konteks visual, nama protagonis) + sampel acak per karakter."""
    rnd = random.Random(seed)
    items = []
    for c in convs:
        flags = [f for f in ("context_dependent", "mentions_protagonist_name") if c.get(f)]
        if not flags and rnd.random() >= sample:
            continue
        items.append({
            "rid": f"conversation:{c['conv_id']}", "kind": "conversation", "character": c["character"],
            "title": f"{c['conv_id']} ({c['lang']}, {c['n_exchanges']} pertukaran)",
            "flags": flags or ["random_sample"],
            "context": [{"label": m["role"], "text": m["content"]} for m in c["messages"]],
            "audio": None, "fields": {}, "options": {},
            "ref": {"conv_id": c["conv_id"]},
        })
    return items


KEEP_BUTTONS = {"field": "keep", "choices": [
    {"value": "ya", "label": "✓ Bagus (Y)", "key": "y", "status": "accept", "cls": "b-ok"},
    {"value": "tidak", "label": "✗ Buang (N)", "key": "n", "status": "reject", "cls": "b-bad"}]}


def conversation_sample_queue(convs: list[dict], records: list[dict] | None = None, per_char: int = 20,
                              text: str = "en", context_lines: int = 3, seed: int = 7) -> list[dict]:
    """Langkah 7: sampel acak N percakapan JA per karakter untuk dibaca manusia.

    Teks ditampilkan dalam EN resmi (kembaran `/en`); bila tidak ada, JP bertanda "[JP]". `records`
    (script_index) dipakai untuk menampilkan beberapa baris naskah SEBELUM percakapan (narasi/penutur lain),
    supaya bisa dinilai apakah percakapan masuk akal tanpa layar game. Keputusan berlaku juga untuk kembaran EN/ID.
    """
    rnd = random.Random(seed)
    by_id = {c["conv_id"]: c for c in convs}
    pos, by_scene = {}, defaultdict(list)
    for r in records or []:
        by_scene[r["scene_id"]].append(r)
    for rows in by_scene.values():
        rows.sort(key=lambda r: r["line_idx"])
        for i, r in enumerate(rows):
            pos[r["utterance_id"]] = (rows, i)

    def line_text(jp: str, en: str) -> str:
        return (en or f"[JP] {jp}") if text == "en" else jp

    def suggestive(c: dict) -> bool:
        twin = by_id.get(c["conv_id"] + "/en")
        texts = [m["content"] for m in c["messages"]] + ([m["content"] for m in twin["messages"]] if twin else [])
        return any(SUGGESTIVE_RE.search(t) for t in texts)

    items = []
    ja = [c for c in convs if c["lang"] == "ja"]
    for ch in sorted({c["character"] for c in ja}):
        pool = [c for c in ja if c["character"] == ch]
        picked = rnd.sample(pool, min(per_char, len(pool)))
        picked += [c for c in pool if c not in picked and suggestive(c)]  # selalu ikut direview
        for c in picked:
            en = by_id.get(c["conv_id"] + "/en")
            ctx = []
            first = c.get("utterance_ids", [None])[0]
            if first in pos and context_lines:
                rows, i = pos[first]
                prev = [r for r in rows[:i] if r["text_jp"] or r["text_en"]][-context_lines:]  # lewati baris kosong
                for r in prev:
                    who = "narasi" if r["kind"] == "narration" else r["char"]
                    ctx.append({"label": f"(sebelumnya) {who}", "text": line_text(r["text_jp"], r["text_en"])})
            for k, m in enumerate(c["messages"]):
                who = "Kashou (user)" if m["role"] == "user" else ch
                en_txt = en["messages"][k]["content"] if en and k < len(en["messages"]) else ""
                ctx.append({"label": f"▶ {who}", "text": line_text(m["content"], en_txt)})
            flags = [f for f in ("context_dependent", "mentions_protagonist_name") if c.get(f)]
            if suggestive(c):
                flags.append("sugestif")
            items.append({
                "rid": f"conversation:{c['conv_id']}", "kind": "conversation", "character": ch,
                "title": f"{ch} · {c['n_exchanges']} pertukaran · {c['conv_id']}",
                "flags": flags or ["sampel"], "context": ctx, "audio": None,
                "fields": {"keep": "ya"}, "options": {}, "buttons": KEEP_BUTTONS,
                "ref": {"conv_id": c["conv_id"]},
            })
    return items


def adult_queue(records: list[dict], scene_ids: list[str], max_lines: int = 40,
                info: dict[str, dict] | None = None, highlight: set[str] | None = None,
                head_lines: int = 8, text: str = "jp") -> list[dict]:
    """Antrean verifikasi adegan dewasa.

    scene_ids: urutan adegan yang diantrekan. Tanpa `info`: adegan kena kata kunci (perilaku lama).
    info[sid] = {"flags": [...], "default": "ya"|"tidak", "note": "..."} per adegan.
    highlight: utterance_id yang ditandai (mis. is_adult dataset lama) -> ditampilkan dengan "⚑"
    setelah `head_lines` baris pembuka, supaya bagian yang menentukan terlihat tanpa membaca seluruh adegan.
    text: "jp" atau "en" (EN resmi; baris tanpa EN, mis. Vol. 3 CatScene, jatuh ke JP bertanda "[JP]").
    """
    info = info or {}
    highlight = highlight or set()
    by_scene = defaultdict(list)
    wanted = set(scene_ids)
    for r in records:
        if r["scene_id"] in wanted:
            by_scene[r["scene_id"]].append(r)

    def line(r: dict, mark: bool = False) -> dict:
        who = r["char"] if r["kind"] != "narration" else "narasi"
        body = r["text_jp"]
        if text == "en":
            body = r.get("text_en") or (f"[JP] {r['text_jp']}" if r["text_jp"] else "")
        return {"label": ("⚑ " if mark else "") + f"{r['line_idx']} {who}", "text": body}

    items = []
    for sid in scene_ids:
        rows = sorted(by_scene.get(sid, []), key=lambda r: r["line_idx"])
        meta = info.get(sid, {})
        marked = [r for r in rows if r["utterance_id"] in highlight]
        ctx = []
        if meta.get("note"):
            ctx.append({"label": "info", "text": meta["note"]})
        if marked:
            ctx += [line(r) for r in rows[:head_lines]]
            ctx.append({"label": "…", "text": f"(baris bertanda ⚑: {len(marked)} dari {len(rows)})"})
            ctx += [line(r, True) for r in marked[:max_lines]]
            if len(marked) > max_lines:
                ctx.append({"label": "…", "text": f"(+{len(marked) - max_lines} baris bertanda lagi)"})
        else:
            ctx += [line(r) for r in rows[:max_lines]]
            if len(rows) > max_lines:
                ctx.append({"label": "…", "text": f"(+{len(rows) - max_lines} baris lagi)"})
        items.append({
            "rid": f"adult_scene:{sid}", "kind": "adult_scene", "character": None,
            "title": f"{sid} — {rows[0]['scene_label'] if rows else ''}",
            "flags": meta.get("flags", ["keyword_hit"]), "context": ctx, "audio": None,
            "fields": {"is_adult": meta.get("default", "ya")}, "options": {"is_adult": ["ya", "tidak"]},
            "buttons": {"field": "is_adult", "choices": [
                {"value": "ya", "label": "Ya, adult (Y)", "key": "y", "status": "accept", "cls": "b-bad"},
                {"value": "tidak", "label": "Bukan (N)", "key": "n", "status": "reject", "cls": "b-ok"}]},
            "ref": {"scene_id": sid},
        })
    return items


def old_adult_lines(dataset_js: Path, records: list[dict]) -> tuple[set[str], dict[str, tuple[int, int]]]:
    """is_adult dataset speech lama (dataset_data.js) -> (utterance_id bertanda, {scene_id: (bertanda, dikenal)}).

    Dicocokkan lewat (vol, voice_id); hanya petunjuk untuk review (flag per baris lama tidak andal, F-003).
    """
    raw = Path(dataset_js).read_text(encoding="utf-8")
    rows = json.loads(raw.strip().removeprefix("window.NEKO_DATASET = ").rstrip(";").strip())
    adult = {(r["vol"], str(r["voice_id"]).lower()) for r in rows if r.get("is_adult")}
    known = {(r["vol"], str(r["voice_id"]).lower()) for r in rows}
    marked: set[str] = set()
    per_scene: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in records:
        vids = [(r["vol"], Path(v).stem.lower()) for v in r.get("voice_ids", [])]
        if any(v in known for v in vids):
            per_scene[r["scene_id"]][1] += 1
        if any(v in adult for v in vids):
            per_scene[r["scene_id"]][0] += 1
            marked.add(r["utterance_id"])
    return marked, {k: (v[0], v[1]) for k, v in per_scene.items()}


ADDRESS_BUTTONS = {"field": "id", "inputs": ["id"], "choices": [
    {"value": None, "label": "✓ Benar (Y)", "key": "y", "status": "accept", "cls": "b-ok"},
    {"value": None, "label": "✗ Salah tangkap (N)", "key": "n", "status": "reject", "cls": "b-bad"}]}


def address_queue(scan: dict, relations: dict | None = None, min_count: int = 1, text: str = "jp",
                  buttons: bool = False) -> list[dict]:
    """Hasil scan-terms -> satu item per (penutur, sasaran, varian) untuk dikonfirmasi.

    text="en": contoh ditampilkan dalam EN resmi (JP hanya bila tidak ada EN). buttons=True: mode dua tombol
    (Benar / Salah tangkap) + satu isian bahasa Indonesia. Urut per karakter: panggilan ke Kashou, kata ganti
    diri, lalu panggilan ke karakter lain; masing-masing dari yang paling sering.
    """
    rel = (relations or {}).get("characters", {})
    items = []

    def ex_ctx(prefix: str) -> list[dict]:
        out = []
        for it in scan["examples"].get(prefix, []):
            if text == "en":
                body = it["en"] or f"[JP] {it['jp']}"
            else:
                body = f"{it['jp']}\n{it['en']}"
            out.append({"label": it["loc"], "text": body})
        return out

    def suggest_id(sp: str, tgt: str | None, slot: str) -> str:
        r = rel.get(sp, {})
        v = (r.get("calls", {}).get(tgt, {}) if tgt else r.get(slot, {})).get("id", "")
        if v and not v.startswith("TODO"):
            return v.split(" / ")[0]
        if tgt:  # usulan awal: nama sasaran
            name = rel.get(tgt, {}).get("name", {}).get("id", "")
            return name if name and not name.startswith("TODO") else tgt.capitalize()
        return ""

    from .romaji import gloss, to_romaji

    def add(sp: str, rid: str, title: str, n: int, ctx: list[dict], ja: str, en: str, ref: dict, order: tuple):
        term = rid.rsplit(":", 1)[1]
        arti = gloss(term)
        ctx = ([{"label": "arti", "text": f"{to_romaji(term)} = {arti}"}] if arti else []) + ctx
        flags = ["jarang"] if n <= 2 else []
        if ref["slot"] == "self_ref" and ja in ("うち", "ウチ", "自分"):
            flags.append("sering_salah_tangkap")  # 'rumah/kami' atau 'diri sendiri' umum, bukan kata ganti
        it = {"rid": rid, "kind": "address_term", "character": sp, "title": title,
              "flags": flags, "context": ctx, "audio": None,
              "fields": {"ja": ja, "en": en, "id": suggest_id(sp, ref["target"], ref["slot"])},
              "options": {}, "ref": ref, "_order": order}
        if ref["slot"] == "address_user" and "嘉祥" in ja:
            it["fields"]["id"] = "Kashou"
            it["field_help"] = {"id": "Karakter ini memanggil protagonis dengan NAMA. Di aplikasi, user bukan Kashou: "
                                      "isi 'Kashou' untuk dipertahankan, atau '{user}' agar nanti diganti nama user."}
        if buttons:
            it["buttons"] = ADDRESS_BUTTONS
            it["labels"] = {"id": "Padanan bahasa Indonesia (ubah bila perlu, lalu tekan Benar)"}
        items.append(it)

    slot_rank = {"address_user": 0, "self_ref": 1, "calls": 2}
    for sp, targets in scan.get("calls", {}).items():
        for tgt, variants in targets.items():
            for term, n in variants.items():
                if n < min_count:
                    continue
                add(sp, f"address_term:{sp}->{tgt}:{term}", f"{sp} → {tgt}: {to_romaji(term)}  ({term}, {n}×)", n,
                    ex_ctx(f"{sp}->{tgt}:{term}"), term, "",
                    {"speaker": sp, "target": tgt, "slot": "calls", "count": n}, (sp, 2, tgt, -n))
    for slot, key in (("address_user", "address_protagonist"), ("self_ref", "first_person")):
        for sp, variants in scan.get(key, {}).items():
            en_top = list(scan.get("en_address", {}).get(sp, {}).items())
            if slot == "address_user" and sp == "kashou":
                continue  # protagonis tidak memanggil dirinya sendiri
            for term, n in variants.items():
                if n < min_count:
                    continue
                prefix = f"{sp}->protagonist:{term}" if slot == "address_user" else f"{sp}:self:{term}"
                ja = term
                if term.startswith("("):  # "(nama sendiri)" -> nama karakter itu sendiri
                    ja = rel.get(sp, {}).get("name", {}).get("ja", term)
                en_hint = ", ".join(f"{k} {v}×" for k, v in en_top[:3]) if slot == "address_user" else ""
                ctx = ex_ctx(prefix) + ([{"label": "EN resmi (semua baris)", "text": en_hint}] if en_hint else [])
                what = "→ Kashou" if slot == "address_user" else "menyebut diri"
                add(sp, f"address_term:{sp}:{slot}:{term}", f"{sp} {what}: {to_romaji(term)}  ({term}, {n}×)", n,
                    ctx, ja,
                    en_top[0][0] if slot == "address_user" and en_top and term == next(iter(variants)) else "",
                    {"speaker": sp, "target": None, "slot": slot, "count": n}, (sp, slot_rank[slot], "", -n))
    items.sort(key=lambda i: i.pop("_order"))
    return items


def emotion_options() -> dict:
    return {"emotion": EMOTIONS}


# --------------------------------------------------------------------------- HTML

_CSS = """
:root{--bg:#fafaf8;--fg:#1d1d1b;--mut:#6b6b66;--card:#fff;--line:#e3e2dd;--acc:#2f6fdf;
--ok:#1f8a4c;--bad:#c23b2e;--edit:#b7791f;--chip:#efeee9}
@media (prefers-color-scheme:dark){:root{--bg:#16171a;--fg:#e8e7e3;--mut:#9a9993;--card:#1e2024;
--line:#31333a;--chip:#2a2c31}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI","Noto Sans JP",sans-serif;
background:var(--bg);color:var(--fg)}
header{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line);
padding:10px 16px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
header h1{font-size:16px;margin:0 12px 0 0}
select,input[type=search],button,textarea,input[type=text]{font:inherit;color:inherit;background:var(--card);
border:1px solid var(--line);border-radius:6px;padding:5px 8px}
button{cursor:pointer}button:hover{border-color:var(--acc)}
.prog{flex:1;min-width:160px;height:8px;background:var(--chip);border-radius:4px;overflow:hidden}
.prog>div{height:100%;background:var(--ok)}
main{display:grid;grid-template-columns:300px 1fr;gap:0;height:calc(100vh - 58px)}
#list{overflow:auto;border-right:1px solid var(--line)}
#list div{padding:7px 12px;border-bottom:1px solid var(--line);cursor:pointer;font-size:13px;display:flex;gap:8px}
#list div.sel{background:var(--chip)}#list .dot{width:9px;height:9px;border-radius:50%;margin-top:6px;flex:none;
background:var(--line)}.s-accept .dot{background:var(--ok)}.s-reject .dot{background:var(--bad)}
.s-edit .dot{background:var(--edit)}
#card{overflow:auto;padding:18px 24px}
.title{font-size:17px;font-weight:600;margin-bottom:6px}
.chips span{display:inline-block;background:var(--chip);border-radius:10px;padding:1px 9px;margin:0 6px 4px 0;font-size:12px}
.chips span.warn{background:#f6d8a8;color:#5a3b00}
.ctx{margin:12px 0;border:1px solid var(--line);border-radius:8px;background:var(--card)}
.ctx div{padding:8px 12px;border-bottom:1px solid var(--line);white-space:pre-wrap}
.ctx div:last-child{border-bottom:0}.ctx b{display:inline-block;min-width:90px;color:var(--mut);font-weight:500}
.fields label{display:block;margin:10px 0 3px;color:var(--mut);font-size:13px}
.fields input,.fields textarea,.fields select{width:100%}
.act{display:flex;gap:8px;margin:16px 0;flex-wrap:wrap}
.act button{padding:8px 14px;font-weight:600}
.b-ok{border-color:var(--ok);color:var(--ok)}.b-bad{border-color:var(--bad);color:var(--bad)}
.b-edit{border-color:var(--edit);color:var(--edit)}
.status{margin-left:auto;color:var(--mut)}
.help{color:var(--mut);font-size:12px}
.fhelp{white-space:pre-wrap;background:var(--card);border-left:3px solid var(--line);padding:6px 10px;margin:2px 0 4px;font-size:14px}
.fields label{font-weight:600;color:var(--fg)}audio{width:100%;margin:8px 0}
.act button.big{font-size:18px;padding:14px 30px}.act button.on{color:#fff}
.act button.b-bad.on{background:var(--bad)}.act button.b-ok.on{background:var(--ok)}
#f_note{width:100%}
"""

_JS = r"""
const Q = JSON.parse(document.getElementById('queue').textContent);
const KEY = 'nekods-review:' + Q.queue_id;
const STORE = (() => { try { localStorage.setItem('__t', '1'); localStorage.removeItem('__t'); return localStorage; } catch (e) { return null; } })();
let D = JSON.parse((STORE && STORE.getItem(KEY)) || '{}');
let view = [], cur = 0;
const $ = s => document.querySelector(s);
const el = (t, a = {}, ...kids) => { const e = document.createElement(t);
  for (const [k, v] of Object.entries(a)) { if (k === 'class') e.className = v; else if (k.startsWith('on')) e[k] = v; else e.setAttribute(k, v); }
  for (const k of kids) e.append(k instanceof Node ? k : document.createTextNode(k ?? '')); return e; };
function save() { if (STORE) STORE.setItem(KEY, JSON.stringify(D)); }
if (!STORE) document.querySelector('header').append(el('span', {class: 'help', style: 'color:var(--bad)'},
  'Penyimpanan browser tidak tersedia: keputusan hilang bila halaman ditutup — tekan "Ekspor keputusan" sebelum menutup.'));
function statusOf(it) { return (D[it.rid] || {}).status || 'pending'; }
function initFilters() {
  const flags = new Set(), chars = new Set();
  Q.items.forEach(it => { (it.flags || []).forEach(f => flags.add(f)); if (it.character) chars.add(it.character); });
  for (const f of [...flags].sort()) $('#fflag').append(el('option', {value: f}, f));
  for (const c of [...chars].sort()) $('#fchar').append(el('option', {value: c}, c));
}
function applyFilter() {
  const st = $('#fstat').value, fl = $('#fflag').value, ch = $('#fchar').value, q = $('#fq').value.toLowerCase();
  view = Q.items.filter(it => (st === 'all' || statusOf(it) === st)
    && (!fl || (it.flags || []).includes(fl)) && (!ch || it.character === ch)
    && (!q || JSON.stringify(it).toLowerCase().includes(q)));
  cur = Math.min(cur, Math.max(0, view.length - 1)); renderList(); renderCard();
}
function renderList() {
  const L = $('#list'); L.replaceChildren();
  view.forEach((it, i) => L.append(el('div', {class: 's-' + statusOf(it) + (i === cur ? ' sel' : ''), onclick: () => { cur = i; renderList(); renderCard(); }},
    el('span', {class: 'dot'}), el('span', {}, it.title))));
  const done = Q.items.filter(it => statusOf(it) !== 'pending').length;
  $('#pbar').style.width = (100 * done / Math.max(1, Q.items.length)) + '%';
  $('#pcount').textContent = `${done} / ${Q.items.length} diputuskan · tampil ${view.length}`;
  const s = L.querySelector('.sel'); if (s) s.scrollIntoView({block: 'nearest'});
}
function fieldInputs(it) {
  const dec = D[it.rid] || {}, vals = Object.assign({}, it.fields || {}, dec.values || {});
  const box = el('div', {class: 'fields'});
  const labels = it.labels || {}, help = it.field_help || {};
  for (const [k, v] of Object.entries(vals)) {
    box.append(el('label', {for: 'f_' + k}, labels[k] || k));
    if (help[k]) box.append(el('div', {class: 'fhelp'}, help[k]));
    const opts = (it.options || {})[k];
    let inp;
    if (opts) { inp = el('select', {id: 'f_' + k}); opts.forEach(o => inp.append(el('option', {value: o}, o))); inp.value = v; }
    else if (String(v ?? '').length > 60) { inp = el('textarea', {id: 'f_' + k, rows: 3}); inp.value = v ?? ''; }
    else { inp = el('input', {id: 'f_' + k, type: 'text'}); inp.value = v ?? ''; }
    inp.dataset.field = k; box.append(inp);
  }
  box.append(el('label', {for: 'f_note'}, 'catatan (alasan / sumber)'));
  const note = el('textarea', {id: 'f_note', rows: 2}); note.value = dec.note || ''; box.append(note);
  return box;
}
function choiceOf(it) {
  const d = D[it.rid]; if (!d || !it.buttons) return null;
  const c = it.buttons.choices.find(c => c.status === d.status);
  const v = (d.values || {})[it.buttons.field];
  return (c ? c.label.replace(/\s*\(.\)$/, '') : d.status) + (v && c && c.value === null ? ' — ' + v : '');
}
function choose(c) {
  const it = view[cur], n = $('#f_note'), values = {};
  if (c.value !== null) values[it.buttons.field] = c.value;
  document.querySelectorAll('[data-bfield]').forEach(i => { values[i.dataset.bfield] = i.value; });
  D[it.rid] = {status: c.status, values, note: n ? n.value : '', at: new Date().toISOString()};
  save();
  if ($('#fstat').value === 'pending') { applyFilter(); } else { cur = Math.min(cur + 1, view.length - 1); renderList(); renderCard(); }
}
function renderButtons(it) {
  const box = el('div', {});
  const dec = D[it.rid] || {};
  (it.buttons.inputs || []).forEach(f => {
    const fl = el('div', {class: 'fields'});
    fl.append(el('label', {for: 'b_' + f}, (it.labels || {})[f] || f));
    if ((it.field_help || {})[f]) fl.append(el('div', {class: 'fhelp'}, it.field_help[f]));
    const inp = el('input', {id: 'b_' + f, type: 'text'}); inp.dataset.bfield = f;
    inp.value = ((dec.values || {})[f] ?? (it.fields || {})[f]) ?? '';
    fl.append(inp); box.append(fl);
  });
  const row = el('div', {class: 'act'});
  it.buttons.choices.forEach(c => row.append(el('button',
    {class: 'big ' + c.cls + (dec.status === c.status ? ' on' : ''), onclick: () => choose(c)}, c.label)));
  row.append(el('button', {onclick: () => { delete D[it.rid]; save(); renderList(); renderCard(); }}, '↺ Batal'));
  row.append(el('span', {class: 'status'}, `${cur + 1} / ${view.length}`));
  box.append(row);
  box.append(el('label', {for: 'f_note', class: 'help'}, 'catatan (opsional)'));
  const note = el('textarea', {id: 'f_note', rows: 2}); note.value = (D[it.rid] || {}).note || ''; box.append(note);
  box.append(el('p', {class: 'help'}, 'Pintasan: ' + it.buttons.choices.map(c => c.key.toUpperCase() + ' = ' + c.label).join(' · ') +
    ' · J/K berikut/sebelum. Tersimpan otomatis di browser; tekan "Ekspor keputusan" bila selesai.'));
  return box;
}
function renderCard() {
  const C = $('#card'); C.replaceChildren();
  if (!view.length) { C.append(el('p', {}, 'Tidak ada item untuk filter ini.')); return; }
  const it = view[cur];
  C.append(el('div', {class: 'title'}, it.title));
  const chips = el('div', {class: 'chips'});
  if (it.character) chips.append(el('span', {}, it.character));
  (it.flags || []).forEach(f => chips.append(el('span', {class: 'warn'}, f)));
  chips.append(el('span', {}, it.buttons ? 'keputusan: ' + (choiceOf(it) || 'belum') : 'status: ' + statusOf(it)));
  C.append(chips);
  if (it.audio) C.append(el('audio', {controls: '', preload: 'none', src: it.audio}));
  if (it.buttons) C.append(renderButtons(it));
  const ctx = el('div', {class: 'ctx'});
  (it.context || []).forEach(c => ctx.append(el('div', {}, el('b', {}, c.label), ' ', c.text)));
  if ((it.context || []).length) C.append(ctx);
  if (it.buttons) return;
  C.append(fieldInputs(it));
  C.append(el('div', {class: 'act'},
    el('button', {class: 'b-ok', onclick: () => decide('accept')}, '✓ Benar (A)'),
    el('button', {class: 'b-bad', onclick: () => decide('reject')}, '✗ Salah / buang (R)'),
    el('button', {class: 'b-edit', onclick: () => decide('edit')}, '✎ Simpan perbaikan (E)'),
    el('button', {onclick: () => { delete D[it.rid]; save(); renderList(); renderCard(); }}, '↺ Batal'),
    el('span', {class: 'status'}, `${cur + 1} / ${view.length}`)));
  C.append(el('p', {class: 'help'}, 'Pintasan: A benar · R salah · E simpan perbaikan · J/K berikut/sebelum. ' +
    'Keputusan tersimpan otomatis di browser ini; tekan "Ekspor" untuk mengirim ke nekods.'));
}
function decide(status) {
  const it = view[cur], values = {};
  document.querySelectorAll('[data-field]').forEach(i => {
    const orig = (it.fields || {})[i.dataset.field];
    if (status === 'edit' || String(i.value) !== String(orig ?? '')) values[i.dataset.field] = i.value; });
  if (status === 'accept' && Object.keys(values).length) status = 'edit';
  D[it.rid] = {status, values, note: $('#f_note').value, at: new Date().toISOString()};
  save();
  if ($('#fstat').value === 'pending') { applyFilter(); } else { cur = Math.min(cur + 1, view.length - 1); renderList(); renderCard(); }
}
function exportJSON() {
  const blob = new Blob([JSON.stringify({queue_id: Q.queue_id, kind: Q.kind, exported_at: new Date().toISOString(), decisions: D}, null, 1)], {type: 'application/json'});
  const a = el('a', {href: URL.createObjectURL(blob), download: `decisions_${Q.kind}_${Q.queue_id.slice(0, 8)}.json`}); a.click();
}
function importJSON(ev) {
  const f = ev.target.files[0]; if (!f) return;
  f.text().then(t => { const j = JSON.parse(t); Object.assign(D, j.decisions || j); save(); applyFilter(); });
}
document.addEventListener('keydown', e => {
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;
  const k = e.key.toLowerCase();
  const it = view[cur];
  if (it && it.buttons) {
    const c = it.buttons.choices.find(c => c.key === k);
    if (c) { choose(c); return; }
    if (['a', 'r', 'e'].includes(k)) return;
  }
  if (k === 'a') decide('accept'); else if (k === 'r') decide('reject'); else if (k === 'e') decide('edit');
  else if (k === 'j' || e.key === 'ArrowDown') { cur = Math.min(cur + 1, view.length - 1); renderList(); renderCard(); }
  else if (k === 'k' || e.key === 'ArrowUp') { cur = Math.max(cur - 1, 0); renderList(); renderCard(); }
});
['#fstat', '#fflag', '#fchar'].forEach(s => $(s).onchange = applyFilter); $('#fq').oninput = applyFilter;
$('#bexp').onclick = exportJSON; $('#fimp').onchange = importJSON;
$('#breset').onclick = () => { if (confirm('Hapus SEMUA keputusan di halaman ini?')) { D = {}; save(); cur = 0; applyFilter(); } };
initFilters(); applyFilter();
"""


def render_html(items: list[dict], kind: str, title: str | None = None) -> str:
    payload_core = json.dumps(items, ensure_ascii=False, sort_keys=True)
    queue_id = hashlib.sha256(payload_core.encode()).hexdigest()[:16]
    payload = json.dumps({"queue_id": queue_id, "kind": kind, "items": items}, ensure_ascii=False)
    payload = payload.replace("</", "<\\/")  # aman di dalam <script>
    t = html.escape(title or f"Review {kind}")
    return f"""<!DOCTYPE html>
<html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{t}</title><style>{_CSS}</style></head><body>
<header><h1>{t}</h1>
<select id="fstat" aria-label="status"><option value="pending">belum diputuskan</option><option value="all">semua</option>
<option value="accept">benar</option><option value="reject">salah</option><option value="edit">diperbaiki</option></select>
<select id="fflag" aria-label="flag"><option value="">semua flag</option></select>
<select id="fchar" aria-label="karakter"><option value="">semua karakter</option></select>
<input id="fq" type="search" placeholder="cari…" aria-label="cari">
<div class="prog"><div id="pbar"></div></div><span id="pcount" class="help"></span>
<button id="bexp">Ekspor keputusan</button>
<button id="breset" title="hapus semua keputusan di halaman ini">Reset semua</button>
<label class="help">Impor <input id="fimp" type="file" accept=".json"></label>
</header>
<main><nav id="list" aria-label="daftar item"></nav><section id="card"></section></main>
<script id="queue" type="application/json">{payload}</script>
<script>{_JS}</script></body></html>
"""


def write_review(items: list[dict], out_html: Path, kind: str, title: str | None = None) -> Path:
    out_html = Path(out_html)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(render_html(items, kind, title), encoding="utf-8")
    (out_html.with_suffix(".jsonl")).write_text(
        "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8")
    return out_html


def load_decisions(path: Path) -> dict:
    j = json.loads(Path(path).read_text(encoding="utf-8"))
    return j.get("decisions", j)


def summarize(decisions: dict) -> dict:
    return dict(Counter(d.get("status", "?") for d in decisions.values()))


# --------------------------------------------------------------------------- apply


def apply_conversations(convs: list[dict], decisions: dict) -> tuple[list[dict], dict]:
    """conversation/emotion/translation: reject -> buang (conversation, translation) atau label dikosongkan (emotion)."""
    out, cnt = [], Counter()
    for c in convs:
        cid = c["conv_id"]
        base = cid[:-3] if cid.endswith(("/en", "/id")) else cid  # keputusan pada JA berlaku untuk kembaran EN/ID
        d_conv = decisions.get(f"conversation:{cid}") or decisions.get(f"conversation:{base}")
        d_tr = decisions.get(f"translation:{cid}")
        d_emo = decisions.get(f"emotion:{cid}")
        if (d_conv and d_conv["status"] == "reject") or (d_tr and d_tr["status"] == "reject"):
            cnt["dropped"] += 1
            continue
        if d_conv:
            c["reviewed"] = True
        if d_tr:
            c["reviewed"] = True
            if d_tr["status"] == "edit":
                for k, v in (d_tr.get("values") or {}).items():
                    if k.startswith("msg_"):
                        i = int(k.split("_")[1])
                        if 0 <= i < len(c["messages"]):
                            c["messages"][i]["content"] = v
                cnt["translation_edited"] += 1
            c["review"] = "edited" if d_tr["status"] == "edit" else "accepted"
        if d_emo:
            if d_emo["status"] == "reject":
                c["emotion"], c["emotion_source"] = None, "needs_relabel"
                cnt["emotion_rejected"] += 1
            else:
                new = (d_emo.get("values") or {}).get("emotion")
                if new and new != c.get("emotion"):
                    c["emotion"], c["emotion_source"] = new, "manual"
                    cnt["emotion_edited"] += 1
                c["emotion_reviewed"] = True
        out.append(c)
    cnt["kept"] = len(out)
    return out, dict(cnt)


def apply_adult(decisions: dict, items: dict[str, dict] | None = None) -> dict:
    """items: antrean (adult.jsonl) agar nilai bawaan kartu ikut dipakai saat keputusan tidak mengubahnya."""
    yes, no = [], []
    for rid, d in decisions.items():
        if not rid.startswith("adult_scene:"):
            continue
        sid = rid.split(":", 1)[1]
        vals = {**((items or {}).get(rid, {}).get("fields") or {}), **(d.get("values") or {})}
        val = vals.get("is_adult", "ya")
        (no if d["status"] == "reject" or val == "tidak" else yes).append(sid)
    return {"add_to_adult_scenes": sorted(yes), "cleared": sorted(no)}


def apply_address(decisions: dict, items: dict[str, dict], relations: dict) -> tuple[dict, list[dict]]:
    """Isi config/relations.json dari item address_term yang dinyatakan benar/diperbaiki.

    Untuk karakter yang belum `_verified`, nilai pertama dari review MENGGANTIKAN tebakan awal (bukti naskah
    lebih kuat dari tebakan); varian berikutnya yang juga benar ditambahkan dengan " / ". Varian diproses dari
    yang paling sering muncul, jadi nilai utama = panggilan yang paling sering.
    """
    chars = relations.setdefault("characters", {})
    applied = []
    written: set[tuple] = set()
    order = sorted((rid for rid in decisions if rid in items),
                   key=lambda r: -int(items[r].get("ref", {}).get("count") or 0))
    for rid in order:
        d = decisions[rid]
        if not rid.startswith("address_term:") or d["status"] == "reject":
            continue
        it = items[rid]
        vals = {**it["fields"], **(d.get("values") or {})}
        sp, tgt, slot = it["ref"]["speaker"], it["ref"]["target"], it["ref"]["slot"]
        entry = {lang: vals.get(lang, "") for lang in ("ja", "en", "id") if vals.get(lang)}
        if not entry:
            continue
        c = chars.setdefault(sp, {})
        if slot == "calls":
            dest = c.setdefault("calls", {}).setdefault(tgt, {})
        else:
            dest = c.setdefault(slot, {})
        for lang, v in entry.items():
            prev = dest.get(lang, "")
            k = (sp, slot, tgt, lang)
            first = k not in written
            written.add(k)
            if not prev or prev.startswith("TODO") or (first and (not c.get("_verified") or d["status"] == "edit")):
                dest[lang] = v
            elif v not in prev.split(" / "):
                dest[lang] = f"{prev} / {v}"  # lebih dari satu panggilan yang benar
        if d.get("note"):
            c.setdefault("_sources", {})[f"{slot}:{tgt or ''}"] = d["note"]
        applied.append({"speaker": sp, "target": tgt, "slot": slot, **entry})
    relations["_reviewed_at"] = dt.date.today().isoformat()
    return relations, applied


def load_queue(path: Path) -> dict[str, dict]:
    return {i["rid"]: i for i in read_jsonl(path)}


def song_queue(records: list[dict], context: int = 2) -> list[dict]:
    """Baris dengan song_hint (+ konteks sekitar) untuk diputuskan: lirik nyanyian atau bukan."""
    by_scene = defaultdict(list)
    for r in records:
        by_scene[r["scene_id"]].append(r)
    items = []
    for sid, rows in by_scene.items():
        rows.sort(key=lambda r: r["line_idx"])
        for i, r in enumerate(rows):
            if not r.get("song_hint") or r["kind"] == "song":
                continue
            ctx = [{"label": ("▶ " if j == i else "") + rows[j]["char"],
                    "text": rows[j]["text_jp"] + (f"\n{rows[j]['text_en']}" if rows[j]["text_en"] else "")}
                   for j in range(max(0, i - context), min(len(rows), i + context + 1))]
            items.append({
                "rid": f"song_line:{r['utterance_id']}", "kind": "song_line", "character": r["char"],
                "title": f"{r['utterance_id']} {r['scene_label']}".strip(), "flags": ["song_hint"],
                "context": ctx, "audio": None,
                "fields": {"is_song": "ya", "scope": "baris"},
                "options": {"is_song": ["ya", "tidak"], "scope": ["baris", "seluruh adegan"]},
                "ref": {"utterance_id": r["utterance_id"], "scene_id": sid},
            })
    return items


def apply_song(decisions: dict, items: dict[str, dict]) -> dict:
    patterns = []
    for rid, d in decisions.items():
        if not rid.startswith("song_line:") or rid not in items or d["status"] == "reject":
            continue
        vals = {**items[rid]["fields"], **(d.get("values") or {})}
        if vals.get("is_song") != "ya":
            continue
        ref = items[rid]["ref"]
        patterns.append(ref["scene_id"] if vals.get("scope") == "seluruh adegan" else ref["utterance_id"])
    return {"add_to_song_lines": sorted(set(patterns))}
