import re, json, time, urllib.request, html

BASE = 'https://pasal.id'
STATUSES = ['Tidak Berlaku', 'Dicabut', 'Diubah', 'Berlaku']

def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36'})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode('utf-8', errors='ignore')

TITLE_RE = re.compile(r'Undang-Undang Nomor (\d+) Tahun (\d{4}) tentang ([^"\\<]+)')
STATUS_RE = re.compile(r'(?:children\\?":\\?"|>)(Tidak Berlaku|Dicabut|Diubah|Berlaku)(?:\\?"|<)')

def parse_page(h):
    out = {}
    for m in TITLE_RE.finditer(h):
        nomor, tahun = int(m.group(1)), int(m.group(2))
        tentang = html.unescape(m.group(3)).strip()
        tentang = re.sub(r'\s+', ' ', tentang)
        key = (nomor, tahun)
        if key in out:
            continue
        window = h[m.end():m.end()+2500]
        sm = STATUS_RE.search(window)
        status = sm.group(1) if sm else 'Tidak diketahui'
        full = f'Undang-Undang Nomor {nomor} Tahun {tahun} tentang {tentang}'
        out[key] = {
            'id': f'uu-{nomor}-{tahun}',
            'nomor': nomor, 'tahun': tahun,
            'judul': full, 'tentang': tentang,
            'status': status,
            'url_pasal': f'{BASE}/peraturan/uu/uu-{nomor}-{tahun}',
        }
    return out

all_laws = {}
page = 1
while page <= 40:
    url = f'{BASE}/jelajahi/uu' if page == 1 else f'{BASE}/jelajahi/uu?page={page}'
    try:
        h = fetch(url)
    except Exception as e:
        print(f'page {page}: FETCH ERROR {e}', flush=True)
        break
    cards = parse_page(h)
    new = sum(1 for k in cards if k not in all_laws)
    all_laws.update(cards)
    print(f'page {page}: {len(cards)} parsed, {new} new, total {len(all_laws)}', flush=True)
    if len(cards) == 0:
        break
    page += 1
    time.sleep(0.7)

laws = sorted(all_laws.values(), key=lambda x: (-x['tahun'], x['nomor']))
out = {'sumber': 'pasal.id (data dari peraturan.go.id / JDIH)', 'jumlah': len(laws), 'laws': laws}
with open('/home/hatch/workspace/hukum-indonesia/data/laws.json', 'w', encoding='utf-8') as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print('SAVED', len(laws))
from collections import Counter
print(Counter(l['status'] for l in laws))
print('sample:', laws[0], laws[-1])
