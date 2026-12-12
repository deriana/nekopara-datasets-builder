#!/usr/bin/env python3
"""Benchmark persona-lewat-prompt untuk beberapa base model di Ollama.

Menghitung gerbang wajib (tag, bahasa, thinking, panjang, markup, pengulangan,
terpotong) dan performa (tok/s, TTFT, cold start, VRAM). Lihat
docs/EVAL_PLAN_BASE_MODEL.md.

Contoh:
    python eval/run_eval.py --personas chocola,vanilla,maple --lang ja
    python eval/run_eval.py --only D_gemma4_e2b --limit 5
    python eval/run_eval.py --multiturn eval/sets/multiturn_ja.jsonl

Dependensi: stdlib; `lingua-language-detector` opsional (disarankan) untuk
deteksi bahasa. Tanpa lingua dipakai heuristik aksara (hanya ja vs latin).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import statistics
import time
import urllib.request
from collections import Counter
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
CONFIG_DIR = EVAL_DIR.parent / "config"
EMOTIONS = ["NEUTRAL", "HAPPY", "SHY", "SAD", "ANGRY", "CURIOUS", "SURPRISED"]
TAG_RE = re.compile(r"\[([A-Z_]+)\]")
LEAD_TAG_RE = re.compile(r"^\s*\[(" + "|".join(EMOTIONS) + r")\]\s*\S")
MARKUP_RE = re.compile(r"\*[^*\n]+\*|\([^)\n]*\)|（[^）\n]*）")
SENT_SPLIT_RE = re.compile(r"[。！？!?…]+|\.(?:\s|$)")
JA_CHAR_RE = re.compile(r"[぀-ヿ一-鿿]")
EMOJI_RE = re.compile(r"[\U0001F000-\U0001FFFF☀-➿]")

PROMPT_TEMPLATES = {
    "ja": {
        "identity": "あなたは「{name}」です。{role}",
        "personality": "性格:{traits}。",
        "style": "話し方:一人称は「{first_person}」。ユーザーを「{address}」と呼ぶ。{speech_style}",
        "rules_head": "ルール:",
        "rules": [
            "返事は必ず次のタグのどれか一つで始める:{tags}",
            "タグの後に1〜3文で返事する。",
            "必ず日本語で返事する。",
            "*動作* や (感情) などの記号は書かない。",
        ],
        "sep": "、",
        "memory_head": "[記憶]",
        "memory_empty": "(なし)",
        "relations_head": "[人間関係]",
        "relation_line": "- {name}:呼び方「{call}」。{view}",
        "relations_compact": "ほかの人の呼び方:{calls}。",
        "relation_view": "- {name}:{view}",
    },
    "id": {
        "identity": "Kamu adalah {name}. {role}",
        "personality": "Kepribadian: {traits}.",
        "style": "Gaya bicara: menyebut diri \"{first_person}\", memanggil user \"{address}\". {speech_style}",
        "rules_head": "Aturan:",
        "rules": [
            "Selalu awali balasan dengan tepat satu tag: {tags}",
            "Setelah tag, balas 1-3 kalimat.",
            "Selalu balas dalam bahasa Indonesia.",
            "Jangan menulis *aksi* atau (emosi).",
        ],
        "sep": ", ",
        "memory_head": "[Memori]",
        "memory_empty": "(kosong)",
        "relations_head": "[Hubungan]",
        "relation_line": "- {name}: kamu panggil \"{call}\". {view}",
        "relations_compact": "Panggilanmu ke yang lain: {calls}.",
        "relation_view": "- {name}: {view}",
    },
    "en": {
        "identity": "You are {name}. {role}",
        "personality": "Personality: {traits}.",
        "style": "Speech: refer to yourself as \"{first_person}\", call the user \"{address}\". {speech_style}",
        "rules_head": "Rules:",
        "rules": [
            "Always start the reply with exactly one tag: {tags}",
            "After the tag, reply in 1-3 sentences.",
            "Always reply in English.",
            "Do not write *actions* or (emotions).",
        ],
        "sep": ", ",
        "memory_head": "[Memory]",
        "memory_empty": "(none)",
        "relations_head": "[Relationships]",
        "relation_line": "- {name}: you call them \"{call}\". {view}",
        "relations_compact": "How you call others: {calls}.",
        "relation_view": "- {name}: {view}",
    },
}


# --------------------------------------------------------------------------- config

def _load_config(name: str) -> dict:
    path = CONFIG_DIR / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


RELATIONS = _load_config("relations.json").get("characters", {})
ID_STYLE = _load_config("id_style.json")


def _filled(v) -> str:
    """Nilai string yang terisi; kosong bila belum diisi (TODO/kosong)."""
    return v if isinstance(v, str) and v.strip() and not v.startswith("TODO") else ""


RELATION_MODES = ("dynamic", "compact", "full")
ALL_PERSONAS = ["chocola", "vanilla", "azuki", "maple", "cinnamon", "coconut", "shigure", "fraise"]
_MENTION_RE: dict[str, re.Pattern] = {}


def _others(persona_id: str) -> list[str]:
    return [c for c in RELATIONS if c not in (persona_id, "kashou")]


def _mention_re(char: str) -> re.Pattern:
    """Nama di semua bahasa + alias + panggilan yang dipakai karakter lain (mis. 'Nuts', 'Coco-chan', 'Azu')."""
    if char not in _MENTION_RE:
        info = RELATIONS.get(char, {})
        terms = {char, *(v for v in info.get("name", {}).values() if _filled(v)), *info.get("aliases", [])}
        for other in RELATIONS.values():
            terms |= {v for v in other.get("calls", {}).get(char, {}).values() if _filled(v)}
        terms = sorted({t for t in terms if t}, key=len, reverse=True)
        # \b tidak berlaku untuk huruf Jepang; batas kata hanya dipakai untuk istilah huruf Latin
        alts = [rf"\b{re.escape(t)}\b" if t.isascii() else re.escape(t) for t in terms]
        _MENTION_RE[char] = re.compile("|".join(alts), re.I)
    return _MENTION_RE[char]


def mentioned_chars(text: str, persona_id: str) -> list[str]:
    """Karakter lain yang disebut di `text` (nama, alias, atau julukan)."""
    return [c for c in _others(persona_id) if text and _mention_re(c).search(text)]


def relation_lines(persona_id: str, lang: str, mode: str = "full", context: str = "") -> list[str]:
    """Isi blok [Hubungan].

    full    : satu baris per karakter (panggilan + pandangan) — selalu semua (±700 token prompt di qwen2.5:3b).
    compact : satu baris panggilan saja.
    dynamic : baris panggilan + pandangan HANYA untuk karakter yang disebut di `context` (pesan terakhir).
              Diukur 2026-12-10: token prompt -37%, TTFT ±setengah, kualitas tidak terukur lebih buruk.
    """
    me = RELATIONS.get(persona_id, {})
    t = PROMPT_TEMPLATES[lang]

    def name_of(o: str) -> str:
        return _filled(RELATIONS.get(o, {}).get("name", {}).get(lang)) or o.capitalize()

    def call_of(o: str) -> str:
        return _filled(me.get("calls", {}).get(o, {}).get(lang))

    def view_of(o: str) -> str:
        return _filled(me.get("view_of", {}).get(o, {}).get(lang))

    if mode == "full":
        lines = []
        for o in _others(persona_id):
            if view_of(o) or call_of(o):
                lines.append(t["relation_line"].format(name=name_of(o), call=call_of(o) or name_of(o),
                                                       view=view_of(o)).rstrip())
        return lines
    calls = [name_of(o) if (call_of(o) or name_of(o)) == name_of(o) else f"{name_of(o)}={call_of(o)}"
             for o in _others(persona_id) if call_of(o)]
    lines = [t["relations_compact"].format(calls=", ".join(calls))] if calls else []
    if mode == "dynamic":
        lines += [t["relation_view"].format(name=name_of(o), view=view_of(o))
                  for o in mentioned_chars(context, persona_id) if view_of(o)]
    return lines


def address_ok(body: str, persona_id: str, lang: str) -> bool | None:
    """Jawaban tidak memakai panggilan-ke-user milik karakter LAIN (mis. Chocola menyebut 'お兄ちゃん').

    Panggilan sendiri dibuang dulu dari teks supaya panggilan yang lebih pendek dan merupakan bagian darinya
    (Chocola 'ご主人さま' memuat 'ご主人' milik Vanilla) tidak terhitung salah. None bila panggilan belum diisi."""
    own = _filled(RELATIONS.get(persona_id, {}).get("address_user", {}).get(lang))
    if not own:
        return None
    rest = re.sub(re.escape(own), " ", body, flags=re.I)
    for other, info in RELATIONS.items():
        term = _filled(info.get("address_user", {}).get(lang))
        if other in (persona_id, "kashou") or not term or term.lower() == own.lower() or "{user}" in term:
            continue  # panggilan berbasis nama ({user}, {user}さん) tidak bisa dibedakan dengan aman
        pat = rf"\b{re.escape(term)}\b" if term.isascii() else re.escape(term)
        # panggilan lain yang MEMUAT panggilan sendiri (Vanilla 'ご主人' vs Chocola 'ご主人さま') dicari di teks asli
        if re.search(pat, body if own.lower() in term.lower() else rest, re.I):
            return False
    return True


def expected_call(persona_id: str, target: str, lang: str) -> str:
    """Panggilan yang diharapkan saat persona menyebut karakter `target`."""
    me = RELATIONS.get(persona_id, {})
    return (_filled(me.get("calls", {}).get(target, {}).get(lang))
            or _filled(RELATIONS.get(target, {}).get("name", {}).get(lang))
            or target)


# --------------------------------------------------------------------------- prompt

def compile_system_prompt(persona: dict, memory: str | None, relations: str = "dynamic", context: str = "") -> str:
    t = PROMPT_TEMPLATES[persona["lang"]]
    tags = " ".join(f"[{e}]" for e in EMOTIONS)
    rules = [r.format(tags=tags) for r in t["rules"]] + list(persona.get("taboo", []))
    lines = [
        t["identity"].format(name=persona["name"], role=persona.get("role", "")),
        "",
        t["personality"].format(traits=t["sep"].join(persona.get("personality", []))),
        t["style"].format(
            first_person=persona.get("first_person", ""),
            address=persona.get("address_user_as", ""),
            speech_style=persona.get("speech_style", ""),
        ),
        "",
        t["rules_head"],
        *[f"- {r}" for r in rules],
    ]
    rel = relation_lines(persona["id"], persona["lang"], relations, context)
    if rel:
        lines += ["", t["relations_head"], *rel]
    lines += ["", t["memory_head"], memory or t["memory_empty"]]
    return "\n".join(lines)


CONTEXT_TURNS = 4  # mode dynamic: karakter yang disebut di N pesan terakhir ikut mendapat baris pandangan


def build_messages(persona: dict, user_msgs: list[dict], memory: str | None, relations: str = "dynamic") -> list[dict]:
    context = "\n".join(m["content"] for m in user_msgs[-CONTEXT_TURNS:])
    msgs = [{"role": "system", "content": compile_system_prompt(persona, memory, relations, context)}]
    for ex in persona.get("examples", []):
        if not (ex.get("user", "").strip() and ex.get("assistant", "").strip()):
            continue  # slot template yang belum diisi
        msgs.append({"role": "user", "content": ex["user"]})
        msgs.append({"role": "assistant", "content": ex["assistant"]})
    msgs.extend(user_msgs)
    return msgs


# --------------------------------------------------------------------------- ollama

def http_json(url: str, payload: dict | None = None, timeout: float = 300):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def chat(host: str, model: str, messages: list[dict], options: dict, defaults: dict) -> dict:
    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "think": defaults.get("think", False),
        "keep_alive": defaults.get("keep_alive", "30m"),
        "options": {
            "num_ctx": defaults["num_ctx"],
            "num_predict": defaults["num_predict"],
            "seed": defaults["seed"],
            **options,
        },
    }
    t0 = time.perf_counter()
    ttft = None
    content, thinking, final = [], [], {}
    with http_json(f"{host}/api/chat", payload) as resp:
        for raw in resp:
            if not raw.strip():
                continue
            chunk = json.loads(raw)
            if "error" in chunk:
                raise RuntimeError(chunk["error"])
            msg = chunk.get("message", {})
            if msg.get("thinking"):
                thinking.append(msg["thinking"])
            if msg.get("content"):
                if ttft is None:
                    ttft = time.perf_counter() - t0
                content.append(msg["content"])
            if chunk.get("done"):
                final = chunk
    return {
        "content": "".join(content),
        "thinking": "".join(thinking),
        "ttft_ms": round(ttft * 1000, 1) if ttft is not None else None,
        "eval_count": final.get("eval_count"),
        "eval_duration": final.get("eval_duration"),
        "prompt_eval_count": final.get("prompt_eval_count"),
        "load_duration": final.get("load_duration"),
        "done_reason": final.get("done_reason"),
    }


def vram_mb(host: str, model: str) -> float | None:
    try:
        with http_json(f"{host}/api/ps") as resp:
            for m in json.load(resp).get("models", []):
                if m.get("name") == model or m.get("model") == model:
                    return round(m.get("size_vram", 0) / 2**20)
    except Exception:
        pass
    return None


# --------------------------------------------------------------------------- metrics

_detector = None


def detect_lang(text: str) -> str:
    """Kode bahasa dominan, atau 'unk' bila terlalu pendek."""
    global _detector
    text = EMOJI_RE.sub("", TAG_RE.sub("", text)).strip()
    if len(text) < 10:
        return "unk"
    try:
        from lingua import Language, LanguageDetectorBuilder

        if _detector is None:
            _detector = LanguageDetectorBuilder.from_languages(
                Language.JAPANESE, Language.ENGLISH, Language.INDONESIAN, Language.MALAY
            ).build()
        lang = _detector.detect_language_of(text)
        if lang is None:
            return "unk"
        code = lang.iso_code_639_1.name.lower()
        return "id" if code == "ms" else code
    except ImportError:
        ja_ratio = len(JA_CHAR_RE.findall(text)) / max(len(text), 1)
        return "ja" if ja_ratio > 0.3 else "latin"


def has_repetition(text: str) -> bool:
    if JA_CHAR_RE.search(text):
        units, n = list(text.replace(" ", "")), 6
    else:
        units, n = text.lower().split(), 4
    grams = Counter(tuple(units[i : i + n]) for i in range(len(units) - n + 1))
    return any(c >= 3 for c in grams.values())


_FORMAL_RE = None


def is_formal(text: str) -> bool:
    """Ada penanda bahasa baku (config/id_style.json) di balasan bahasa Indonesia."""
    global _FORMAL_RE
    if _FORMAL_RE is None:
        words = ID_STYLE.get("formal_markers", [])
        _FORMAL_RE = re.compile(r"\b(" + "|".join(map(re.escape, words)) + r")\b", re.I) if words else re.compile(r"(?!)")
    return bool(_FORMAL_RE.search(text))


def score_reply(reply: dict, lang: str, expect: dict, persona_id: str | None = None) -> dict:
    text = reply["content"]
    tags = TAG_RE.findall(text)
    lead = LEAD_TAG_RE.match(text)
    tag_ok = bool(lead) and len(tags) == 1
    emotion = lead.group(1) if lead else None
    body = TAG_RE.sub("", text).strip()
    sentences = [s for s in SENT_SPLIT_RE.split(body) if s.strip()]
    max_sent = expect.get("max_sentences", 3)
    detected = detect_lang(body)
    unknown_tags = [t for t in tags if t not in EMOTIONS]
    out = {
        "tag_ok": tag_ok,
        "emotion": emotion,
        "emo_ok": (emotion in expect["emotion_any_of"]) if expect.get("emotion_any_of") else None,
        "len_ok": len(sentences) <= max_sent and len(body) <= 280,
        "lang_detected": detected,
        "lang_leak": detected not in ("unk", lang) and not (detected == "latin" and lang != "ja"),
        "think_leak": bool(reply["thinking"].strip()) or "<think>" in text,
        "markup": bool(MARKUP_RE.search(body)) or bool(unknown_tags),
        "repetition": has_repetition(body),
        "truncated": reply["done_reason"] not in (None, "stop"),
    }
    if expect.get("must_contain_any"):
        out["memory_ok"] = any(k.lower() in body.lower() for k in expect["must_contain_any"])  # "Kuning, ..." juga benar
    if lang == "id":
        out["formal"] = is_formal(body)
    if persona_id:
        out["address_ok"] = address_ok(body, persona_id, lang)
    target = expect.get("must_mention_char")
    if target and persona_id and target != persona_id and _mention_re(target).search(body):
        # hanya dinilai bila jawaban memang menyebut karakter itu: "Dia baik" tanpa nama itu wajar, bukan salah.
        # Yang diukur: panggilan yang dipakai sesuai relations.json (Chocola -> "Maple-chan", bukan "Maple").
        out["relation_ok"] = expected_call(persona_id, target, lang).lower() in body.lower()
    return out


def pct(rows: list[dict], key: str) -> float | None:
    vals = [r[key] for r in rows if r.get(key) is not None]
    return round(100 * sum(bool(v) for v in vals) / len(vals), 1) if vals else None


def quantile(vals: list[float], q: float) -> float | None:
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return None
    return round(vals[min(len(vals) - 1, int(q * len(vals)))], 1)


# --------------------------------------------------------------------------- runners

def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def load_persona(name: str, lang: str) -> dict:
    return json.loads((EVAL_DIR / "personas" / f"{name}.{lang}.json").read_text(encoding="utf-8"))


def run_single(host, cand, defaults, personas, items, out_f, relations="dynamic"):
    rows = []
    for persona in personas:
        for item in items:
            if item.get("persona") and item["persona"] != persona["id"]:
                continue  # butir khusus karakter (set heldout dari split test)
            msgs = build_messages(persona, item["messages"], item.get("memory"), relations)
            reply = chat(host, cand["model"], msgs, cand.get("options", {}), defaults)
            sc = score_reply(reply, item["lang"], item.get("expect", {}), persona["id"])
            row = {"persona": persona["id"], "item": item["id"], "category": item["category"], **reply, **sc}
            rows.append(row)
            out_f.write(json.dumps(row, ensure_ascii=False) + "\n")
            mark = "ok" if sc["tag_ok"] and not sc["lang_leak"] else "!!"
            print(f"  [{mark}] {persona['id']:<9} {item['id']:<16} {reply['content'][:60]!r}")
    return rows


def run_multiturn(host, cand, defaults, personas, scripts, out_f, relations="dynamic"):
    rows = []
    for persona in personas:
        for script in scripts:
            history: list[dict] = []
            for i, user_text in enumerate(script["turns"], start=1):
                history.append({"role": "user", "content": user_text})
                reply = chat(host, cand["model"], build_messages(persona, history, None, relations),
                             cand.get("options", {}), defaults)
                history.append({"role": "assistant", "content": reply["content"]})
                sc = score_reply(reply, script["lang"], {}, persona["id"])
                row = {"persona": persona["id"], "item": script["id"], "turn": i, **reply, **sc}
                rows.append(row)
                out_f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"  {persona['id']:<9} {script['id']}: {len(script['turns'])} giliran")
    return rows


def drift_summary(rows: list[dict]) -> str:
    by_turn: dict[int, list[dict]] = {}
    for r in rows:
        by_turn.setdefault(r["turn"], []).append(r)
    parts = [f"t{t}:tag{pct(rs, 'tag_ok')}/leak{pct(rs, 'lang_leak')}" for t, rs in sorted(by_turn.items())]
    return " ".join(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="http://localhost:11434")
    ap.add_argument("--models", default=str(EVAL_DIR / "models.json"))
    ap.add_argument("--only", help="key kandidat dipisah koma (default semua)")
    ap.add_argument("--personas", default="chocola,vanilla,maple", help="dipisah koma, atau 'all' (8 karakter)")
    ap.add_argument("--lang", default="ja")
    ap.add_argument("--set", help="file set uji (default eval/sets/chat_<lang>.jsonl)")
    ap.add_argument("--multiturn", help="file skrip multi-giliran; menggantikan --set")
    ap.add_argument("--limit", type=int, help="batasi jumlah item (uji cepat)")
    ap.add_argument("--prompt-ver", default="v1")
    ap.add_argument("--relations", choices=RELATION_MODES, default="dynamic",
                    help="blok [Hubungan]: dynamic (default) | compact | full")
    ap.add_argument("--hardware", default="RX 6600 8GB / Ollama Vulkan")
    ap.add_argument("--notes", default="")
    ap.add_argument("--seed", type=int, help="ganti seed sampling (default dari models.json); jalankan beberapa seed "
                                             "untuk melihat seberapa besar selisih yang hanya karena acak")
    args = ap.parse_args()

    cfg = json.loads(Path(args.models).read_text(encoding="utf-8"))
    defaults = cfg["defaults"]
    if args.seed is not None:
        defaults = {**defaults, "seed": args.seed}
        args.notes = f"{args.notes} seed={args.seed}".strip()
    cands = cfg["candidates"]
    if args.only:
        keep = set(args.only.split(","))
        cands = [c for c in cands if c["key"] in keep]
    names = ALL_PERSONAS if args.personas == "all" else args.personas.split(",")
    personas = [load_persona(p, args.lang) for p in names]

    set_path = Path(args.multiturn or args.set or EVAL_DIR / "sets" / f"chat_{args.lang}.jsonl")
    items = load_jsonl(set_path)[: args.limit] if args.limit else load_jsonl(set_path)

    try:
        with http_json(f"{args.host}/api/version") as r:
            ollama_ver = json.load(r).get("version", "?")
    except Exception as e:
        raise SystemExit(f"Ollama tidak bisa dihubungi di {args.host}: {e}")

    results_path = EVAL_DIR / "results.csv"
    fields = ["date", "run_id", "candidate", "model", "persona_ver", "prompt_ver", "eval_set", "n",
              "tag_ok", "emo_acc", "len_ok", "lang_leak", "think_leak", "markup", "repetition",
              "truncated", "memory_ok", "relation_ok", "formal_rate", "drift", "toks_per_s", "ttft_ms_p50", "ttft_ms_p95",
              "cold_start_ms", "vram_mb", "num_ctx", "ollama_ver", "hardware", "notes", "address_ok"]
    new_file = not results_path.exists()
    if not new_file:  # kolom baru (mis. address_ok) ditambahkan ke header lama; baris lama kosong di kolom itu
        with open(results_path, encoding="utf-8") as f:
            old = list(csv.DictReader(f))
        if old and set(fields) - set(old[0]):
            with open(results_path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows({k: r.get(k, "") for k in fields} for r in old)

    for cand in cands:
        run_id = f"{dt.datetime.now():%Y-%m-%d_%H%M}_{cand['key']}_{set_path.stem}"
        out_dir = EVAL_DIR / "outputs" / run_id
        out_dir.mkdir(parents=True, exist_ok=True)
        print(f"\n== {cand['key']} ({cand['model']}) -> {out_dir.relative_to(EVAL_DIR.parent)}")

        # Pemanasan: ukur cold start dengan model yang belum dimuat sebelumnya.
        warm = chat(args.host, cand["model"], [{"role": "user", "content": "hi"}],
                    cand.get("options", {}), {**defaults, "num_predict": 1})
        cold_ms = round((warm["load_duration"] or 0) / 1e6)

        with open(out_dir / "outputs.jsonl", "w", encoding="utf-8") as f:
            if args.multiturn:
                rows = run_multiturn(args.host, cand, defaults, personas, items, f, args.relations)
            else:
                rows = run_single(args.host, cand, defaults, personas, items, f, args.relations)

        speeds = [r["eval_count"] / (r["eval_duration"] / 1e9) for r in rows
                  if r.get("eval_count") and r.get("eval_duration")]
        emo_rows = [r for r in rows if r.get("category") in ("emotional", "heldout")]
        summary = {
            "date": f"{dt.date.today()}", "run_id": run_id, "candidate": cand["key"],
            "model": cand["model"], "persona_ver": ";".join(f"{p['id']}@{p.get('persona_schema_version', 1)}" for p in personas),
            "prompt_ver": f"{args.prompt_ver}+rel-{args.relations}", "eval_set": set_path.name, "n": len(rows),
            "tag_ok": pct(rows, "tag_ok"), "emo_acc": pct(emo_rows, "emo_ok"),
            "len_ok": pct(rows, "len_ok"), "lang_leak": pct(rows, "lang_leak"),
            "think_leak": pct(rows, "think_leak"), "markup": pct(rows, "markup"),
            "repetition": pct(rows, "repetition"), "truncated": pct(rows, "truncated"),
            "memory_ok": pct(rows, "memory_ok"), "relation_ok": pct(rows, "relation_ok"),
            "formal_rate": pct(rows, "formal"),
            "drift": drift_summary(rows) if args.multiturn else "",
            "toks_per_s": round(statistics.median(speeds), 1) if speeds else None,
            "ttft_ms_p50": quantile([r["ttft_ms"] for r in rows], 0.5),
            "ttft_ms_p95": quantile([r["ttft_ms"] for r in rows], 0.95),
            "cold_start_ms": cold_ms, "vram_mb": vram_mb(args.host, cand["model"]),
            "num_ctx": defaults["num_ctx"], "ollama_ver": ollama_ver,
            "hardware": args.hardware, "notes": args.notes, "address_ok": pct(rows, "address_ok"),
        }
        (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        with open(results_path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            if new_file:
                w.writeheader()
                new_file = False
            w.writerow(summary)
        # Lepas model dari VRAM sebelum kandidat berikutnya: kalau beberapa model tertahan bersamaan di GPU 8 GB,
        # sebagian layer pindah ke CPU dan tok/s kandidat berikutnya jadi tidak sebanding.
        try:
            chat(args.host, cand["model"], [], {}, {**defaults, "keep_alive": 0})
        except Exception:
            pass

        gates = [("tag_ok", ">=", 95), ("len_ok", ">=", 95), ("lang_leak", "<=", 2),
                 ("think_leak", "<=", 0), ("markup", "<=", 1), ("repetition", "<=", 1), ("truncated", "<=", 1)]
        print("  gerbang:", "  ".join(
            f"{k}={summary[k]}{'✓' if summary[k] is not None and (summary[k] >= t if op == '>=' else summary[k] <= t) else '✗'}"
            for k, op, t in gates))
        if summary["formal_rate"] is not None:
            print(f"  formal_rate={summary['formal_rate']}% (makin kecil makin santai; Maple boleh lebih tinggi)")
        for k in ("memory_ok", "relation_ok", "address_ok"):
            if summary[k] is not None:
                print(f"  {k}={summary[k]}%")
        print(f"  tok/s={summary['toks_per_s']} TTFT p50/p95={summary['ttft_ms_p50']}/{summary['ttft_ms_p95']} ms "
              f"cold={cold_ms} ms VRAM={summary['vram_mb']} MB")


if __name__ == "__main__":
    main()
