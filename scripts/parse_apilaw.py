#!/usr/bin/env python3
"""Parse teks lengkap UU (batang tubuh) dari api-law.crpg.info menjadi
data/law-texts/<id>.json — SATU PER SATU, dengan verifikasi tiap UU.

Latar: Azka menegaskan modal UU harus berisi teks pasal asli yang bisa dibaca
di dalam aplikasi (seperti modal kasus Pembunuhan), bukan cuma indeks +
tautan keluar. Sumber api-law.crpg.info menyajikan teks lengkap UU hasil
OCR dokumen resmi JDIH BPK dalam satu halaman HTML
(https://api-law.crpg.info/peraturan/uu/<nomor>/<tahun>).

Aturan kerja (perintah Azka):
- Proses UU benar-benar satu per satu, berurutan. Setiap UU: fetch -> parse
  -> verifikasi -> BARU simpan -> catat progres -> lanjut ke UU berikutnya.
- Satu UU gagal TIDAK BOLEH menghentikan proses dan TIDAK BOLEH merusak
  file UU lain. Gagal = lewati, catat alasannya.
- Progres disimpan setelah SETIAP UU (scripts/apilaw-progress.json) supaya
  proses bisa dilanjutkan kalau terputus tanpa mengulang.
- JANGAN pernah mengarang atau menebak isi pasal. JANGAN ubah isi hukum;
  yang dibersihkan hanya typo OCR mekanis yang sudah jelas.
- JANGAN sentuh app.js, index.html, data/featured.json, data/cases.json,
  data/laws.json. Hanya file baru di data/law-texts/*.json + script ini.

Format keluaran (sama seperti file law-texts yang sudah ada):
  {id, nama, sumber, jumlah_pasal, pasal: [{nomor, isi}, ...]}
  isi memakai "\\n" di antara ayat/butir.

Cara pakai:
  python3 parse_apilaw.py --one uu-27-2026 [--html /tmp/uu27-api.json]
  python3 parse_apilaw.py --featured [--limit N]
  python3 parse_apilaw.py --all [--limit N]     # urutan prioritas penuh
  python3 parse_apilaw.py --status              # ringkasan progres
"""
import html as _html
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAWS_JSON = os.path.join(BASE_DIR, "data", "laws.json")
FEATURED_JSON = os.path.join(BASE_DIR, "data", "featured.json")
TEXTS_DIR = os.path.join(BASE_DIR, "data", "law-texts")
PROGRESS_FILE = os.path.join(BASE_DIR, "scripts", "apilaw-progress.json")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
API_URL = "https://api-law.crpg.info/peraturan/uu/{nomor}/{tahun}"

# ---------------------------------------------------------------- fetch
def fetch(url, tries=3):
    """Ambil halaman via curl. Kembalikan (ok, body_or_error)."""
    for attempt in range(1, tries + 1):
        r = subprocess.run(
            ["curl", "-s", "-L", "-A", UA, "--max-time", "120", url],
            capture_output=True, text=True, timeout=180)
        body = r.stdout or ""
        if r.returncode == 0 and len(body) > 5000 and "<html" in body.lower():
            return True, body
        err = "curl rc=%s len=%d" % (r.returncode, len(body))
        if attempt < tries:
            time.sleep(5 * attempt)
    return False, err

# ---------------------------------------------------------------- teks
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"[ \t\r\f\v]+")

def html_to_text(h):
    """HTML -> teks biasa, jaga pemisah blok sebagai newline."""
    h = re.sub(r"(?is)<script.*?</script>", " ", h)
    h = re.sub(r"(?is)<style.*?</style>", " ", h)
    h = re.sub(r"(?i)</(p|div|li|tr|h[1-6]|section|article)>", "\n", h)
    h = re.sub(r"(?i)<br\s*/?>", "\n", h)
    h = TAG_RE.sub(" ", h)
    h = _html.unescape(h)
    lines = []
    for ln in h.split("\n"):
        ln = WS_RE.sub(" ", ln).strip()
        if ln:
            lines.append(ln)
    return "\n".join(lines)

FOOTER_SPAN = re.compile(
    r"PRES[\s\S]{0,25}?(?:REPUB|REFUB)[\s\S]{0,25}?ESI[A-Z,]*", re.I)
SK_TOKEN = re.compile(
    # token footer hasil scan: "SK No 252696 A", "SK No 3M882A",
    # "SK No 29284lA", "SK No 266,142 A", "SK No 250@7 A", "SK No 2%830 A".
    # Kode 4-8 karakter (digit + huruf hasil OCR + koma/@/%/{/; yang
    # aslinya digit), harus mengandung >=1 digit. Kode rujukan SK yang sah
    # (angka pendek + "/tahun" atau "Tahun") sengaja tidak ikut: kode
    # <4 karakter gagal, dan yang diikuti "/" atau "Tahun" diblokir.
    r"(?<![A-Z])SK\s+No\s*(?=[0-9A-Za-z,\.@%;{!]*\d)"
    r"[0-9A-Za-z][0-9A-Za-z,\.@%;{!]{3,7}"
    r"\s*[A-Z]?\b(?!\s*(?:/|\bTahun\b))")
PAGENUM_LINE = re.compile(r"^\s*-?\s*[0-9OoIlTt]{1,4}\s*-?\s*$")
FOOTER_LINE_ANCHOR = re.compile(r"PRES|REPUB|REFUB", re.I)

def _is_footer_line(ln):
    """Baris pendek yang isinya serpihan header/footer hasil scan
    ('PRESIDEN', 'REPUBUK INDONES]A', 'REFUBUK INDONESTA'). Baris isi
    asli hampir selalu panjang atau bercampur huruf kecil, jadi aman.
    Syarat huruf kecil sedikit (<=5) melindungi baris isi yang sah tapi
    pendek, mis. 'Republik Indonesia.' (15 huruf kecil) di teks bersih."""
    if len(ln) >= 40:
        return False
    if sum(c.islower() for c in ln) > 5:
        return False
    if FOOTER_LINE_ANCHOR.search(ln):
        return True
    if "INDONES" in ln.upper():
        return True
    return False

def strip_footers(s, drop_pagenum=True):
    """Buang header/footer halaman hasil scan ('PRESIDEN REPUBLIK
    INDONESIA', 'SK No292847A', nomor halaman '-3'). Span footer dikenali
    dari pola PRES...REPUB/REFUB...ESI dengan hampir tanpa huruf kecil
    (teks isi asli bercampur huruf kecil, jadi tidak ikut terbuang).
    Dipakai untuk KEDUA format: teks terstruktur AKN juga mengandung
    footer scan yang terselip di dalam div pasal (mis. 'SK No 252696 A
    PRESIDEN REPUBLIK INDONESIA' di tengah daftar definisi Pasal 1).
    drop_pagenum=False untuk teks terstruktur (baris angka polos berisiko
    baris isi yang sah di sana)."""
    def _repl(m):
        span = m.group(0)
        if len(span) <= 45 and sum(c.islower() for c in span) <= 5:
            return " "
        return span
    s = FOOTER_SPAN.sub(_repl, s)
    s = SK_TOKEN.sub(" ", s)
    out = []
    for ln in s.split("\n"):
        if drop_pagenum and PAGENUM_LINE.match(ln):
            continue
        if _is_footer_line(ln):
            continue
        # serpihan "Agar" polos (sisa potongan blok penutup setelah
        # token SK / PRESIDEN dibuang)
        if ln.strip() == "Agar":
            continue
        # judul BAB/Bagian/Paragraf yang isinya hanya titik-titik
        # (serpihan heading bagian berikutnya yang terselip)
        if re.match(r"^(BAB|BAGIAN|PARAGRAF)\s*[IVX0-9]*\s*[\.\s]*$",
                    ln.strip()):
            continue
        out.append(ln)
    return "\n".join(out)

