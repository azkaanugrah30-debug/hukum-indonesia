#!/usr/bin/env python3
"""Bersihkan data judul/tentang UU di laws.json (tampilan saja, data tetap sama).

Masalah dari sumber (pasal.id) — hanya segelintir, semuanya teramati langsung:
- kata menempel tanpa spasi: INDONESIANOMOR, 2026TENTANGPERUBAHAN, UNDANGUNDANG
- huruf O ganti angka 0: 2OO2, 2OO8 ; huruf I ganti angka 1: I99O (=1990)
- titik nyasar di tengah kata: KEPOLISI.AN, UNDANG.UNDANG
- 275 tentang masih ALL-CAPS -> diubah ke huruf biasa (Title Case),
  singkatan umum tetap kapital, kata penghubung kecil.

ATURAN PENTING: daftar kata kunci pemisah hanya berisi kata yang BENAR-BENAR
teramati menempel di data. Kata pendek (DAN, IBU, ATAS, dst) TIDAK dipakai
karena akan membelah kata normal (BADAN -> "Ba dan", SERIBU -> "Ser Ibu",
PERUNDANG-UNDANGAN -> "PER UNDANG-UNDANGAN").
"""
import json
import re
import sys

# Hanya kata yang teramati menempel; pemisahan hanya jika kata kunci berada
# di akhir string atau sebelum spasi (jadi PERUNDANG-UNDANGAN aman).
SPLIT_KEYWORDS = ['NOMOR', 'TAHUN', 'TENTANG', 'PERUBAHAN', 'UNDANG']
SPLIT_PAT = re.compile(r'([A-Z])(' + '|'.join(SPLIT_KEYWORDS) + r')(?=$| )')

# Singkatan yang tetap kapital saat diubah ke huruf biasa
ACRONYMS = {
    'UU', 'KPK', 'ITE', 'KUHP', 'KUHAP', 'OJK', 'BI', 'DPR', 'MPR', 'MK',
    'MA', 'TNI', 'POLRI', 'BUMN', 'UMKM', 'BPJS', 'KPU', 'BPK', 'LPS',
    'BEI', 'APBN', 'APBD', 'ASN', 'PNS', 'HAM', 'KDRT', 'TPKS', 'SPPA',
    'PDP', 'NPWP', 'NIB', 'PT', 'CV', 'RI', 'NKRI', 'KTP', 'SIM', 'STNK',
    'PLN', 'UGM', 'UI', 'ITB', 'IPB', 'BNN', 'BNPB', 'BIN', 'PN', 'PTUN',
    'PA', 'KIP', 'PPATK', 'LPSK', 'JDIH', 'KAI', 'SPT', 'PPH', 'PPN',
    'KPAI', 'PERADI', 'BPHN', 'LAN', 'BKN', 'DKPP', 'BAWASLU', 'KY',
    'RSUD', 'RSUP', 'PDAM', 'KPPU', 'LKPP', 'BPKP', 'SBSN', 'SUN', 'SBN',
    'TKI', 'TKA', 'WNI', 'WNA', 'BPOM', 'BSSN', 'BRIN', 'NO',
    'KEMENKUMHAM', 'KEMENKEU', 'KEMENDAGRI', 'KEMENKES', 'KEMENDIKBUD',
    'KEMENAG', 'KEMENSOS', 'KEMENHUB', 'KEMENPERIN', 'KEMENTAN',
    'KEMENKOPUKM', 'KEMENPANRB', 'KEMENPUPR', 'KEMENLHK', 'KEMENKP',
    'KEMENPAREKRAF', 'KEMENPPPA', 'KEMENPORA', 'KEMENATR', 'KEMENBUMN',
    'KEMENHAN', 'KEMENLU', 'KEMENKOMINFO', 'KEMENRISTEK', 'KEMENAKER',
    'KEMENHUKUM', 'KEMENIMIPAS',
    # Angka Romawi (biar tidak jadi "Ii", "Iii")
    'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X',
    'XI', 'XII', 'XIII', 'XIV', 'XV', 'XVI', 'XVII', 'XVIII', 'XIX', 'XX',
}
# Perbaikan kata khusus yang teramati di data (UU lama, hasil OCR sumber).
# Diterapkan SETELAH keputusan huruf besar/kecil, supaya tidak merusak
# deteksi ALL-CAPS (pengganti bercampur huruf kecil akan membuat string
# terlihat bukan ALL-CAPS dan Title Case jadi tidak jalan).
ROMAN_PAT = re.compile(
    r'\b(i|ii|iii|iv|v|vi|vii|viii|ix|x|xi|xii|xiii|xiv|xv|xvi|xvii|xviii|xix|xx)\b',
    re.I)
