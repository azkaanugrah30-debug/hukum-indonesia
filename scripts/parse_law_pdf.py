#!/usr/bin/env python3
"""Parse batang-tubuh pasal-pasal dari teks hasil pdftotext -layout sebuah UU.

Penggunaan: parse_law_pdf.py <file-teks.txt> <id-uu> <nama> <sumber-url>
Keluaran: JSON {id, nama, sumber, jumlah_pasal, pasal: [{nomor, isi}]}
Aturan: hanya teks batang tubuh (mulai setelah MEMUTUSKAN, berhenti sebelum
PENJELASAN). Tidak mengubah isi pasal; hanya membersihkan header/footer
halaman dan merapikan spasi.
"""
import json
import re
import sys

HEADER_JUNK = [
    r'^PRESIDEN\s+REPUBLIK\s+INDONESIA\s*$',
    r'^LEMBARAN\s+NEGARA\s+REPUBLIK\s+INDONESIA.*$',
    r'^TAMBAHAN\s+LEMBARAN\s+NEGARA.*$',
    r'^-\s*\d+\s*-\s*$',
    r'^\d+\s*$',
]
HEADER_RE = [re.compile(p, re.I) for p in HEADER_JUNK]
PASAL_RE = re.compile(r'^\s*Pasal\s+(\d+[A-Za-z]?)\s*$')
PASAL_INLINE_RE = re.compile(r'^\s*Pasal\s+(\d+[A-Za-z]?)\s+(.+)$')
PENJELASAN_RE = re.compile(r'^\s*PENJELASAN\s*$')
DIUNDANGKAN_RE = re.compile(r'Diundangkan di Jakarta', re.I)


def clean_lines(lines):
    out = []
    for ln in lines:
        s = ln.rstrip()
        if not s.strip():
            out.append('')
            continue
        if any(r.match(s.strip()) for r in HEADER_RE):
            continue
        out.append(s)
    # padatkan baris kosong beruntun
    res = []
    prev_blank = False
    for s in out:
        blank = (s == '')
        if blank and prev_blank:
            continue
        res.append(s)
        prev_blank = blank
    return res


def parse(text):
    lines = text.splitlines()
    # 1) mulai dari MEMUTUSKAN
    start = 0
    for i, ln in enumerate(lines):
        if 'MEMUTUSKAN' in ln.upper():
            start = i
            break
    lines = lines[start:]
    # 2) berhenti sebelum PENJELASAN (yang muncul setelah Diundangkan)
    end = len(lines)
    seen_undang = False
    for i, ln in enumerate(lines):
        if DIUNDANGKAN_RE.search(ln):
            seen_undang = True
        if seen_undang and PENJELASAN_RE.match(ln.strip()):
            end = i
            break
    lines = lines[:end]
    lines = clean_lines(lines)
    # 3) potong per pasal
    pasal = []
    cur_num = None
    cur_buf = []

    def flush():
        nonlocal cur_num, cur_buf
        if cur_num is not None:
            isi = '\n'.join(cur_buf).strip()
            isi = re.sub(r'\n{3,}', '\n\n', isi)
            isi = re.sub(r'[ \t]+', ' ', isi)
            isi = '\n'.join(l.strip() for l in isi.split('\n'))
            isi = re.sub(r'\n{2,}', '\n', isi)
            pasal.append({'nomor': cur_num, 'isi': isi})
        cur_buf = []

    for ln in lines:
        m = PASAL_RE.match(ln)
        if m:
            flush()
            cur_num = m.group(1)
            continue
        m2 = PASAL_INLINE_RE.match(ln)
        if m2 and cur_num is None:
            # 'Pasal 1 <teks...>' di baris yang sama (jarang) - perlakukan sbg awal
            flush()
            cur_num = m2.group(1)
            cur_buf.append(m2.group(2))
            continue
        if cur_num is not None:
            cur_buf.append(ln)
    flush()
    return pasal


def main():
    txt_path, law_id, nama, sumber = sys.argv[1:5]
    with open(txt_path, encoding='utf-8', errors='ignore') as f:
        text = f.read()
    pasal = parse(text)
    out = {
        'id': law_id,
        'nama': nama,
        'sumber': sumber,
        'jumlah_pasal': len(pasal),
        'pasal': pasal,
    }
    print(json.dumps({'id': law_id, 'jumlah_pasal': len(pasal),
                      'nomor': [p['nomor'] for p in pasal[:5]] + (['...'] if len(pasal) > 5 else []) +
                      [p['nomor'] for p in pasal[-3:]]}, ensure_ascii=False))
    with open(sys.argv[5] if len(sys.argv) > 5 else '/dev/stdout', 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
