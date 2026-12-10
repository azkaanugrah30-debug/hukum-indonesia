# CariPasal

**Cari pasal apa saja, dijelaskan dengan bahasa sehari-hari.**

Web app berbahasa Indonesia tentang hukum Indonesia — buka di iPad/HP tanpa instalasi.

🌐 **Live:** https://azkaanugrah30-debug.github.io/hukum-indonesia/

## Fitur

- **Cari Kasus** (fitur utama) — ketik kasus dengan bahasa sehari-hari (mis. *pembunuhan*, *mencuri motor*, *KDRT*, *penipuan online*, *narkoba*, *korupsi*), aplikasi menampilkan UU yang berlaku, pasal yang dikenakan, dan ancaman pidananya.
- **Cari Undang-Undang** — indeks lengkap **1.903 UU** (nomor, tahun, judul, status, tautan resmi), bisa dicari dan difilter berdasarkan status.
- **UU Unggulan** — 29 undang-undang yang paling sering dicari, dibahas dengan ringkasan bahasa sederhana + pasal-pasal penting.
- **Tanya Hukum** (chatbot) — chatbot rule-based di dalam aplikasi: tanya dengan bahasa sehari-hari, dijawab dari data terverifikasi + tautan ke halaman UU di aplikasi dan dokumen resmi (JDIH DPR / JDIH BPK / PDF asli). Tanpa API key, tanpa backend.
- **Kuis Hukum** — 5 soal pilihan ganda dari data terverifikasi.

## Data

| File | Isi |
|---|---|
| `data/laws.json` | Indeks 1.903 UU (nomor, tahun, judul, status, tautan pasal.id) |
| `data/cases.json` | 61 kasus → UU + pasal + ancaman pidana + cara melapor |
| `data/featured.json` | 29 UU unggulan (ringkasan + pasal penting + tautan resmi) |
| `data/quiz.json` | 5 soal kuis |

Semua pasal dan ancaman pidana **diverifikasi dari teks resmi UU** (peraturan.info / pasal.id) pada 9 Desember 2026. Yang belum terverifikasi **tidak dimasukkan** — misalnya:

- Pasal pidana penyerobotan/pemalsuan sertifikat tanah (KUHP baru) — belum diverifikasi, kasus sengketa tanah hanya disajikan lewat jalur perdata (KUHPerdata Pasal 1365).
- Pasal-pasal kunci KUHAP baru (UU No. 20 Tahun 2025) — belum diverifikasi satu per satu; hanya metadata + ringkasan.
- Sanksi pidana upah di bawah UMP — disajikan sebagai sanksi administratif tanpa angka pidana (belum diverifikasi).
- Parkir liar — tidak ada pasal terverifikasi, tidak dimasukkan.

**Catatan transisi KUHP:** UU ITE Pasal 27 ayat (1), 27A, 28 ayat (2)–(3), 36, 45 ayat (1),(2),(4),(5),(6),(7), dan 45A ayat (2),(3) berlaku hanya sampai KUHP baru (UU 1/2023) berlaku, yaitu 2 Januari 2026. Sejak itu, tindak pidana tersebut beralih ke KUHP (mis. pencemaran online → KUHP Pasal 433, judi online → KUHP Pasal 426/427, ujaran kebencian → KUHP Pasal 242/243).

**Tautan PDF langsung yang terverifikasi:** 1 — UU No. 1 Tahun 2023 (KUHP), salinan resmi via JDIH Banten. UU lainnya menaut ke halaman daftar dokumen resmi JDIH DPR per tahun (pola URL terverifikasi) — tidak ada URL PDF yang ditebak.

## Teknologi

Statis, tanpa backend, tanpa API key. HTML + CSS + JavaScript murni. Data di `data/*.json` agar mudah ditambah.

## Disclaimer

Informasi di situs ini bersifat edukasi umum, **BUKAN nasihat hukum**. Putusan akhir ada di pengadilan; konsultasikan ke advokat untuk kasus nyata.