POST_FIXES = [
    (re.compile(r'(?i)\bundangundang\b'), 'Undang-Undang'),
    (re.compile(r'(?i)\bundang undang\b'), 'Undang-Undang'),
    (re.compile(r'(?i)\bundang-undang\b'), 'Undang-Undang'),
    (re.compile(r'(?i)\blembarannegara\b'), 'Lembaran-Negara'),
    (re.compile(r'(?i)quot'), '"'),
]
SMALL = {
    'atas', 'dan', 'tentang', 'nomor', 'tahun', 'di', 'ke', 'dari',
    'yang', 'dalam', 'untuk', 'dengan', 'pada', 'oleh', 'atau', 'serta',
    'sebagai', 'terhadap', 'antara', 'melalui', 'berdasarkan', 'the', 'of',
}


def fix_spacing(s):
    # 1) titik nyasar di tengah kata kapital: KEPOLISI.AN -> KEPOLISIAN,
    #    UNDANG.UNDANG -> UNDANGUNDANG (lalu dipisah langkah 4)
    s = re.sub(r'([A-Z]{2,})\.([A-Z]{2,})', r'\1\2', s)
    # 2) huruf O di antara angka -> 0 : 2OO2 -> 2002, 2OO8 -> 2008
    s = re.sub(r'(?<=\d)O|O(?=\d)', '0', s)
    #    huruf I sebelum 3 angka -> 1 : I990 -> 1990
    s = re.sub(r'\bI(\d{3})\b', r'1\1', s)
    # 3) angka menempel huruf kapital: 2026TENTANG -> 2026 TENTANG
    s = re.sub(r'(\d)([A-Z])', r'\1 \2', s)
    # 4) kata kunci menempel (hanya yang teramati, hanya di akhir/sebelum spasi)
    s = SPLIT_PAT.sub(r'\1 \2', s)
    # 5) angka Romawi kecil -> kapital: Tingkat Ii -> Tingkat II
    s = ROMAN_PAT.sub(lambda m: m.group(0).upper(), s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s


def to_sentence_case(s):
    words = s.split(' ')
    out = []
    for i, w in enumerate(words):
        core = w.strip('.,;:')
        if core.upper() in ACRONYMS:
            out.append(core.upper())
            continue
        if i > 0 and core.lower() in SMALL:
            out.append(w.lower())
            continue
        parts = w.split('-')
        parts = [p[:1].upper() + p[1:].lower() if p else p for p in parts]
        out.append('-'.join(parts))
    return ' '.join(out)


def clean_tentang(t):
    t = fix_spacing(t)
    if t == t.upper() and any(c.isalpha() for c in t):
        t = to_sentence_case(t)
    for pat, rep in POST_FIXES:
        t = pat.sub(rep, t)
    return t


def main():
    path = sys.argv[1]
    d = json.load(open(path, encoding='utf-8'))
    changed = 0
    samples = []
    for l in d['laws']:
        old_t, old_j = l['tentang'], l['judul']
        t = clean_tentang(l['tentang'])
        l['tentang'] = t
        prefix = f"Undang-Undang Nomor {l['nomor']} Tahun {l['tahun']} tentang "
        if l['judul'].startswith(prefix):
            l['judul'] = prefix + t
        else:
            j = fix_spacing(l['judul'])
            if j == j.upper() and any(c.isalpha() for c in j):
                j = to_sentence_case(j)
            for pat, rep in POST_FIXES:
                j = pat.sub(rep, j)
            l['judul'] = j
        if l['tentang'] != old_t or l['judul'] != old_j:
            changed += 1
            if len(samples) < 30:
                samples.append((l['id'], old_t, l['tentang']))
    json.dump(d, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'diubah: {changed}/{len(d["laws"])}')
    for sid, old, new in samples:
        print(f'--- {sid}\n  SEBELUM: {old}\n  SESUDAH: {new}')


if __name__ == '__main__':
    main()
