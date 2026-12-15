#!/usr/bin/env python3
"""Scrape teks pasal verbatim (batang tubuh) dari peraturan.info.

Latar: sumber utama yang diminta (pasal.id) tidak bisa di-scrape dari VM ini
(halaman detail diblokir Cloudflare untuk curl; lewat browser hanya mengembalikan
potongan teks, mis. KUHP hanya Pasal 1-12 lalu lompat). peraturan.info menyajikan
teks batang tubuh UU yang sama dalam HTML terstruktur (h6.pasal + div.isi-pasal
+ div.ayat) dan bisa di-fetch via curl. Teks hasil scrape ini diverifikasi
silang dengan pasal.id (lewat browser) dan PDF resmi JDIH sebelum dipakai.

Aturan: teks tidak diubah selain normalisasi spasi; nomor pasal, isi ayat,
dan urutan dipertahankan apa adanya. Judul halaman dicek mengandung nomor
dan tahun UU yang dimaksud sebelum hasil diterima.
"""
import html
import json
import os
import re
import subprocess
import sys

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
BASE = 'https://peraturan.info/uu/{tahun}/{nomor}/isi'
PASAL_H6 = re.compile(r'<h6 id="pasal-([0-9]+[A-Za-z]?)" class="pasal">Pasal [^<]*</h6>')
AYAT_DIV = re.compile(r'<div[^>]*class="ayat"[^>]*>(.*?)</div>', re.S)
BUTIR_RE = re.compile(r'<div data-marker="([^"]+)" class="butir-item">(.*?)</div>', re.S)
TAG_RE = re.compile(r'<[^>]+>')

# Perbaikan artefak sumber (kata yang kehilangan tanda hubung saat ekstraksi
# teks sumber; bentuk benarnya terverifikasi dari pasal.id / PDF resmi).
# Hanya bentuk-bentuk yang benar-benar teramati yang diperbaiki; setiap
# perbaikan dicatat di REPAIR_LOG.
REPAIRS = {
    'undangundang': 'undang-undang',
    'perundangundangan': 'perundang-undangan',
    'masingmasing': 'masing-masing',
    'berturutturut': 'berturut-turut',
    'pasalpasal': 'pasal-pasal',
    'ayatayat': 'ayat-ayat',
    'bukubuku': 'buku-buku',
    'bagianbagian': 'bagian-bagian',
    'hurufhuruf': 'huruf-huruf',
}
REPAIR_LOG = {}


def _repair_case(m):
    w = m.group(0)
    rep = REPAIRS[w.lower()]
    REPAIR_LOG[rep] = REPAIR_LOG.get(rep, 0) + 1
    if w[0].isupper():
        rep = rep[0].upper() + rep[1:]
    return rep


def repair_fused(s):
    pat = re.compile(r'\b(' + '|'.join(REPAIRS) + r')\b', re.I)
    return pat.sub(_repair_case, s)


def fetch(url):
    # curl (urllib ditolak 406 oleh peraturan.info)
    r = subprocess.run(['curl', '-s', '-L', '-A', UA, '--max-time', '90',
                        '-w', '\n%{http_code}', url],
                       capture_output=True, text=True, timeout=120)
    out = r.stdout
    code = out.rsplit('\n', 1)[-1].strip()
    body = out[:out.rfind('\n' + code)] if out.endswith('\n' + code) else out
    return int(code) if code.isdigit() else 0, body


def clean_text(fragment):
    # ganti tag dengan spasi supaya kata di dua sisi tag tidak menempel
    s = TAG_RE.sub(' ', fragment)
    s = html.unescape(s)
    s = re.sub(r'\s+', ' ', s).strip()
    s = re.sub(r'(\(\d+[A-Za-z]?\))([A-Za-z])', r'\1 \2', s)
    # 'dan/ atau' (patah baris sumber sesudah garis miring) -> 'dan/atau'
    s = re.sub(r'(\w)\s*/\s*(\w)', r'\1/\2', s)
    s = repair_fused(s)
    return s


# Judul Bagian/BAB/Paragraf yang menempel di akhir isi pasal pada data sumber
# (tanpa spasi sesudah titik, mis. '...dipidana.Baglan Keempat Tempat Tindak
# Pidana'). Hanya dipotong bila berada di ujung isi dan tidak mengandung titik.
HEADING_TAIL_RE = re.compile(r'\.\s*(Bagian|Baglan|BAB|Buku|Paragraf)\s+[^.]{1,80}$')
STRIP_LOG = []


def strip_trailing_heading(isi, nomor):
    m = HEADING_TAIL_RE.search(isi)
    if m:
        stripped = isi[m.start() + 1:].strip()
        STRIP_LOG.append((nomor, stripped))
        return isi[:m.start() + 1].strip()
    return isi


