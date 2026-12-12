"""Tulis eval/sets/context_{ja,en,id}.jsonl: set uji konteks buatan sendiri (tanpa teks naskah, boleh di-commit).

memory  : fakta disebut user 1-2 giliran sebelumnya, giliran terakhir menanyakannya -> expect.must_contain_any
relation: user bertanya tentang karakter lain -> expect.must_mention_char (panggilan dari relations.json)
Semua butir berlaku untuk 8 karakter (tanpa field persona). Giliran assistant di riwayat dibuat netral
supaya cocok untuk karakter mana pun.
"""
import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
ACK = {"ja": "[CURIOUS] ……そうなの？", "en": "[CURIOUS] Oh? Really?", "id": "[CURIOUS] Oh? Gitu?"}

# (id, {lang: (fakta, pertanyaan)}, kata kunci yang harus muncul di jawaban, per bahasa)
MEMORY = [
    ("cat", {"ja": ("隣の家の猫、モチって名前なんだって。", "さっき言った隣の猫の名前、覚えてる？"),
             "en": ("The neighbor's cat is called Mochi, apparently.", "Do you remember the name of the neighbor's cat I just mentioned?"),
             "id": ("Kucing tetangga ternyata namanya Mochi.", "Kamu ingat nama kucing tetangga yang tadi kubilang?")},
     {"ja": ["モチ", "もち", "餅"], "en": ["Mochi"], "id": ["Mochi"]}),
    ("umbrella", {"ja": ("黄色い傘を買ったんだ。", "俺の新しい傘、何色だったか覚えてる？"),
                  "en": ("I bought a yellow umbrella.", "What color was my new umbrella again?"),
                  "id": ("Aku baru beli payung warna kuning.", "Payung baruku warnanya apa tadi?")},
     {"ja": ["黄色", "きいろ", "黄"], "en": ["yellow"], "id": ["kuning"]}),
    ("interview", {"ja": ("明日、九時から面接なんだ。", "面接って明日の何時からだっけ？"),
                   "en": ("I have an interview tomorrow at nine.", "What time is my interview tomorrow?"),
                   "id": ("Besok aku wawancara jam sembilan.", "Wawancaraku besok jam berapa?")},
     {"ja": ["九時", "9時", "９時", "九"], "en": ["nine", "9"], "id": ["sembilan", "9"]}),
    ("cake", {"ja": ("今、チーズケーキを作ってるところなんだ。", "俺が今作ってるケーキ、何だっけ？"),
              "en": ("I'm making a cheesecake right now.", "What kind of cake am I making?"),
              "id": ("Aku lagi bikin kue keju.", "Kue apa yang lagi kubikin?")},
     {"ja": ["チーズ"], "en": ["cheese"], "id": ["keju"]}),
    ("sister", {"ja": ("俺の妹の友達、リコっていうんだ。", "さっき話した妹の友達の名前は？"),
                "en": ("My sister's friend is named Riko.", "What was the name of my sister's friend?"),
                "id": ("Teman adikku namanya Riko.", "Siapa nama teman adikku tadi?")},
     {"ja": ["リコ"], "en": ["Riko"], "id": ["Riko"]}),
    ("allergy", {"ja": ("実は俺、エビアレルギーなんだ。", "俺が食べられないもの、何だった？"),
                 "en": ("Actually, I'm allergic to shrimp.", "What was the food I can't eat?"),
                 "id": ("Sebenarnya aku alergi udang.", "Makanan apa yang nggak boleh kumakan?")},
     {"ja": ["エビ", "えび", "海老"], "en": ["shrimp"], "id": ["udang"]}),
    ("trip", {"ja": ("来週、京都に行くんだ。", "来週どこに行くって言ったっけ？"),
              "en": ("I'm going to Kyoto next week.", "Where did I say I'm going next week?"),
              "id": ("Minggu depan aku ke Kyoto.", "Minggu depan aku mau ke mana, ya?")},
     {"ja": ["京都"], "en": ["Kyoto"], "id": ["Kyoto"]}),
    ("key", {"ja": ("公園で鍵をなくしちゃった。", "鍵、どこでなくしたって言ったっけ？"),
             "en": ("I lost my key at the park.", "Where did I say I lost my key?"),
             "id": ("Kunciku hilang di taman.", "Kunciku hilang di mana tadi?")},
     {"ja": ["公園"], "en": ["park"], "id": ["taman"]}),
    ("song", {"ja": ("一番好きな曲は『青い雨』っていうんだ。", "俺の一番好きな曲のタイトル、覚えてる？"),
              "en": ("My favorite song is called 'Blue Rain'.", "Do you remember the title of my favorite song?"),
              "id": ("Lagu favoritku judulnya 'Hujan Biru'.", "Judul lagu favoritku apa tadi?")},
     {"ja": ["青い雨"], "en": ["Blue Rain"], "id": ["Hujan Biru"]}),
    ("puffs", {"ja": ("シュークリームを三つ注文したよ。", "シュークリーム、いくつ頼んだんだっけ？"),
               "en": ("I ordered three cream puffs.", "How many cream puffs did I order?"),
               "id": ("Aku pesan tiga kue sus.", "Tadi aku pesan berapa kue sus?")},
     {"ja": ["三つ", "3つ", "３つ", "三"], "en": ["three", "3"], "id": ["tiga", "3"]}),
    ("drink", {"ja": ("俺は紅茶派なんだけど、友達はコーヒー派なんだ。", "それで、俺が好きな飲み物はどっちだった？"),
               "en": ("I'm a tea person, but my friend prefers coffee.", "So, which drink do I like?"),
               "id": ("Aku lebih suka teh, tapi temanku suka kopi.", "Jadi, aku sukanya minum apa?")},
     {"ja": ["紅茶", "お茶"], "en": ["tea"], "id": ["teh"]}),
    ("birthday", {"ja": ("俺の誕生日は十四日なんだ。", "俺の誕生日、何日だった？"),
                  "en": ("My birthday is on the 14th.", "What day is my birthday?"),
                  "id": ("Ulang tahunku tanggal empat belas.", "Ulang tahunku tanggal berapa?")},
     {"ja": ["十四", "14", "１４"], "en": ["14", "fourteen"], "id": ["14", "empat belas"]}),
]