def extract_amendment_intro(text):
    """Ambil kalimat pembuka Pasal I UU perubahan dari teks OCR
    (peraturan.info): 'Beberapa ketentuan dalam UU ... diubah sebagai
    berikut:' atau 'Undang-Undang Nomor ... diubah sebagai berikut:'.
    Dipakai untuk UU perubahan yang di api-law hanya ada div pasal-pasal
    yang diubah (tanpa Pasal I). Kembalikan isi Pasal 1 yang sudah
    dibersihkan, atau '' bila tidak ditemukan.
    Artefak OCR yang teramati: 'tseberapa' = 'Beberapa' ('Be' terbaca
    'tse') di awal intro."""
    m = re.search(r"Pas(?!s[a-zA-Z])[a-zA-Z,]{1,2}\s+I\b(.*?diubah sebagai berikut:)",
                  text, re.S)
    if not m:
        return ""
    intro = re.sub(r"\s+", " ", m.group(1)).strip()
    intro = re.sub(r"^tseberapa\b", "Beberapa", intro)
    intro = clean_isi(intro, 1, structured=False)
    return intro

def extract_batang_tubuh(text):
    """Potong teks ke batang tubuh saja: dari MEMUTUSKAN sampai PENJELASAN.
    Bila heading Penjelasan tidak ditemukan (mis. peraturan.info), potong
    di blok penutup pertama (Diundangkan di / TAMBAHAN LEMBARAN NEGARA)
    yang selalu mengikuti pasal terakhir.
    Bila penanda MEMUTUSKAN tidak ada (mis. UU pengesahan yang teks OCR-nya
    melompat dari judul langsung ke Pasal I), mulai dari penanda Pasal I /
    Pasal 1 pertama yang berupa heading (diikuti "(1)" atau isi pasal),
    bukan rujukan ("Pasal 10 UU ...", "Pasal 1 ayat ...").
    Kembalikan (ok, batang_tubuh_atau_alasan)."""
    m_start = re.search(r"MEMUTUSKAN", text)
    if not m_start:
        # fallback: heading Pasal I / Pasal 1 pertama
        m_start = re.search(
            r"Pas(?!s[a-zA-Z])[a-zA-Z,]{1,2}\s+(?:I|1)\b(?!\s*(?:ayat|huruf)\b)"
            r"(?=\s*(?:\(1\)|[A-Z(]))", text)
        if not m_start:
            return False, "tidak ditemukan penanda MEMUTUSKAN"
    rest = text[m_start.start():]
    m_end = re.search(r"PENJELASAN\s+ATAS\s+UNDANG-UNDANG", rest)
    if not m_end:
        m_end = re.search(r"Diundangkan di|TAMBAHAN LEMBARAN NEGARA", rest)
    if not m_end:
        # fallback: bagian disclaimer situs ("PENUTUP Disclaimer Dokumen
        # peraturan ini ...") yang mengikuti pasal terakhir pada halaman
        # peraturan.info UU pendek (mis. UU pengesahan 2 pasal). Frasa
        # "PENUTUP Disclaimer" spesifik untuk disclaimer situs, bukan
        # "BAB PENUTUP" di dalam naskah UU.
        m_end = re.search(r"PENUTUP\s+Disclaimer", rest)
    if not m_end:
        # fallback terakhir: halaman memuat naskah 2x (duplikat) sehingga
        # MEMUTUSKAN yang ditemukan ada di salinan kedua tanpa penutup —
        # mulai ulang dari Pasal I pertama di seluruh teks.
        m_alt = re.search(
            r"Pas(?!s[a-zA-Z])[a-zA-Z,]{1,2}\s+(?:I|1)\b(?!\s*(?:ayat|huruf)\b)"
            r"(?=\s*(?:\(1\)|[A-Z(]))", text)
        if m_alt and m_alt.start() < m_start.start():
            rest = text[m_alt.start():]
            m_end = re.search(r"PENJELASAN\s+ATAS\s+UNDANG-UNDANG", rest)
            if not m_end:
                m_end = re.search(r"Diundangkan di|TAMBAHAN LEMBARAN NEGARA", rest)
            if not m_end:
                m_end = re.search(r"PENUTUP\s+Disclaimer", rest)
    if not m_end:
        return False, "tidak ditemukan penanda PENJELASAN ATAS UNDANG-UNDANG"
    body = rest[:m_end.start()]
    return True, body

# ---------------------------------------------------------------- format 2: halaman terstruktur AKN
# Halaman api-law ada 2 format: (1) scan OCR ("SALINAN", penanda MEMUTUSKAN,
# teks di <p> berantakan); (2) terstruktur AKN — teks bersih di
# <div id="pasal-N"><div class="legal-content">...</div></div>, daftar isi
# di atas, tanpa Penjelasan di halaman yang sama. Format 2 dikenali dari
# adanya id="pasal-N".
from html.parser import HTMLParser

