# Contoh emas terjemahan EN → ID

Satu file per karakter (`<karakter>.jsonl`). Dipakai `python -m nekods translate-id` sebagai contoh gaya:
LLM penerjemah lebih mengikuti contoh daripada aturan, jadi file ini yang paling menentukan hasil terjemahan.
Panduan: [`docs/ID_LANGUAGE_GUIDE.md`](../../docs/ID_LANGUAGE_GUIDE.md) §2–3.

## Cara mengisi

- Satu baris = satu contoh: `{"en": "...", "id": "...", "sumber": "..."}`.
- **en** — kalimat bahasa Inggris resmi dari game (`text_en`), diucapkan karakter ini.
- **id** — terjemahan Anda: bahasa Indonesia sehari-hari sesuai register karakter
  (`config/relations.json` → `register_id`, `slang_level`, `address_user`, `tics_id`).
- **sumber** — opsional: lokasi baris (mis. `vol1/01_02.scn/3/17`) atau catatan.
- Target 10–20 baris per karakter (maksimal 12 yang dipakai per prompt). Baris yang `en` atau `id`-nya
  kosong **dilewati**, jadi template boleh dibiarkan sebagian kosong. Hapus baris kosong yang tidak dipakai.
- Pilih variasi: salam, senang, sedih/khawatir, marah/ngambek, malu, menyebut Tuan/Kakak,
  menyebut karakter lain, kalimat panjang, dan kalimat sangat pendek.
- Jangan tulis ulang kalimat dari `eval/sets/` (set uji tidak boleh bocor ke data).

Contoh format (bukan terjemahan sungguhan):

```json
{"en": "Welcome home, Master! I waited for you, nya.", "id": "Tuan udah pulang! Chocola nungguin dari tadi, nya~", "sumber": "contoh"}
```

File ini berisi kalimat terjemahan Anda sendiri; kalimat EN-nya kutipan pendek dari game.
Commit hanya bila Anda nyaman (lihat `docs/RUN_ON_PC.md` §12).
