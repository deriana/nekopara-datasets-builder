"""Utilitas bersama: config, JSONL, pembersihan teks."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Iterable, Iterator

REPO = Path(__file__).resolve().parent.parent
CONFIG = REPO / "config"
EMOTIONS = ["NEUTRAL", "HAPPY", "SHY", "SAD", "ANGRY", "CURIOUS", "SURPRISED"]

# Kata sugestif per baris (EN/JP). Di adegan non-dewasa, percakapan yang memuatnya DIBUANG dari dataset companion
# (non-R18) dan selalu diantrekan di halaman review. Diperluas 2026-12-10 dari review langkah 7 (ciuman, birahi,
# bra, menjilat, mandi bersama). Kata kunci adegan R18 utuh ada di config/adult_keywords.txt.
SUGGESTIVE_RE = re.compile(
    r"\b(cock|dick|penis|vagina|clit\w*|nipples?|orgasm\w*|semen|ejaculat\w*|erection|slurp\w*|shlurp\w*|fuck\w*|"
    r"horny|lewd|lecher\w*|pervert\w*|masturbat\w*|sleeping with|sexy|sex|kiss(?:es|ed|ing)?|smooch\w*|in heat|"
    r"bras?|boob\w*|breasts?|lick\w*|mlem|naked|nude|underwear|panties|bath(?:e|ing)? (?:together|with))\b"
    r"|おちんちん|ペニス|乳首|射精|精液|勃起|セックス|発情|キス|ブラジャー|おっぱい|下着|パンツ|裸|エッチ|えっち|変態|舐め"
    # bunyi ciuman/jilatan (vol3/07 lolos filter tanpa ini); れろ hanya bila berdiri sendiri, bukan 入れろ/くれろ
    r"|(?<![ぁ-ゖァ-ヺ一-龯])れろ|ぢゅる|ちゅぱ",
    re.I)

_RUBY_RE = re.compile(r"\[ruby\s+text=\"[^\"]*\"\]")
_TAG_RE = re.compile(r"%[A-Za-z0-9_\-]*;|\[[a-z]+[^\]]*\]")
_BRACKETS = [("「", "」"), ("『", "』"), ("（", "）"), ("(", ")")]


def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_config(name: str) -> dict:
    p = CONFIG / name
    return load_json(p) if p.exists() else {}


def read_jsonl(path: Path) -> Iterator[dict]:
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def write_jsonl(path: Path, rows: Iterable[dict]) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    return n


def read_lines_config(path: Path) -> list[str]:
    if not Path(path).exists():
        return []
    return [l.strip() for l in Path(path).read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.lstrip().startswith("#")]


def key(d: dict, name: str, default=None):
    """Ambil key dict, toleran terhadap suffix NUL ("texts\\x00") dari dump PSB."""
    if not isinstance(d, dict):
        return default
    if name in d:
        return d[name]
    return d.get(name + "\x00", default)


def norm_name(s: str | None) -> str:
    return unicodedata.normalize("NFKC", s or "").strip().strip("\x00")


def outer_bracket(text: str) -> str:
    t = text.strip()
    for o, c in _BRACKETS:
        if t.startswith(o) and t.endswith(c):
            return o + c
    return ""


def clean_text(raw: str | None) -> str:
    """Buang tag KiriKiri (%xx; [ruby ...]), baris baru, kurung luar, spasi lebar."""
    if not raw:
        return ""
    s = _RUBY_RE.sub("", raw)
    s = _TAG_RE.sub("", s)
    s = s.replace("\\n", "").replace("\r", "").replace("\n", "")
    s = s.replace("　", " ").strip()
    br = outer_bracket(s)
    if br:
        s = s[1:-1].strip()
    return re.sub(r"\s{2,}", " ", s)


def norm_for_dedup(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    return re.sub(r"[\s、。！？!?…・,.~〜ー♪♡☆★「」『』（）()]", "", s)


def bigrams(s: str) -> set[str]:
    s = norm_for_dedup(s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def jaccard(a: str, b: str) -> float:
    A, B = bigrams(a), bigrams(b)
    return len(A & B) / len(A | B) if A and B else 0.0
