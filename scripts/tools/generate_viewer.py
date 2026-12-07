#!/usr/bin/env python3
"""Generate a standalone offline Dataset Viewer (index.html) for GPT-SoVITS output folders."""

from __future__ import annotations

import json
import pathlib
import sys

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Dataset Viewer — __TITLE__</title>
<style>
  :root {
    --bg: #0b0f19;
    --panel: #111827;
    --panel-alt: #0f1523;
    --border: #1f2937;
    --text: #e5e7eb;
    --muted: #9ca3af;
    --accent: #6366f1;
    --badge-bg: #1e293b;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Hiragino Kaku Gothic ProN", "Yu Gothic", sans-serif;
    font-size: 14px;
    line-height: 1.5;
  }
  .topbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 18px;
    background: var(--panel);
    border-bottom: 1px solid var(--border);
    position: sticky;
    top: 0;
    z-index: 20;
  }
  .title-wrap {
    display: flex;
    align-items: center;
    gap: 10px;
    font-weight: 600;
    font-size: 15px;
  }
  .pill {
    font-size: 12px;
    font-weight: 500;
    color: var(--muted);
    background: var(--badge-bg);
    border: 1px solid var(--border);
    padding: 2px 8px;
    border-radius: 999px;
  }
  .controls {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    padding: 10px 18px;
    background: var(--panel-alt);
    border-bottom: 1px solid var(--border);
  }
  input[type="search"], select {
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 7px 11px;
    font-size: 13px;
    outline: none;
  }
  input[type="search"] {
    flex: 1 1 280px;
    min-width: 200px;
  }
  input[type="search"]:focus, select:focus {
    border-color: var(--accent);
  }
  .table-wrap {
    width: 100%;
    overflow-x: auto;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }
  thead th {
    text-align: left;
    padding: 10px 16px;
    background: var(--panel);
    border-bottom: 1px solid var(--border);
    border-right: 1px solid var(--border);
    vertical-align: top;
    font-weight: 600;
  }
  thead th:last-child { border-right: none; }
  .col-audio { width: 380px; }
  .col-sub {
    display: block;
    font-size: 12px;
    font-weight: 400;
    color: var(--muted);
    margin-top: 2px;
  }
  tbody tr {
    border-bottom: 1px solid var(--border);
    transition: background 0.1s ease;
  }
  tbody tr:hover { background: rgba(255, 255, 255, 0.025); }
  tbody td {
    padding: 10px 16px;
    border-right: 1px solid var(--border);
    vertical-align: middle;
  }
  tbody td:last-child { border-right: none; }
  audio {
    width: 100%;
    height: 36px;
    display: block;
    filter: invert(0.92) hue-rotate(180deg);
    border-radius: 6px;
  }
  .meta-line {
    margin-top: 5px;
    font-size: 11.5px;
    color: var(--muted);
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .char-badge {
    display: inline-block;
    background: var(--badge-bg);
    color: #c7d2fe;
    border: 1px solid #312e81;
    border-radius: 4px;
    padding: 0 6px;
    font-size: 11px;
    font-weight: 600;
    margin-right: 6px;
  }
  .jp-text {
    font-size: 15px;
    color: var(--text);
    word-break: break-word;
  }
  .asr-sub {
    margin-top: 4px;
    font-size: 12px;
    color: var(--muted);
  }
  .pager {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 12px 18px;
    background: var(--panel);
    border-top: 1px solid var(--border);
    position: sticky;
    bottom: 0;
  }
  .pager-btns {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  button {
    background: var(--badge-bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 13px;
    cursor: pointer;
  }
  button:hover:not(:disabled) { border-color: var(--accent); }
  button:disabled { opacity: 0.4; cursor: default; }
  .empty {
    text-align: center;
    padding: 40px;
    color: var(--muted);
  }
  @media (max-width: 760px) {
    .col-audio { width: 250px; }
  }
</style>
</head>
<body>
  <div class="topbar">
    <div class="title-wrap">
      <span>Dataset Viewer</span>
      <span class="pill" id="titlePill">__TITLE__</span>
      <span class="pill" id="countPill">0 rows</span>
    </div>
    <div class="pill" id="statsPill"></div>
  </div>

  <div class="controls">
    <input type="search" id="searchInput" placeholder="Search this dataset (teks JP, voice_id, karakter)..." />
    <select id="charFilter">
      <option value="">All characters</option>
    </select>
    <select id="sortSelect">
      <option value="default">Sort: Default</option>
      <option value="dur_asc">Duration: Shortest first</option>
      <option value="dur_desc">Duration: Longest first</option>
      <option value="sim_asc">Similarity: Lowest first</option>
      <option value="sim_desc">Similarity: Highest first</option>
    </select>
  </div>

  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th class="col-audio">
            audio
            <span class="col-sub" id="durRange">audio · duration (s)</span>
          </th>
          <th>
            transcription
            <span class="col-sub" id="lenRange">string · lengths</span>
          </th>
        </tr>
      </thead>
      <tbody id="tbody"></tbody>
    </table>
    <div class="empty" id="emptyMsg" style="display:none;">Tidak ada data yang cocok.</div>
  </div>

  <div class="pager">
    <span class="pill" id="pageInfo">Page 1 / 1</span>
    <div class="pager-btns">
      <button id="prevBtn">Prev</button>
      <button id="nextBtn">Next</button>
    </div>
  </div>

<script>
const ROWS = __ROWS_JSON__;
const PAGE_SIZE = 50;

let filtered = ROWS.slice();
let page = 1;
let currentAudio = null;

const tbody = document.getElementById("tbody");
const emptyMsg = document.getElementById("emptyMsg");
const searchInput = document.getElementById("searchInput");
const charFilter = document.getElementById("charFilter");
const sortSelect = document.getElementById("sortSelect");
const countPill = document.getElementById("countPill");
const statsPill = document.getElementById("statsPill");
const durRange = document.getElementById("durRange");
const lenRange = document.getElementById("lenRange");
const pageInfo = document.getElementById("pageInfo");
const prevBtn = document.getElementById("prevBtn");
const nextBtn = document.getElementById("nextBtn");

function initFilters() {
  const counts = {};
  let minDur = Infinity, maxDur = 0, minLen = Infinity, maxLen = 0;
  for (const r of ROWS) {
    counts[r.speaker_en] = (counts[r.speaker_en] || 0) + 1;
    if (r.duration > 0) {
      if (r.duration < minDur) minDur = r.duration;
      if (r.duration > maxDur) maxDur = r.duration;
    }
    const l = r.text_jp.length;
    if (l < minLen) minLen = l;
    if (l > maxLen) maxLen = l;
  }
  const chars = Object.keys(counts).sort((a, b) => counts[b] - counts[a]);
  for (const c of chars) {
    const opt = document.createElement("option");
    opt.value = c;
    opt.textContent = `${c} (${counts[c]})`;
    charFilter.appendChild(opt);
  }
  if (ROWS.length > 0) {
    durRange.textContent = `audio · duration (s) [${minDur === Infinity ? 0 : minDur.toFixed(1)}s – ${maxDur.toFixed(1)}s]`;
    lenRange.textContent = `string · lengths [${minLen === Infinity ? 0 : minLen} – ${maxLen} chars]`;
    statsPill.textContent = `${chars.length} speakers`;
  }
}

function applyFilters() {
  const q = searchInput.value.trim().toLowerCase();
  const ch = charFilter.value;
  const sortMode = sortSelect.value;

  filtered = ROWS.filter(r => {
    if (ch && r.speaker_en !== ch) return false;
    if (!q) return true;
    return (
      r.text_jp.toLowerCase().includes(q) ||
      (r.asr_text && r.asr_text.toLowerCase().includes(q)) ||
      r.voice_id.toLowerCase().includes(q) ||
      r.speaker_en.toLowerCase().includes(q)
    );
  });

  if (sortMode === "dur_asc") filtered.sort((a, b) => a.duration - b.duration);
  else if (sortMode === "dur_desc") filtered.sort((a, b) => b.duration - a.duration);
  else if (sortMode === "sim_asc") filtered.sort((a, b) => (a.similarity ?? 1) - (b.similarity ?? 1));
  else if (sortMode === "sim_desc") filtered.sort((a, b) => (b.similarity ?? 0) - (a.similarity ?? 0));

  page = 1;
  render();
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function render() {
  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  if (page > totalPages) page = totalPages;
  const start = (page - 1) * PAGE_SIZE;
  const slice = filtered.slice(start, start + PAGE_SIZE);

  countPill.textContent = `${filtered.length} / ${ROWS.length} rows`;
  pageInfo.textContent = `Page ${page} / ${totalPages}`;
  prevBtn.disabled = page <= 1;
  nextBtn.disabled = page >= totalPages;

  if (slice.length === 0) {
    tbody.innerHTML = "";
    emptyMsg.style.display = "block";
    return;
  }
  emptyMsg.style.display = "none";

  const html = slice.map(r => {
    const simPart = r.similarity != null ? `<span>sim ${Number(r.similarity).toFixed(2)}</span>` : "";
    const durPart = r.duration ? `<span>${Number(r.duration).toFixed(2)}s</span>` : "";
    const asrPart = r.asr_text && r.asr_text !== r.text_jp
      ? `<div class="asr-sub">ASR: ${escapeHtml(r.asr_text)}</div>`
      : "";
    return `
      <tr>
        <td>
          <audio controls preload="none" src="${escapeHtml(r.rel_audio)}"></audio>
          <div class="meta-line">
            <span>${escapeHtml(r.voice_id)}.wav</span>
            ${durPart}
            ${simPart}
          </div>
        </td>
        <td>
          <div class="jp-text">
            <span class="char-badge">${escapeHtml(r.speaker_en)}</span>${escapeHtml(r.text_jp)}
          </div>
          ${asrPart}
        </td>
      </tr>
    `;
  }).join("");

  tbody.innerHTML = html;

  for (const aud of tbody.querySelectorAll("audio")) {
    aud.addEventListener("play", () => {
      if (currentAudio && currentAudio !== aud) {
        currentAudio.pause();
      }
      currentAudio = aud;
    });
  }
}

searchInput.addEventListener("input", applyFilters);
charFilter.addEventListener("change", applyFilters);
sortSelect.addEventListener("change", applyFilters);
prevBtn.addEventListener("click", () => { if (page > 1) { page--; render(); window.scrollTo(0, 0); } });
nextBtn.addEventListener("click", () => { page++; render(); window.scrollTo(0, 0); });

initFilters();
render();
</script>
</body>
</html>
"""


def load_rows(dataset_dir: pathlib.Path) -> list[dict]:
    report_path = dataset_dir / "matched_report.json"
    list_path = dataset_dir / "all_characters.list"

    report_map: dict[str, dict] = {}
    if report_path.exists():
        for item in json.loads(report_path.read_text(encoding="utf-8")):
            vid = item.get("voice_id", "")
            if vid:
                report_map[vid] = item

    rows: list[dict] = []
    if list_path.exists():
        for line in list_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            parts = line.split("|", 3)
            if len(parts) < 4:
                continue
            wav_str, speaker_en, _lang, text_jp = parts
            wav_path = pathlib.Path(wav_str)
            voice_id = wav_path.stem
            rel_audio = f"{speaker_en}/wavs/{wav_path.name}"
            meta = report_map.get(voice_id, {})
            rows.append({
                "voice_id": voice_id,
                "speaker_en": speaker_en,
                "text_jp": text_jp,
                "asr_text": meta.get("asr_text", ""),
                "duration": meta.get("duration", 0.0),
                "similarity": meta.get("similarity", None),
                "rel_audio": rel_audio,
            })
    elif report_map:
        for vid, meta in report_map.items():
            sp = meta.get("speaker_en", "unknown")
            rows.append({
                "voice_id": vid,
                "speaker_en": sp,
                "text_jp": meta.get("text_jp", ""),
                "asr_text": meta.get("asr_text", ""),
                "duration": meta.get("duration", 0.0),
                "similarity": meta.get("similarity", None),
                "rel_audio": f"{sp}/wavs/{vid}.wav",
            })

    return rows


def generate_for_dir(dataset_dir: pathlib.Path) -> pathlib.Path:
    rows = load_rows(dataset_dir)
    if not rows:
        raise FileNotFoundError(f"Tidak ada all_characters.list / matched_report.json di {dataset_dir}")

    title = f"{dataset_dir.parent.name} / {dataset_dir.name}"
    html = HTML_TEMPLATE.replace("__TITLE__", title).replace(
        "__ROWS_JSON__", json.dumps(rows, ensure_ascii=False)
    )
    out_path = dataset_dir / "index.html"
    out_path.write_text(html, encoding="utf-8")
    print(f"Generated {out_path} ({len(rows)} rows)")
    return out_path


def main() -> None:
    targets = [pathlib.Path(arg) for arg in sys.argv[1:]]
    if not targets:
        targets = [
            pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol0\gpt_sovits"),
            pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol1\gpt_sovits"),
        ]
    for t in targets:
        if t.exists():
            generate_for_dir(t)
        else:
            print(f"Skip (not found): {t}")


if __name__ == "__main__":
    main()
