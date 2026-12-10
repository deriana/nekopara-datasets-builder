"""Romaji + arti singkat (bahasa Indonesia) untuk istilah panggilan / kata ganti di halaman review.

Bukan konverter umum: kanji hanya dikenali dari daftar `WORDS` (nama dan panggilan yang muncul di naskah);
kana dikonversi dengan tabel Hepburn sederhana.
"""
from __future__ import annotations

NAMES = {  # nama karakter -> ejaan resmi
    "ショコラ": "Chocola", "バニラ": "Vanilla", "アズキ": "Azuki", "メイプル": "Maple", "シナモン": "Cinnamon",
    "ココナツ": "Coconut", "フレーズ": "Fraise", "時雨": "Shigure", "嘉祥": "Kashou", "水無月": "Minaduki",
}
WORDS = {  # kata ber-kanji / bentuk tetap -> romaji
    "ご主人様": "goshujin-sama", "ご主人さま": "goshujin-sama", "ご主人": "goshujin",
    "お兄ちゃん": "onii-chan", "お兄様": "onii-sama", "お兄さん": "onii-san",
    "兄様": "nii-sama", "兄さま": "nii-sama", "兄さん": "nii-san",
    "お姉ちゃん": "onee-chan", "姉さん": "nee-san", "店長": "tenchou", "旦那様": "danna-sama",
    "私": "watashi", "自分": "jibun", "俺": "ore", "僕": "boku", "様": "sama",
}
SUFFIX = {"ちゃん": "chan", "さん": "san", "さま": "sama", "様": "sama", "くん": "kun", "君": "kun",
          "お姉ちゃん": "onee-chan", "姉さん": "nee-san", "先輩": "senpai"}

GLOSS = {
    "ご主人様": "Tuan / Majikan — sangat sopan (-sama)",
    "ご主人さま": "Tuan / Majikan — sangat sopan (-sama)",
    "ご主人": "Tuan / Majikan — tanpa -sama, lebih akrab",
    "お兄ちゃん": "Kakak (laki-laki) — akrab, manja",
    "兄様": "Kakak (laki-laki) — sangat sopan/hormat",
    "兄さま": "Kakak (laki-laki) — sangat sopan/hormat",
    "兄さん": "Kakak (laki-laki) — sopan biasa",
    "店長": "Bos / manajer toko",
    "あたし": "aku — perempuan, santai",
    "アタシ": "aku — perempuan, santai (ditulis katakana: kesan tegas/kasar)",
    "わたし": "aku / saya — netral",
    "私": "saya / aku — netral, bisa formal",
    "わたくし": "saya — sangat formal / anggun",
    "ぼく": "aku — gaya laki-laki / tomboy",
    "僕": "aku — gaya laki-laki / tomboy",
    "俺": "aku / gue — laki-laki, kasual",
    "うち": "aku (dialek/feminin) ATAU 'rumah / kami' — sering salah tangkap",
    "ウチ": "aku (dialek/feminin) ATAU 'rumah / kami' — sering salah tangkap",
    "自分": "'diri sendiri' — biasanya BUKAN kata ganti; sering salah tangkap",
    "(nama sendiri)": "menyebut diri dengan namanya sendiri (gaya imut/kekanakan)",
}
SUFFIX_GLOSS = {
    "": "nama saja tanpa embel-embel — akrab (atau ketus)",
    "ちゃん": "-chan — akrab / sayang (biasanya ke yang lebih muda atau teman dekat)",
    "さん": "-san — sopan biasa",
    "さま": "-sama — sangat hormat", "様": "-sama — sangat hormat",
    "くん": "-kun — akrab (biasanya ke laki-laki)", "君": "-kun — akrab (biasanya ke laki-laki)",
    "お姉ちゃん": "kakak perempuan — akrab", "姉さん": "kakak perempuan — sopan", "先輩": "senior",
}

_H = ("あいうえお かきくけこ さしすせそ たちつてと なにぬねの はひふへほ まみむめも や ゆ よ らりるれろ わ を ん "
      "がぎぐげご ざじずぜぞ だぢづでど ばびぶべぼ ぱぴぷぺぽ ぁぃぅぇぉ")
_R = ("a i u e o ka ki ku ke ko sa shi su se so ta chi tsu te to na ni nu ne no ha hi fu he ho ma mi mu me mo "
      "ya yu yo ra ri ru re ro wa wo n ga gi gu ge go za ji zu ze zo da ji zu de do ba bi bu be bo pa pi pu pe po "
      "a i u e o")
KANA = dict(zip([c for c in _H if c != " "], _R.split()))
DIGRAPH = {"ゃ": "ya", "ゅ": "yu", "ょ": "yo"}


def _hira(ch: str) -> str:
    o = ord(ch)
    return chr(o - 0x60) if 0x30A1 <= o <= 0x30F6 else ch  # katakana -> hiragana


def kana_to_romaji(s: str) -> str:
    out: list[str] = []
    double = False
    for ch in s:
        h = _hira(ch)
        if h == "っ":
            double = True
            continue
        if h in DIGRAPH and out and out[-1].endswith("i"):
            prev = out.pop()  # き+ゃ -> kya, し+ゃ -> sha, じ+ゃ -> ja
            out.append(prev[:-1] + (DIGRAPH[h][1:] if prev in ("shi", "chi", "ji") else DIGRAPH[h]))
            continue
        if h == "ー" and out:
            out.append(out[-1][-1])
            continue
        r = KANA.get(h, ch)
        if double and r and r[0].isalpha():
            r = ("t" if r.startswith("ch") else r[0]) + r
        double = False
        out.append(r)
    return "".join(out)


def to_romaji(term: str) -> str:
    """Romaji yang mudah dibaca; nama karakter memakai ejaan resmi, honorifik dipisah dengan '-'."""
    if term.startswith("("):
        return term
    if term in WORDS:
        return WORDS[term]
    for jp, en in sorted(NAMES.items(), key=lambda x: -len(x[0])):
        if term.startswith(jp):
            rest = term[len(jp):]
            if not rest:
                return en
            suf = SUFFIX.get(rest) or WORDS.get(rest) or kana_to_romaji(rest)
            return f"{en}-{suf}"
    return kana_to_romaji(term)


def gloss(term: str) -> str:
    """Arti singkat; untuk nama+embel-embel diambil dari arti embel-embelnya."""
    if term in GLOSS:
        return GLOSS[term]
    for jp in sorted(NAMES, key=len, reverse=True):
        if term.startswith(jp):
            rest = term[len(jp):]
            return SUFFIX_GLOSS.get(rest, "")
    return ""