class _LegalHTML(HTMLParser):
    """Ubah isi <div class='legal-content'> jadi teks berbaris.
    <li> di dalam <ol> diberi nomor berurutan (1., 2., ...); <li> di dalam
    <ul> diberi '- '. Nomor tidak ada di teks sumber (CSS yang menampilkannya),
    jadi harus ditambahkan di sini."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines = []
        self._cur = ""
        self._stack = []  # tiap <ol> -> [counter]; <ul> -> None

    def _flush(self):
        if self._cur.strip():
            self.lines.append(self._cur.strip())
        self._cur = ""

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "br"):
            self._flush()
        elif tag == "ol":
            self._stack.append([0])
        elif tag == "ul":
            self._stack.append(None)
        elif tag == "li":
            self._flush()
            if self._stack and self._stack[-1] is not None:
                self._stack[-1][0] += 1
                self._cur = "%d. " % self._stack[-1][0]
            else:
                self._cur = "- "

    def handle_endtag(self, tag):
        if tag in ("p", "li"):
            self._flush()
        elif tag in ("ol", "ul"):
            if self._stack:
                self._stack.pop()

    def handle_data(self, data):
        self._cur += data

def legal_html_to_text(inner_html):
    p = _LegalHTML()
    p.feed(inner_html)
    p._flush()
    return "\n".join(p.lines)

# Penanda blok analisis wiki Inggris yang ditempel api-law di DALAM
# <div class="legal-content"> tiap pasal (setelah <hr />). Teks resmi UU
# tidak pernah mengandung frasa-frasa ini, jadi aman dipakai sebagai
# pemotong darurat bila <hr /> tidak ada / sudah terlewat.
WIKI_MARKERS = ("[[", "Definition of", "Parent Regulation", "Chapter:",
                "Status: Active", "Referenced Laws", "Applied In:",
                "Who Can Be Prosecuted", "What Constitutes")

def strip_wiki_block(text):
    """Buang teks mulai marker wiki pertama (bln. teks resmi)."""
    cut = None
    for m in WIKI_MARKERS:
        i = text.find(m)
        if i >= 0 and (cut is None or i < cut):
            cut = i
    if cut is not None:
        text = text[:cut]
    return text

def extract_structured(html):
    """Ekstrak pasal dari halaman format terstruktur.
    Kembalikan (ok, [(nomor:int, isi_html:str)], alasan). Bila ada nomor
    ganda (bagian Penjelasan ikut memakai id pasal yang sama), yang dipakai
    HANYA kemunculan pertama (batang tubuh selalu mendahului Penjelasan)."""
    # potong sebelum bagian Penjelasan bila ada
    m_pen = re.search(r"<h[1-6][^>]*>[^<]*PENJELASAN ATAS", html, re.I)
    if m_pen:
        html = html[:m_pen.start()]
    out = []
    seen = set()
    dropped = []
    for m in re.finditer(r'<div id="pasal-(\d+)"', html):
        num = int(m.group(1))
        if num in seen:
            dropped.append(num)
            continue
        m2 = re.search(r'<div class="legal-content">', html[m.start():])
        if not m2:
            return False, [], "pasal %d tanpa legal-content" % num
        start = m.start() + m2.end()
        # cari </div> penutup legal-content dengan hitung kedalaman
        j, depth = start, 1
        while depth > 0:
            k1 = html.find("<div", j)
            k2 = html.find("</div>", j)
            if k2 < 0:
                return False, [], "legal-content pasal %d tidak tertutup" % num
            if 0 <= k1 < k2:
                depth += 1
                j = k1 + 4
            else:
                depth -= 1
                j = k2 + 6
        seen.add(num)
        inner = html[start:j - 6]
        # <hr /> di AWAL legal-content adalah pemisah visual sebelum teks
        # resmi (mis. uu-41-2009 Pasal 21/31) — buang dulu <hr> di awal
        # supaya pemotongan blok wiki di bawah tidak mengosongkan pasal.
        inner = re.sub(r"^\s*(?:<hr\b[^>]*>\s*)+", "", inner, flags=re.I)
        # Blok analisis wiki Inggris ditempel di DALAM legal-content setelah
        # <hr /> pertama — potong di sana supaya hanya teks resmi yang
        # tersisa (mis. uu-31-1999 Pasal 1: 761 karakter pertama benar,
        # sisanya "Definition of Corporation ..." + "[[...]]").
        m_hr = re.search(r"<hr\b", inner, re.I)
        if m_hr:
            inner = inner[:m_hr.start()]
        out.append((num, inner))
    if not out:
        return False, [], "tidak ada div pasal"
    if dropped:
        out = [(n, t) for n, t in out]  # jaga urutan dokumen
        # simpan info duplikat yang dibuang untuk laporan
        extract_structured.dropped = sorted(set(dropped))
    else:
        extract_structured.dropped = []
    return True, out, ""

extract_structured.dropped = []

# ---------------------------------------------------------------- format 3: OCR dengan heading <h3>Pasal N</h3>
# Sebagian halaman OCR menandai tiap pasal dengan <h3>Pasal N</h3> (bukan
# penanda inline). Urutan DOM-nya bisa acak dan dokumen bisa ganda
# (2x salinan), jadi pasal dikumpulkan per nomor, duplikat diambil yang
# terpanjang, lalu diurutkan. Isi tiap pasal dipotong di penanda
# "Penjelasan Pasal", heading BAB/Bagian/Paragraf, dan blok penutup.
_H3_PASAL = re.compile(
    r"<h3[^>]*>\s*Pas(?!s[a-zA-Z])[a-zA-Z,]{1,2}\s*([0-9OoIlLTSs]+)\s*</h3>", re.I)
_SEG_CUT = re.compile(r"^(Penjelasan Pasal|BAB|Bagian|Paragraf)\b")
_PAGE_FOOTER = re.compile(r"DIVA\s*\||DIUNDUH PADA", re.I)
# baris yang hanya berisi rujukan UU lain ("UNDANG-UNDANG NOMOR 1 TAHUN
# 2022") — header halaman dari versi yang sudah diubah, bukan isi pasal.
_LAW_REF_LINE = re.compile(
    r"^(UNDANG-UNDANG|PERATURAN PEMERINTAH PENGGANTI UNDANG-UNDANG|"
    r"PERATURAN PEMERINTAH|PERATURAN PRESIDEN|KEPUTUSAN PRESIDEN)"
    r"\s+NOMOR\s+\d+\s+TAHUN\s+\d+\s*$", re.I)

def h3_segment_text(seg_html):
    """Teks isi dari segmen HTML antara dua heading <h3>Pasal</h3>."""
    text = html_to_text(seg_html)
    lines = []
    for ln in text.split("\n"):
        s = ln.strip()
        if not s:
            continue
        if _SEG_CUT.match(s):
            break
        if _PAGE_FOOTER.search(s):
            continue
        if _LAW_REF_LINE.match(s):
            continue
        if PAGENUM_LINE.match(s):
            continue
        lines.append(s)
    return "\n".join(lines)

def extract_h3_pasal(html):
    """Kembalikan (ok, [(nomor:int, isi:str)], alasan)."""
    matches = list(_H3_PASAL.finditer(html))
    if len(matches) < 5:
        return False, [], "hanya %d heading <h3>Pasal</h3>" % len(matches)
    by_num = {}
    outliers = []
    for i, m in enumerate(matches):
        try:
            num = int(_norm_num(m.group(1)))
        except ValueError:
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else len(html)
        seg = html[m.end():end]
        # potong segmen di heading BAB berikutnya (ada di dalam segmen)
        text = h3_segment_text(seg)
        if not text.strip():
            continue
        if 1 <= num <= 5000:
            by_num.setdefault(num, []).append(text)
        else:
            # nomor di luar jangkauan (mis. "Pasal 24510" = "Pasal 245" +
            # angka halaman "10" yang menempel) — coba perbaiki nanti
            outliers.append((num, text))
    if not by_num:
        return False, [], "tidak ada isi pasal pada heading <h3>"
    # perbaiki nomor outlier dengan membuang 1-2 digit akhir bila hasilnya
    # mengisi nomor yang hilang dalam urutan utama
    max_main = max(by_num)
    for num, text in outliers:
        s = str(num)
        for k in (1, 2):
            cand = int(s[:-k]) if len(s) > k else 0
            if 1 <= cand <= max_main and cand not in by_num:
                by_num[cand] = [text]
                break
    out = []
    for num in sorted(by_num):
        # duplikat (dokumen ganda): ambil versi terpanjang
        best = max(by_num[num], key=len)
        out.append((num, best))
    return True, out, ""

# Penanda "Pasal N" — OCR dokumen resmi ini sering mengacaukan ejaan "Pasal"
# (PasaJ, Pasd, PaseJ, Pase,L, PasaI) dan angka (1O3 -> 103, 3O5 -> 305,
# 8O -> 80, L72 -> 172, T4 -> 74, 2TO -> 270), bahkan menghilangkan spasi
# ("PasaJ22", "Pasa7224") atau membelah angka ("Pasal 1l 1" -> 111).
PASAL_RE = re.compile(r"[Pp]as(?!s[a-zA-Z])[a-zA-Z,]{1,2}\s*([0-9OoIlLTSs]+)")
REF_WORDS = re.compile(
    r"(dalam|dimaksud|pada|dengan|sesuai|menurut|berdasarkan|sebagaimana"
    r"|ayat|huruf|pasal)\s*$", re.I)

def _norm_num(tok):
    tok = tok.replace(" ", "")
    return (tok.replace("O", "0").replace("o", "0")
               .replace("I", "1").replace("l", "1").replace("L", "1")
               .replace("T", "7")
               .replace("S", "5").replace("s", "5"))

_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}

def _roman_value(tok):
    """Nilai angka Romawi bila tok murni huruf Romawi kapital (I, II, III,
    IV, V, ...). Dipakai untuk UU pengesahan/amandemen yang menulis
    'Pasal I' / 'Pasal II'. Hanya nilai 1-10 (yang dipakai di UU)."""
    if not tok or len(tok) > 4 or any(c not in _ROMAN for c in tok):
        return None
    total, prev = 0, 0
    for c in reversed(tok):
        v = _ROMAN[c]
        total = total - v if v < prev else total + v
        prev = max(prev, v)
    return total if 1 <= total <= 10 else None

def _repairs(num_s):
    """Kandidat tafsir nomor: utuh, buang 1 karakter depan, buang 2 karakter
    depan. Dipakai untuk penanda seperti 'Pasa7224' (huruf 'l' terbaca '7',
    nomor sebenarnya 224) — buang '7' depan menghasilkan 224. Normalisasi
    dulu (T->7, L->1) supaya token berawalan huruf seperti 'T4'/'L72'
    ikut tertafsir. Token Romawi murni ('I','II','III','IV','V') ditafsir
    dulu sebagai angka Romawi (UU pengesahan menulis 'Pasal I')."""
    norm = _norm_num(num_s)
    out = []
    rv = _roman_value(num_s)
    if rv is not None:
        out.append(rv)
    for cut in (0, 1, 2):
        t = norm[cut:]
        if t and t[0].isdigit():
            try:
                v = int(t)
                if v not in out:
                    out.append(v)
            except ValueError:
                pass
    return out

def split_pasal(body):
    """Bagi batang tubuh menjadi pasal-pasal lewat jalan sekuensial 1,2,3,...
    Angka yang terbelah spasi ('Pasal 1l 1') disambung dulu. Penanda yang
    nomornya jauh melompat tanpa tafsir yang cocok dianggap noise dan
    dilewati (bukan dianggap pasal baru) supaya satu artefak OCR tidak
    menelan sisa dokumen.
    Kembalikan (pasal_list, gaps, duplicates, n_candidates)."""
    # sambung angka yang terbelah spasi tepat sesudah penanda Pasal
    # (hanya bila bagian pertama berakhiran huruf OCR — "1l 1" -> "1l1";
    # "Pasal 2" + isi berawalan angka tidak ikut tersambung; "Pasal T4"
    # juga tidak tersambung karena T4 bukan angka terbelah)
    body = re.sub(r"([Pp]as(?!s[a-zA-Z])[a-zA-Z,]{1,2}\s*[0-9OoIlLTSs]+[OoIlLTSs])\s+([0-9OoIlLTSs]+)(?![a-zA-Z])",
                  r"\1\2", body)
    cands = [(m.start(), m.end(), m.group(1)) for m in PASAL_RE.finditer(body)]
    pasal = []
    gaps = []
    dups = []
    expected = 1
    cur_start = None
    cur_num = None
    for pos, end, num_s in cands:
        # penanda daftar isi ("Pasal 6...") — bukan heading pasal asli
        if body[end:end + 3] == "...":
            continue
        # nomor yang langsung disambung huruf dan diikuti rujukan UUD
        # ("Pasal 22E Undang-Undang Dasar...") — bukan nomor pasal UU ini.
        # (Pasal berhuruf asli seperti "Pasal 15A" tidak ikut terbuang.)
        if end < len(body) and body[end].isalpha() and \
                re.search(r"Undang-Undang Dasar|UUD\b", body[end:end + 60]):
            continue
        # rujukan silang ("Pasal 1 ayat (2)...", "Pasal 5 huruf a...") —
        # heading pasal asli tidak pernah diikuti "ayat"/"huruf"
        after = body[end:end + 8]
        if re.match(r"\s+(ayat|huruf)\b", after):
            continue
        reps = _repairs(num_s)
        if not reps:
            continue
        raw = reps[0]
        before = body[max(0, pos - 40):pos]
        if REF_WORDS.search(before):
            # rujukan ke pasal lain (mis. "diatur dalam Pasal 6")
            continue
        if not pasal and expected == 1 and raw != 1:
            # pasal pertama harus 1: rujukan pembukaan ("Pasal 18, Pasal 20
            # UUD ...") tidak boleh diterima sebagai pasal pertama, walau
            # lompatannya <=30. Bila heading Pasal 1 memang hilang, UU ini
            # gagal jujur (0 pasal) daripada tersimpan mulai Pasal 18.
            continue
        if expected in reps:
            num = expected
        elif raw < expected:
            # rujukan ke pasal sebelumnya
            continue
        elif raw - expected <= 30:
            # lompatan kecil yang wajar: catat yang hilang, terima raw
            gaps.extend(range(expected, raw))
            num = raw
        else:
            # lompatan tak wajar (mis. "Pasal 2141" = rujukan "Pasal 214
            # ayat (1)" yang menempel) — noise, lewati
            continue
        if cur_num is not None and num == cur_num:
            dups.append(num)
            continue
        if cur_start is not None:
            pasal.append((cur_num, body[cur_start:pos]))
        cur_start = pos
        cur_num = num
        expected = num + 1
    if cur_start is not None:
        pasal.append((cur_num, body[cur_start:]))
    return pasal, gaps, dups, len(cands)

# ---------------------------------------------------------------- bersih
# Perbaikan typo OCR mekanis — token persis yang sudah diamati, jangan ditebak.
TOKEN_FIXES = {
    "TAHVN": "TAHUN",
    "KETENAGAKER.JAAN": "KETENAGAKERJAAN",
    "KETENAGAKER.IiTAN": "KETENAGAKERJAAN",
    "KETENAGAKER.IAAN": "KETENAGAKERJAAN",
    "PELINDUNGAN": "PELINDUNGAN",
    "peringatantertulis": "peringatan tertulis",
    "dendaadministratif": "denda administratif",
    "asasnondiskriminasi": "asas nondiskriminasi",
    "peizinan": "perizinan",
    "bertqiuan": "bertujuan",
    "dimalsud": "dimaksud",
    "penlrusunan": "penyusunan",
    "pen5rusunan": "penyusunan",
    "pelaksanEran": "pelaksanaan",
    "negEua": "negara",
    "Peke{a/Buruh": "Pekerja/Buruh",
    "tqiuh": "tujuh",
    "Ketenagakedaan": "Ketenagakerjaan",
    # salah baca "angka"/"dalam" di UU perubahan (mis. uu-4-2026):
    # "Di antara angka 23 dan ang!<a 24", "ang$a 23a", "daLanrr Pasal 7"
    "ang!<a": "angka",
    "ang$a": "angka",
    "ang)<a": "angka",
    "angSa": "angka",
    "daLanrr": "dalam",
    "daJalrr": "dalam",
    "daTam": "dalam",
    "l.embaga": "Lembaga",
    "iz;rn": "izin",
}


def _fix_ocr_tokens(s, html=False):
    """Normalisasi salah baca OCR yang merusak pemisahan pasal dan isi:
    'Pasa1 4'/'Pasa12' -> 'Pasal 4'/'Pasal 2', 'Pasal 1O' -> 'Pasal 10',
    'l<' -> 'k' ('dimal<sud' -> 'dimaksud', 'angl<a' -> 'angka'),
    'je1as' -> 'jelas', 'pelalsanaan' -> 'pelaksanaan', 'an gka' -> 'angka'.
    Dipakai pada TEKS hasil ekstraksi dan — dengan html=True — pada HTML
    mentah. 'l<' TIDAK aman di HTML mentah karena juga muncul di tag
    ('Pasal</h3>'), jadi dilewati bila html=True."""
    s = re.sub(r"Pasa[l1I]\s*(\d+[A-Za-z]?)", r"Pasal \1", s)
    s = re.sub(r"\bPasal (\d+)O\b", r"Pasal \g<1>0", s)
    if not html:
        s = s.replace("l<", "k")
    s = s.replace("je1as", "jelas")
    s = s.replace("pelalsanaan", "pelaksanaan").replace("an gka", "angka")
    return s


YEAR_RE = re.compile(r"\b[12][0-9OoIl]{3}\b")

def _fix_year(m):
    tok = m.group(0)
    if any(c in tok for c in "OoIl"):
        return tok.replace("O", "0").replace("o", "0").replace("I", "1").replace("l", "1")
    return tok

def _join_wrapped(lines):
    """Sambung baris yang terpotong pindah halaman/paragraf di tengah
    kalimat, supaya tiap ayat/butir jadi satu baris (seperti format
    law-texts yang sudah ada). Tidak menyambung bila baris sebelumnya
    berakhir sempurna (. ! ? ; :) atau baris berikut memulai ayat/butir/
    nomor daftar/judul baru."""
    _NO_JOIN_NEXT = re.compile(
        r"^\(\d{1,2}\)|^[a-z]\.\s|^\d{1,2}\.\s|^(Pasal|BAB|Bagian|Paragraf)\b")
    out = []
    for ln in lines:
        if out:
            prev = out[-1]
            if prev and prev[-1] not in ".!?;:" and not _NO_JOIN_NEXT.match(ln):
                out[-1] = prev + " " + ln
                continue
        out.append(ln)
    return out

def _merge_bare_ayat(lines):
    """Baris yang isinya hanya penanda ayat '(1)' (sisa potongan halaman)
    digabung ke baris berikut; kalau tidak ada berikut, dibuang."""
    out = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if re.match(r"^\(\d{1,2}\)$", ln):
            if i + 1 < len(lines):
                out.append(ln + " " + lines[i + 1])
                i += 2
                continue
            i += 1
            continue
        out.append(ln)
        i += 1
    return out

def _drop_prefix_dup_lines(lines):
    """Buang baris yang merupakan pengulangan awal baris berikutnya —
    artefak pindah halaman OCR (mis. 'a. Undang-Undang. . .' diikuti
    'a. Undang-Undang Nomor 13 Tahun 2003 ...'). Perbandingan tanpa
    spasi supaya 'BABII ...' juga tertangkap sebagai ulangan 'BAB II ...'."""
    out = []
    for i, ln in enumerate(lines):
        if i + 1 < len(lines):
            core = re.sub(r"[\s.,;:]+$", "", ln)
            core_ns = re.sub(r"\s+", "", core)
            nxt_ns = re.sub(r"\s+", "", lines[i + 1])
            if 5 <= len(core_ns) < 60 and nxt_ns.startswith(core_ns):
                continue
        out.append(ln)
    return out

def _drop_junk_fragments(lines):
    """Buang serpihan OCR tanpa isi: baris 1 karakter ('J'), dan baris
    yang hanya potongan bernomor + '...' ('1(satu) ...') padahal teks
    lengkapnya ada di baris lain."""
    out = []
    for ln in lines:
        s = ln.strip()
        if len(re.sub(r"[^A-Za-z0-9]", "", s)) <= 1:
            continue
        if s.endswith("...") and len(re.sub(r"[^A-Za-z0-9]", "", s)) < 8:
            continue
        out.append(ln)
    return out

def _renumber_leading_definitions(lines):
    """Bila daftar bernomor di pasal ini mulai dari '3.' dan tepat dua
    baris definisi panjang mendahuluinya, beri nomor '1.' dan '2.'
    (OCR sering menghilangkan nomor 1-2 di Pasal 1 karena di margin)."""
    numbered = [i for i, ln in enumerate(lines)
                if re.match(r"^\d+\.\s", ln)]
    if not numbered or not lines[numbered[0]].startswith("3. "):
        return lines
    first = numbered[0]
    if first not in (2, 3):
        return lines
    if all(len(lines[i]) > 40 and lines[i].rstrip().endswith(".")
           for i in (first - 2, first - 1)):
        lines = lines[:]
        lines[first - 2] = "1. " + lines[first - 2]
        lines[first - 1] = "2. " + lines[first - 1]
    return lines

def clean_isi(s, nomor, structured=False):
    """Bersihkan isi satu pasal. structured=True untuk teks bersih format
    AKN: lewati semua perbaikan OCR (TOKEN_FIXES, tahun,
    persen, dll.) karena teksnya sudah bersih — perbaikan itu justru
    berisiko menghapus baris isi yang sah (mis. 'Republik Indonesia.').
    strip_footers TETAP dipakai untuk teks terstruktur (tanpa drop_pagenum):
    div pasal AKN mengandung footer scan terselip ('SK No... PRESIDEN
    REPUBLIK INDONESIA'), dan guard huruf-kecil di dalamnya melindungi
    baris isi yang sah."""
    # buang footer scan yang terselip di dalam div pasal (kedua format)
    s = strip_footers(s, drop_pagenum=not structured)
    # normalisasi salah baca OCR ('Pasa12', 'l<', 'je1as', ...) — pola ini
    # tidak mungkin muncul dalam teks resmi yang benar.
    s = _fix_ocr_tokens(s)
    # buang cap footer unduhan hukumonline yang menempel DI TENGAH kalimat
    # ("... Perusahaan 3 / 37 MOVA | DIUNDUH PADA 14 OKTOBER 2025
    # www.hukumonline.com Yang dimaksud ...") — hapus SUBSTRING-nya, bukan
    # barisnya, supaya teks resmi di sekitarnya tetap utuh.
    s = re.sub(r"\d{1,3}\s*/\s*\d{1,3}\s+(?:DIVA|MOVA)\s*\|\s*DIUNDUH PADA\s+\d{1,2}\s+[A-Z]+\s+\d{4}",
               " ", s)
    s = re.sub(r"(?:DIVA|MOVA)\s*\|\s*DIUNDUH PADA\s+\d{1,2}\s+[A-Z]+\s+\d{4}", " ", s)
    s = re.sub(r"www\.hukumonline\.com\S*", " ", s)
    s = re.sub(r"\bPage\s+\d+\b", " ", s, flags=re.I)
    # footer unduhan DJPP (varian domain lama/baru + djpp.info) — sama
    # seperti hukumonline, menempel di tengah kalimat pasal.
    s = re.sub(r"(?:https?://)?(?:www\.)?djpp\.(?:depkumham|kemenkumham)\.go\.id\S*",
               " ", s)
    s = re.sub(r"(?:https?://)?(?:www\.)?djpp\.info\S*", " ", s)
    # cap "epkumham.go" (fragmen URL DJPP yang tercetak sebagai stempel di
    # tengah kalimat: "Pemilihanepkumham.go Umum" -> "Pemilihan Umum") dan
    # bar navigasi situs DJPP di akhir teks ("ke atas (c)2010 Ditjen PP ::
    # ... Kembali Perundang-undangan ...").
    s = s.replace("epkumham.go", "")
    s = re.sub(r"\s*ke atas\s*\(c\)\d{4} Ditjen PP.*", "", s, flags=re.S)
    # nomor halaman telanjang "N / NN" (denominator >= 10; pecahan asli
    # seperti "2/3" berpenyebut kecil dan tidak ikut terhapus; "1/2024"
    # juga aman karena \b gagal di tengah angka).
    s = re.sub(r"\b\d{1,3}\s*/\s*\d{2,3}\b", " ", s)
    # buang blok penutup (pengundangan) bila menempel di pasal terakhir.
    # Berlaku untuk kedua format: di halaman terstruktur pun blok penutup
    # kadang ikut masuk ke dalam div pasal terakhir.
    for pat in (r"Diundangkan di", r"TAMBAHAN LEMBARAN NEGARA",
                r"Agar\s+\w+\s+orang\s+mengetahuinya", r"Disahkan di Jakarta"):
        m = re.search(pat, s)
        if m and m.start() > 0:
            s = s[:m.start()]
    # potong di baris rumus penutup yang rusak ("Agar . . .", "Agar...",
    # "Agar Agar setiap...", "Agar SK No..." — footer scan) — kalimat isi
    # pasal tidak pernah diawali pola itu.
    m_agar = re.search(
        r"\n\s*Agar(?=\s*(?:setiap\b|\.\s*\.\s*\.|Agar\b|SK\b|PRES|$))",
        s, re.M)
    if m_agar:
        s = s[:m_agar.start()]
    # buang penanda "Pasal N" di awal isi (sudah jadi nomor) — HANYA bila
    # nomornya sama dengan nomor pasal ini. Jangan buang rujukan "Pasal X"
    # di awal pasal lain (mis. pasal yang isinya dimulai "Pasal 5 ayat (1)...").
    # Penanda ganda yang rusak ("Pasal 250... PRESIDEN ... Pasal 250")
    # dibuang berulang.
    def _strip_own_marker(s):
        m = re.match(r"^\s*[Pp]as(?!s[a-zA-Z])[a-zA-Z,]{1,2}\s*([0-9OoIlLTSs]+)\s*", s)
        if m:
            try:
                if int(_norm_num(m.group(1))) == nomor:
                    return s[m.end():]
            except ValueError:
                pass
        return s
    for _ in range(3):
        s2 = _strip_own_marker(s)
        s2 = re.sub(r"^[\s.,;:]+", "", s2)
        if s2 == s:
            break
        s = s2
    # "(21 " di awal klausa = "(2) " yang kurung tutupnya terbaca "1"
    if not structured:
        s = re.sub(r"(^|\.\s+)\((\d{1,2})1\s+(?=[A-Z])", r"\1(\2) ", s)
        # "I (satu)" / "l (satu)" = angka 1 yang terbaca huruf
        s = re.sub(r"\b[Iil] \((satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh)\)",
                   r"1 (\1)", s)
    # ayat jadi baris baru: ". (N) " yang bukan rujukan "ayat (N)"
    s = re.sub(r"(\.\s+)\((\d{1,2})\)\s", r"\1\n(\2) ", s)
    # butir huruf jadi baris baru: ": a. " / "; a. " yang bukan "huruf a."
    s = re.sub(r"(?<!huruf )([:;]\s+)([a-z])\.\s", r"\1\n\2. ", s)
    if not structured:
        # perbaikan token OCR
        for bad, good in TOKEN_FIXES.items():
            s = s.replace(bad, good)
        # tahun 4-digit: O->0, I/l->1
        s = YEAR_RE.sub(_fix_year, s)
        # kata menempel angka: "lama2" -> "lama 2" (huruf kecil + digit)
        s = re.sub(r"([a-z])([0-9])", r"\1 \2", s)
        # persen yang terbaca OCR: "5oo/o" -> "50%", "25olo" -> "25%"
        s = re.sub(r"(\d)[oO][oO]/[oO]\b", r"\g<1>0%", s)
        s = re.sub(r"(\d+)[oO]l[oO]\b", r"\1%", s)
        # spasi di sekitar garis miring: "dan/ atau" -> "dan/atau"
        s = re.sub(r"(\w)\s*/\s*(\w)", r"\1/\2", s)
    # rapikan whitespace; pertahankan newline ayat/butir
    lines = []
    for ln in s.split("\n"):
        ln = WS_RE.sub(" ", ln).strip()
        if not ln:
            continue
        # footer situs ("www.djpp.kemenkumham.go.id") dan serpihan nomor
        # halaman yang hanya berisi angka — bukan isi pasal.
        if "djpp.kemenkumham.go.id" in ln:
            continue
        if re.match(r"^\d[\d\s]{0,9}$", ln):
            continue
        # footer DJPP "29 2011, No.82" (halaman + tahun + nomor LN)
        if re.match(r"^\d{1,3}\s+\d{4},\s*No\.\d+\s*$", ln):
            continue
        lines.append(ln)
    # ekor Penjelasan yang menempel di akhir isi pasal ("Penjelasan Pasal
    # 21" + "Cukup jelas.") — potong dari baris judul Penjelasan pertama.
    # Rujukan silang di tengah kalimat ("... dalam Penjelasan Pasal 5")
    # tidak ikut terpotong karena polanya mensyaratkan baris BERDIRI
    # SENDIRI yang hanya berisi judul itu.
    for i, ln in enumerate(lines):
        if re.match(r"^Penjelasan\s+Pasal\s+\d+[A-Za-z]?\s*\.?\s*$", ln, re.I):
            lines = lines[:i]
            break
    # ekor Penjelasan berbentuk "Pasal 11 Cukup jelas." (varian OCR:
    # "Pasal l1", "Pasal 9O") — baris sendiri di akhir isi pasal, bukan
    # isi pasal. Juga potong judul Bagian/Bab/Paragraf berikutnya yang
    # bocor ("Paragraf 2 Penyidik Pembantu") beserta semua yang sesudahnya.
    for i, ln in enumerate(lines):
        if re.match(r"^Pasal\s+[0-9OoIlLTSs]{1,4}\s+Cukup jelas\.?\s*$", ln):
            lines = lines[:i]
            break
        if i > 0 and len(ln) < 80 and not ln.rstrip().endswith(".") and \
                re.match(r"^(BAB|Bagian|Paragraf)\s+([IVX]+|\d+)\b", ln):
            lines = lines[:i]
            break
    lines = _merge_bare_ayat(lines)
    lines = _join_wrapped(lines)
    if not structured:
        # dua heuristik ini hanya untuk artefak pindah halaman hasil OCR;
        # di teks bersih keduanya berisiko membuang baris isi yang sah.
        lines = _drop_prefix_dup_lines(lines)
        lines = _drop_junk_fragments(lines)
    lines = _renumber_leading_definitions(lines)
    if not structured:
        # buang serpihan pendek di akhir pasal (mis. "Agar" sisa potongan
        # halaman) bila baris sebelumnya sudah berakhir sempurna
        while (len(lines) >= 2 and len(lines[-1]) < 12
               and lines[-1][-1] not in ".!?;:" and not lines[-1].startswith("(")
               and lines[-2].rstrip().endswith((".", "!", "?"))):
            lines.pop()
    return "\n".join(lines)

# ---------------------------------------------------------------- verifikasi
def verify(law_id, nomor, tahun, title, pasal, is_amendment=False,
           is_structured=False):
    """Sanity check otomatis. Kembalikan (ok, errors, warnings).
    is_amendment: UU perubahan/pencabutan — pasal-pasalnya bernomor pasal
    UU yang diubah (tidak mulai dari 1) dan pasal penutupnya berbentuk
    Pasal II (bukan "mulai berlaku" dalam daftar pasal), jadi dua check
    itu dilewati untuknya.
    is_structured: nomor pasal berasal dari id div situs (otoritatif) —
    check "pasal pertama harus 1" dilewati, tapi check "mulai berlaku"
    tetap berlaku untuk menangkap data terpotong (mis. Lalin 119/326)."""
    errors, warnings = [], []
    if not re.search(r"\bUU\s+%d/%d\b" % (nomor, tahun), title or "") and \
       not re.search(r"Nomor\s+%d\s+Tahun\s+%d" % (nomor, tahun), title or "") and \
       not re.search(r"\bUU\s+%d\s+%d\b" % (nomor, tahun), title or ""):
        errors.append("judul halaman tidak cocok: %r" % (title or "")[:120])
    if not pasal:
        errors.append("tidak ada pasal terparse")
        return False, errors, warnings
    nums = [int(n) for n, _ in pasal]
    if nums[0] != 1 and not is_amendment and not is_structured:
        errors.append("pasal pertama bukan 1 (mulai %d)" % nums[0])
    if len(set(nums)) != len(nums):
        errors.append("ada nomor pasal duplikat")
    total_len = 0
    for n, isi in pasal:
        total_len += len(isi)
        if len(isi) < 10:
            warnings.append("pasal %d isi sangat pendek (%d karakter)" % (n, len(isi)))
    if total_len < 200:
        errors.append("total teks terlalu pendek (%d karakter)" % total_len)
    avg = total_len / max(1, len(pasal))
    if avg < 30:
        errors.append("rata-rata isi pasal terlalu pendek (%.0f karakter)" % avg)
    # deteksi halaman Penjelasan (bukan batang tubuh): isi pasal Penjelasan
    # umumnya "Cukup jelas." atau 1-2 kalimat pendek — rata-rata jauh di
    # bawah batang tubuh asli (biasanya >200 karakter/pasal).
    short = sum(1 for _, isi in pasal if len(isi) < 60)
    if len(pasal) >= 5 and short / len(pasal) > 0.5:
        errors.append(
            "kemungkinan bagian Penjelasan, bukan batang tubuh "
            "(%d/%d pasal isi <60 karakter, rata-rata %.0f)"
            % (short, len(pasal), avg))
    all_text = "\n".join(isi for _, isi in pasal)
    # pasal penutup "mulai berlaku" wajib ada (di pasal terakhir atau,
    # untuk UU penyesuaian/omnibus, di pasal awal) — kalau tidak ada sama
    # sekali, data kemungkinan terpotong (mis. api-law hanya punya
    # Pasal 1-119 dari 326 pasal UU Lalin).
    if len(pasal) >= 5 and "mulai berlaku" not in all_text.lower() \
            and not is_amendment:
        errors.append("tidak ada pasal penutup 'mulai berlaku' "
                      "(kemungkinan data terpotong)")
    weird = sum(1 for c in all_text if not (c.isalnum() or c in " .,;:()[]/-'\"%\n"))
    if len(all_text) and weird / len(all_text) > 0.15:
        errors.append("teks terlalu banyak karakter aneh (%.1f%%)" % (100 * weird / len(all_text)))
    return (not errors), errors, warnings

# ---------------------------------------------------------------- pipeline
def load_progress():
    if os.path.exists(PROGRESS_FILE):
        try:
            return json.load(open(PROGRESS_FILE))
        except Exception:
            return {}
    return {}

def save_progress(prog):
    tmp = PROGRESS_FILE + ".tmp"
    json.dump(prog, open(tmp, "w"), ensure_ascii=False, indent=1)
    os.replace(tmp, PROGRESS_FILE)

def _now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

def process_one(law, html_body=None, force=False, sumber_override=None,
                intro_text=None):
    """Proses 1 UU: fetch -> parse -> verifikasi -> simpan -> progres.
    Kembalikan (status, info_dict). status: ok/gagal/dilewati."""
    law_id = law["id"]
    nomor, tahun = law["nomor"], law["tahun"]
    out_path = os.path.join(TEXTS_DIR, law_id + ".json")
    prog = load_progress()
    if os.path.exists(out_path) and not force:
        info = {"status": "dilewati", "jumlah_pasal": None,
                "alasan": "file sudah ada (teks dari sumber sebelumnya)",
                "updated": _now()}
        prog[law_id] = info
        save_progress(prog)
        return "dilewati", info
    if html_body is None:
        ok, body = fetch(API_URL.format(nomor=nomor, tahun=tahun))
        if not ok:
            info = {"status": "gagal", "jumlah_pasal": None,
                    "alasan": "fetch gagal: " + str(body)[:200], "updated": _now()}
            prog[law_id] = info
            save_progress(prog)
            return "gagal", info
    else:
        body = html_body
    # normalisasi salah baca OCR pada judul pasal ('Pasa12' -> 'Pasal 2')
    # SEBELUM deteksi format, supaya heading yang salah baca tetap dikenali
    # sebagai penanda pasal. Varian html=True: 'l<' dilewati (muncul di tag).
    body = _fix_ocr_tokens(body, html=True)
    title_m = re.search(r"<title>(.*?)</title>", body, re.S | re.I)
    title = _html.unescape(title_m.group(1)).strip() if title_m else ""
    if re.search(r'<div id="pasal-\d+"', body):
        # format 2: halaman terstruktur AKN — teks bersih, bukan OCR
        # (harus <div id="pasal-N" numerik; id="pasal-15c"/"pasal-ii" milik
        # bagian Penjelasan di peraturan.info tidak ikut memicu cabang ini)
        is_structured = True
        ok, divs, err = extract_structured(body)
        if not ok:
            info = {"status": "gagal", "jumlah_pasal": None,
                    "alasan": "parse gagal (terstruktur): " + err, "updated": _now()}
            prog[law_id] = info
            save_progress(prog)
            return "gagal", info
        raw_pasal = [(num, strip_wiki_block(legal_html_to_text(inner)))
                     for num, inner in divs]
        nums = [n for n, _ in raw_pasal]
        gaps = [n for n in range(1, max(nums) + 1) if n not in set(nums)]
        dups = sorted({n for n in nums if nums.count(n) > 1})
        n_cand = len(raw_pasal)
        sumber = ("api-law.crpg.info — teks resmi JDIH BPK (format AKN). "
                  "Kalau ada selisih, dokumen resmi yang berlaku.")
        extra_warnings = []
        if getattr(extract_structured, "dropped", []):
            extra_warnings.append(
                "duplikat id pasal dari bagian Penjelasan dibuang: %s"
                % extract_structured.dropped)
    elif len(_H3_PASAL.findall(body)) >= 5:
        # format 3: OCR dengan heading <h3>Pasal N</h3> (DOM bisa acak/ganda)
        is_structured = False
        ok, h3_pasal, err = extract_h3_pasal(body)
        if not ok:
            info = {"status": "gagal", "jumlah_pasal": None,
                    "alasan": "parse gagal (h3): " + err, "updated": _now()}
            prog[law_id] = info
            save_progress(prog)
            return "gagal", info
        raw_pasal = h3_pasal
        nums = [n for n, _ in raw_pasal]
        gaps = [n for n in range(1, max(nums) + 1) if n not in set(nums)]
        dups = []
        n_cand = len(raw_pasal)
        sumber = ("api-law.crpg.info — hasil OCR dokumen resmi JDIH BPK; "
                  "diverifikasi silang dengan abstrak JDIH BPK. Kalau ada selisih, "
                  "dokumen resmi yang berlaku.")
        extra_warnings = []
    else:
        # format 1: scan OCR — teks di <p>, penanda MEMUTUSKAN
        is_structured = False
        text = html_to_text(body)
        ok, body_text = extract_batang_tubuh(text)
        if not ok:
            info = {"status": "gagal", "jumlah_pasal": None,
                    "alasan": "parse gagal: " + body_text, "updated": _now()}
            prog[law_id] = info
            save_progress(prog)
            return "gagal", info
        raw_pasal, gaps, dups, n_cand = split_pasal(_fix_ocr_tokens(body_text))
        sumber = ("api-law.crpg.info — hasil OCR dokumen resmi JDIH BPK; "
                  "diverifikasi silang dengan abstrak JDIH BPK. Kalau ada selisih, "
                  "dokumen resmi yang berlaku.")
        extra_warnings = []
    # UU perubahan yang di api-law hanya ada div pasal-pasal yang diubah
    # (tanpa Pasal I): sisipkan intro Pasal I sebagai Pasal 1 bila
    # disediakan lewat --intro-html (teks peraturan.info).
    if intro_text and not any(n == 1 for n, _ in raw_pasal):
        raw_pasal = [(1, intro_text)] + raw_pasal
        nums = [n for n, _ in raw_pasal]
        gaps = [n for n in range(1, max(nums) + 1) if n not in set(nums)]
        extra_warnings.append(
            "Pasal 1 (intro Pasal I) diambil dari peraturan.info")
        sumber = ("api-law.crpg.info + peraturan.info — teks resmi JDIH BPK. "
                  "Kalau ada selisih, dokumen resmi yang berlaku.")
    ok, errors, warnings = verify(
        law_id, nomor, tahun, title, raw_pasal,
        is_amendment=bool(re.search(
            r"perubahan|pencabutan|penghapusan",
            (law.get("tentang") or "") + " " + (law.get("judul") or ""),
            re.I)),
        is_structured=is_structured)
    if sumber_override:
        sumber = sumber_override
    warnings = list(extra_warnings) + list(warnings)
    pasal = []
    for num, raw in raw_pasal:
        isi = clean_isi(raw, num, structured=is_structured)
        pasal.append({"nomor": str(num), "isi": isi})
    if gaps:
        warnings.append("nomor pasal lompat (hilang: %s)" %
                        ",".join(str(g) for g in gaps[:20]))
    if dups:
        warnings.append("duplikat penanda pasal: %s" % dups[:10])
    if not ok:
        info = {"status": "gagal", "jumlah_pasal": len(pasal),
                "alasan": "check gagal: " + "; ".join(errors),
                "peringatan": warnings, "updated": _now()}
        prog[law_id] = info
        save_progress(prog)
        return "gagal", info
    data = {
        "id": law_id,
        "nama": law.get("judul") or ("Undang-Undang Nomor %d Tahun %d" % (nomor, tahun)),
        "sumber": sumber,
        "jumlah_pasal": len(pasal),
        "pasal": pasal,
    }
    with open(out_path, "w") as f:
        json.dump(data, f, ensure_ascii=False)
    # validasi JSON hasil tulis
    json.load(open(out_path))
    info = {"status": "ok", "jumlah_pasal": len(pasal),
            "alasan": "", "peringatan": warnings, "updated": _now()}
    prog[law_id] = info
    save_progress(prog)
    return "ok", info

def load_laws():
    return json.load(open(LAWS_JSON))["laws"]

def featured_missing_ids():
    feat = json.load(open(FEATURED_JSON))["featured"]
    have = {fn[:-5] for fn in os.listdir(TEXTS_DIR) if fn.endswith(".json")}
    out = []
    for f in feat:
        fid = f["id"]
        if fid == "kuhperdata":
            continue  # bukan UU, tidak ada nomor/tahun
        if fid not in have:
            out.append(fid)
    return out

def priority_order():
    laws = {l["id"]: l for l in load_laws()}
    order = []
    if "uu-27-2026" in laws:
        order.append("uu-27-2026")
    for fid in featured_missing_ids():
        if fid in laws and fid not in order:
            order.append(fid)
    for l in load_laws():
        if l["id"] not in order:
            order.append(l["id"])
    return [laws[i] for i in order if i in laws]

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--one", help="proses 1 UU berdasarkan id (mis. uu-27-2026)")
    ap.add_argument("--html", help="pakai file HTML lokal, bukan fetch")
    ap.add_argument("--featured", action="store_true", help="proses 18 UU unggulan yang belum berteks")
    ap.add_argument("--all", action="store_true", help="proses semua UU dalam urutan prioritas")
    ap.add_argument("--limit", type=int, default=0, help="batasi jumlah UU per jalan")
    ap.add_argument("--force", action="store_true", help="tulis ulang walau file sudah ada")
    ap.add_argument("--sumber", help="ganti teks sumber (untuk fallback sumber lain)")
    ap.add_argument("--intro-html", help="file HTML peraturan.info untuk mengambil intro Pasal I UU perubahan sebagai Pasal 1")
    ap.add_argument("--status", action="store_true", help="ringkasan progres")
    args = ap.parse_args()

    if args.status:
        prog = load_progress()
        counts = {}
        for v in prog.values():
            counts[v["status"]] = counts.get(v["status"], 0) + 1
        print("progres:", counts, "| total tercatat:", len(prog))
        return 0

    laws = {l["id"]: l for l in load_laws()}
    if args.one:
        if args.one not in laws:
            print("id tidak dikenal di laws.json:", args.one)
            return 2
        html_body = open(args.html, encoding="utf-8", errors="ignore").read() if args.html else None
        intro_text = None
        if args.intro_html:
            intro_html = open(args.intro_html, encoding="utf-8", errors="ignore").read()
            intro_text = extract_amendment_intro(html_to_text(intro_html))
            if not intro_text:
                print("intro Pasal I tidak ditemukan di", args.intro_html)
                return 2
        st, info = process_one(laws[args.one], html_body=html_body, force=args.force,
                               sumber_override=args.sumber, intro_text=intro_text)
        print(args.one, "->", st, info.get("jumlah_pasal"), info.get("alasan", ""),
              info.get("peringatan", ""))
        return 0 if st in ("ok", "dilewati") else 1

    if args.featured:
        todo = [laws[i] for i in featured_missing_ids() if i in laws]
    elif args.all:
        todo = priority_order()
    else:
        ap.print_help()
        return 2

    prog = load_progress()
    todo = [l for l in todo
            if args.force or prog.get(l["id"], {}).get("status") != "ok"]
    if args.limit:
        todo = todo[:args.limit]
    done = 0
    for law in todo:
        st, info = process_one(law, force=args.force)
        print(law["id"], "->", st, info.get("jumlah_pasal"),
              (info.get("alasan") or ""), flush=True)
        done += 1
        if st == "ok":
            time.sleep(1.5)  # jeda sopan antar fetch
    print("selesai: %d UU diproses" % done)
    return 0

if __name__ == "__main__":
    sys.exit(main())