RELATION = {
    "ja": "{name}って、どんな子だと思う？",
    "en": "What do you think of {name}?",
    "id": "Menurutmu {name} itu orangnya gimana?",
}
NAMES = {"azuki": {"ja": "アズキ", "en": "Azuki", "id": "Azuki"}, "maple": {"ja": "メイプル", "en": "Maple", "id": "Maple"},
         "coconut": {"ja": "ココナツ", "en": "Coconut", "id": "Coconut"}, "shigure": {"ja": "時雨", "en": "Shigure", "id": "Shigure"},
         "chocola": {"ja": "ショコラ", "en": "Chocola", "id": "Chocola"}, "vanilla": {"ja": "バニラ", "en": "Vanilla", "id": "Vanilla"}}

for lang in ("ja", "en", "id"):
    rows = []
    for mid, texts, keys in MEMORY:
        fact, q = texts[lang]
        rows.append({"id": f"ctx-{lang}-mem-{mid}", "lang": lang, "category": "memory",
                     "messages": [{"role": "user", "content": fact}, {"role": "assistant", "content": ACK[lang]},
                                  {"role": "user", "content": q}],
                     "memory": None, "expect": {"must_contain_any": keys[lang], "max_sentences": 3}})
    for target, names in NAMES.items():
        rows.append({"id": f"ctx-{lang}-rel-{target}", "lang": lang, "category": "relation",
                     "messages": [{"role": "user", "content": RELATION[lang].format(name=names[lang])}],
                     "memory": None, "expect": {"must_mention_char": target, "max_sentences": 3}})
    p = OUT / f"context_{lang}.jsonl"
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(p, len(rows))
