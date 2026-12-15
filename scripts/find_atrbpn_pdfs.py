#!/usr/bin/env python3
"""Cari PDF resmi tiap UU di JDIH ATR/BPN (curl-accessible) via pencarian situs.

Keluaran: JSON {id: {detail, pdf}} untuk UU yang ketemu; sisanya dilaporkan.
"""
import json
import re
import subprocess
import sys

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
SEARCH = 'https://jdih.atrbpn.go.id/pencarian/peraturan?jenis=UU&nomor={nomor}&tahun={tahun}'


def fetch(url):
    r = subprocess.run(['curl', '-s', '-L', '-A', UA, '--max-time', '60', url],
                       capture_output=True, text=True, timeout=90)
    return r.stdout


def main():
    specs = json.load(open(sys.argv[1], encoding='utf-8'))
    out = {}
    for s in specs:
        html_text = fetch(SEARCH.format(nomor=s['nomor'], tahun=s['tahun']))
        details = sorted(set(re.findall(r'href="(https://jdih\.atrbpn\.go\.id/peraturan/detail[^"]*)"', html_text)))
        pdfs = sorted(set(re.findall(r'href="(https://jdih\.atrbpn\.go\.id/peraturan/download[^"]*\.pdf)"', html_text)))
        total = re.search(r'Total (\d+) peraturan ditemukan', re.sub(r'<[^>]+>', ' ', html_text))
        print(f"{s['id']}: total={total.group(1) if total else '?'} detail={len(details)} pdf={len(pdfs)}")
        if details:
            out[s['id']] = {'detail': details[0], 'pdf': pdfs[0] if pdfs else None,
                            'nama': s['nama']}
    json.dump(out, open(sys.argv[2], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('ketemu:', len(out), 'dari', len(specs))


if __name__ == '__main__':
    main()
