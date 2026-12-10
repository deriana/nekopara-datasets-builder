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
from collections import Counter, defaultdict
from pathlib import Path

from .common import EMOTIONS, read_jsonl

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


def adult_queue(records: list[dict], scene_ids: list[str], max_lines: int = 40) -> list[dict]:
    """Adegan yang kena kata kunci dewasa tapi belum ada di adult_scenes.txt."""
    by_scene = defaultdict(list)
    wanted = set(scene_ids)
    for r in records:
        if r["scene_id"] in wanted:
            by_scene[r["scene_id"]].append(r)
    items = []
    for sid in scene_ids:
        rows = sorted(by_scene.get(sid, []), key=lambda r: r["line_idx"])
        ctx = [{"label": r["char"] if r["kind"] != "narration" else "narasi", "text": r["text_jp"]}
               for r in rows[:max_lines]]
        if len(rows) > max_lines:
            ctx.append({"label": "…", "text": f"(+{len(rows) - max_lines} baris lagi)"})
        items.append({
            "rid": f"adult_scene:{sid}", "kind": "adult_scene", "character": None,
            "title": f"{sid} — {rows[0]['scene_label'] if rows else ''}",
            "flags": ["keyword_hit"], "context": ctx, "audio": None,
            "fields": {"is_adult": "ya"}, "options": {"is_adult": ["ya", "tidak"]},
            "ref": {"scene_id": sid},
        })
    return items


def address_queue(scan: dict, relations: dict | None = None, min_count: int = 1) -> list[dict]:
    """Hasil scan-terms -> satu item per (penutur, sasaran, varian) untuk dikonfirmasi."""
    rel = (relations or {}).get("characters", {})
    items = []

    def ex_ctx(prefix: str) -> list[dict]:
        out = []
        for it in scan["examples"].get(prefix, []):
            out.append({"label": it["loc"], "text": f"{it['jp']}\n{it['en']}"})
        return out

    def suggest_id(sp: str, tgt: str | None, slot: str) -> str:
        r = rel.get(sp, {})
        v = (r.get("calls", {}).get(tgt, {}) if tgt else r.get(slot, {})).get("id", "")
        return "" if not v or v.startswith("TODO") else v

    for sp, targets in scan.get("calls", {}).items():
        for tgt, variants in targets.items():
            for term, n in variants.items():
                if n < min_count:
                    continue
                items.append({
                    "rid": f"address_term:{sp}->{tgt}:{term}", "kind": "address_term", "character": sp,
                    "title": f"{sp} → {tgt}: {term} ({n}×)", "flags": ["jarang"] if n <= 2 else [],
                    "context": ex_ctx(f"{sp}->{tgt}:{term}"), "audio": None,
                    "fields": {"ja": term, "en": "", "id": suggest_id(sp, tgt, "")},
                    "options": {}, "ref": {"speaker": sp, "target": tgt, "slot": "calls", "count": n},
                })
    for slot, key in (("address_user", "address_protagonist"), ("self_ref", "first_person")):
        for sp, variants in scan.get(key, {}).items():
            for term, n in variants.items():
                if n < min_count:
                    continue
                prefix = f"{sp}->protagonist:{term}" if slot == "address_user" else f"{sp}:self:{term}"
                en_hint = ", ".join(f"{k} {v}×" for k, v in list(scan.get("en_address", {}).get(sp, {}).items())[:3]) \
                    if slot == "address_user" else ""
                items.append({
                    "rid": f"address_term:{sp}:{slot}:{term}", "kind": "address_term", "character": sp,
                    "title": f"{sp} {'→ Kashou' if slot == 'address_user' else 'menyebut diri'}: {term} ({n}×)",
                    "flags": ["jarang"] if n <= 2 else [],
                    "context": ex_ctx(prefix) + ([{"label": "EN resmi (semua baris)", "text": en_hint}] if en_hint else []),
                    "audio": None, "fields": {"ja": term, "en": "", "id": suggest_id(sp, None, slot)},
                    "options": {}, "ref": {"speaker": sp, "target": None, "slot": slot, "count": n},
                })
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
"""

_JS = r"""
const Q = JSON.parse(document.getElementById('queue').textContent);
const KEY = 'nekods-review:' + Q.queue_id;
let D = JSON.parse(localStorage.getItem(KEY) || '{}');
let view = [], cur = 0;
const $ = s => document.querySelector(s);
const el = (t, a = {}, ...kids) => { const e = document.createElement(t);
  for (const [k, v] of Object.entries(a)) { if (k === 'class') e.className = v; else if (k.startsWith('on')) e[k] = v; else e.setAttribute(k, v); }
  for (const k of kids) e.append(k instanceof Node ? k : document.createTextNode(k ?? '')); return e; };
function save() { localStorage.setItem(KEY, JSON.stringify(D)); }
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
function renderCard() {
  const C = $('#card'); C.replaceChildren();
  if (!view.length) { C.append(el('p', {}, 'Tidak ada item untuk filter ini.')); return; }
  const it = view[cur];
  C.append(el('div', {class: 'title'}, it.title));
  const chips = el('div', {class: 'chips'});
  if (it.character) chips.append(el('span', {}, it.character));
  (it.flags || []).forEach(f => chips.append(el('span', {class: 'warn'}, f)));
  chips.append(el('span', {}, 'status: ' + statusOf(it)));
  C.append(chips);
  if (it.audio) C.append(el('audio', {controls: '', preload: 'none', src: it.audio}));
  const ctx = el('div', {class: 'ctx'});
  (it.context || []).forEach(c => ctx.append(el('div', {}, el('b', {}, c.label), ' ', c.text)));
  if ((it.context || []).length) C.append(ctx);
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
  if (k === 'a') decide('accept'); else if (k === 'r') decide('reject'); else if (k === 'e') decide('edit');
  else if (k === 'j' || e.key === 'ArrowDown') { cur = Math.min(cur + 1, view.length - 1); renderList(); renderCard(); }
  else if (k === 'k' || e.key === 'ArrowUp') { cur = Math.max(cur - 1, 0); renderList(); renderCard(); }
});
['#fstat', '#fflag', '#fchar'].forEach(s => $(s).onchange = applyFilter); $('#fq').oninput = applyFilter;
$('#bexp').onclick = exportJSON; $('#fimp').onchange = importJSON;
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
        d_conv = decisions.get(f"conversation:{cid}")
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


def apply_adult(decisions: dict) -> dict:
    yes, no = [], []
    for rid, d in decisions.items():
        if not rid.startswith("adult_scene:"):
            continue
        sid = rid.split(":", 1)[1]
        val = (d.get("values") or {}).get("is_adult", "ya")
        (no if d["status"] == "reject" or val == "tidak" else yes).append(sid)
    return {"add_to_adult_scenes": sorted(yes), "cleared": sorted(no)}


def apply_address(decisions: dict, items: dict[str, dict], relations: dict) -> tuple[dict, list[dict]]:
    """Isi config/relations.json dari item address_term yang dinyatakan benar/diperbaiki."""
    chars = relations.setdefault("characters", {})
    applied = []
    for rid, d in decisions.items():
        if not rid.startswith("address_term:") or d["status"] == "reject" or rid not in items:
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
            if not prev or prev.startswith("TODO") or d["status"] == "edit":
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