def parse_block(block_html):
    """Satu blok isi pasal/ayat: teks pengantar + butir a./b./c. (bila ada).

    Mengembalikan teks dengan butir sebagai baris 'a. ...' dst.
    """
    # pisahkan teks pengantar (sebelum butir-container pertama)
    m = re.search(r'<div class="butir-container">', block_html)
    if not m:
        return clean_text(block_html)
    intro = clean_text(block_html[:m.start()])
    items = BUTIR_RE.findall(block_html[m.start():])
    lines = [intro] if intro else []
    for marker, item_html in items:
        lines.append(marker + ' ' + clean_text(item_html))
    return '\n'.join(lines)


def extract_div_content(html_text, start):
    """Isi <div ...>...</div> mulai dari indeks tag pembuka (hitung depth div)."""
    open_end = html_text.find('>', start)
    if open_end == -1:
        return ''
    depth = 1
    tag_re = re.compile(r'<(/?)div\b[^>]*>', re.I)
    for m in tag_re.finditer(html_text, open_end + 1):
        if m.group(1) == '/':
            depth -= 1
            if depth == 0:
                return html_text[open_end + 1:m.start()]
        else:
            depth += 1
    return html_text[open_end + 1:]


def parse_isi(html_text):
    # buang footer/script situs: konten UU ada di dalam <main>
    cut = html_text.find('</main>')
    if cut != -1:
        html_text = html_text[:cut]
    title = ''
    m = re.search(r'<title>([^<]*)</title>', html_text)
    if m:
        title = html.unescape(m.group(1)).strip()
    # potong per pasal berdasarkan h6.pasal
    heads = list(PASAL_H6.finditer(html_text))
    pasal = []
    for idx, h in enumerate(heads):
        nomor = h.group(1)
        start = h.end()
        end = heads[idx + 1].start() if idx + 1 < len(heads) else len(html_text)
        chunk = html_text[start:end]
        m2 = re.search(r'<div class="isi-pasal">', chunk)
        if not m2:
            continue
        body = extract_div_content(chunk, m2.start())
        ayats = AYAT_DIV.findall(body)
        if ayats:
            parts = [parse_block(a) for a in ayats]
            isi = '\n'.join(p for p in parts if p)
        else:
            isi = parse_block(body)
        isi = isi.strip()
        isi = strip_trailing_heading(isi, nomor)
        if isi:
            pasal.append({'nomor': nomor, 'isi': isi})
    return title, pasal


def check_numbering(pasal):
    nums = []
    for p in pasal:
        mm = re.match(r'(\d+)', p['nomor'])
        nums.append(int(mm.group(1)) if mm else -1)
    gaps = []
    if nums:
        for a, b in zip(nums, nums[1:]):
            if b < a:
                gaps.append(f'turun {a}->{b}')
            elif b > a + 1:
                gaps.append(f'lompat {a}->{b}')
    return nums, gaps


def scrape_one(law_id, tahun, nomor, nama):
    global REPAIR_LOG
    REPAIR_LOG = {}
    del STRIP_LOG[:]
    url = BASE.format(tahun=tahun, nomor=nomor)
    status, html_text = fetch(url)
    if status != 200:
        return None, f'HTTP {status}'
    title, pasal = parse_isi(html_text)
    expect = f'Nomor {nomor} Tahun {tahun}'
    if expect.lower() not in title.lower():
        return None, f'judul tidak cocok: {title!r} (harap {expect})'
    if not pasal:
        return None, 'tidak ada pasal ter-parse'
    nums, gaps = check_numbering(pasal)
    return {
        'id': law_id,
        'nama': nama,
        'sumber': url,
        'jumlah_pasal': len(pasal),
        'pasal': pasal,
    }, {'title': title, 'gaps': gaps, 'max_nomor': max(nums) if nums else 0,
        'repairs': dict(REPAIR_LOG), 'strips': list(STRIP_LOG)}


def main():
    spec_path = sys.argv[1]  # JSON: [{id, tahun, nomor, nama}]
    out_dir = sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)
    specs = json.load(open(spec_path, encoding='utf-8'))
    report = []
    for s in specs:
        try:
            data, info = scrape_one(s['id'], s['tahun'], s['nomor'], s['nama'])
        except Exception as e:
            data, info = None, f'error: {e}'
        if data is None:
            print(f"GAGAL {s['id']}: {info}")
            report.append({'id': s['id'], 'ok': False, 'alasan': str(info)})
            continue
        out = os.path.join(out_dir, s['id'] + '.json')
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        print(f"OK {s['id']}: {data['jumlah_pasal']} pasal, max={info['max_nomor']}, gaps={info['gaps'] or 'tidak ada'}, repairs={info['repairs'] or '-'}, strips={info['strips'] or '-'}")
        report.append({'id': s['id'], 'ok': True, 'jumlah_pasal': data['jumlah_pasal'],
                       'gaps': info['gaps'], 'sumber': data['sumber'],
                       'repairs': info['repairs'], 'strips': info['strips']})
    with open(os.path.join(out_dir, '_report.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
