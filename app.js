/* CariPasal — aplikasi statis, semua data dari data/*.json (terverifikasi) */
'use strict';

const DPR_YEAR = y => `https://jdih.dpr.go.id/setjen/index/id/Undang-undang-BAGIAN-PERTIMBANGAN-DAN-DOKUMENTASI-INFORMASI-HUKUM/year/${y}`;
const FALLBACK = 'Maaf, saya belum punya data soal itu. Coba kata kunci lain, mis. pembunuhan, pencurian, KDRT.';

let LAWS = [], LAWS_TOTAL = 1903, CASES = [], FEATURED = [], QUIZ = [];
let featById = {}, caseById = {};

const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const norm = s => String(s || '').toLowerCase().replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();

/* data/laws.json (649 KB) terlalu besar untuk diunggah lewat API Vercel (batas argumen);
   kalau file utuhnya tidak ada (mis. di Vercel), muat 10 potongan data/laws-part-NN.json lalu gabung.
   data/laws.json tetap sumber utama di repo; potongan dibuat saat deploy dari file itu. */
function loadLaws() {
  return fetch('data/laws.json').then(r => { if (!r.ok) throw new Error('laws.json tidak ada'); return r.json(); }).catch(() => {
    const N = 10;
    return Promise.all(Array.from({length: N}, (_, i) => fetch('data/laws-part-' + String(i + 1).padStart(2, '0') + '.json').then(r => { if (!r.ok) throw new Error('bagian UU hilang'); return r.json(); }))).then(parts => {
      const merged = {sumber: parts[0].sumber, jumlah: 0, laws: []};
      for (const p of parts) merged.laws = merged.laws.concat(p.laws || []);
      merged.jumlah = merged.laws.length;
      return merged;
    });
  });
}

async function loadData() {
  const [laws, cases, feat, quiz] = await Promise.all([
    loadLaws(),
    fetch('data/cases.json').then(r => r.json()),
    fetch('data/featured.json').then(r => r.json()),
    fetch('data/quiz.json').then(r => r.json()),
  ]);
  LAWS = laws.laws || []; LAWS_TOTAL = laws.jumlah || LAWS.length;
  CASES = cases.cases || []; FEATURED = feat.featured || []; QUIZ = quiz.quiz || [];
  featById = Object.fromEntries(FEATURED.map(f => [f.id, f]));
  caseById = Object.fromEntries(CASES.map(c => [c.id, c]));
  $('stat-uu').textContent = LAWS_TOTAL.toLocaleString('id-ID');
  $('stat-kasus').textContent = CASES.length;
  $('stat-unggulan').textContent = FEATURED.length;
  const kats = new Set([...FEATURED.map(f => f.kategori), ...CASES.map(c => c.kategori)]);
  $('stat-kat').textContent = kats.size;
}

/* ---------- Tabs ---------- */
document.querySelectorAll('.tab').forEach(t => {
  t.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(x => x.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(x => x.classList.remove('active'));
    t.classList.add('active');
    $('panel-' + t.dataset.tab).classList.add('active');
    if (t.dataset.tab === 'uu') renderLaws();
    if (t.dataset.tab === 'unggulan') renderFeatured('');
  });
});
function openTab(name) {
  document.querySelector(`.tab[data-tab="${name}"]`).click();
  window.scrollTo({ top: document.querySelector('.tabs').offsetTop - 70, behavior: 'smooth' });
}

/* ---------- Cari Kasus ---------- */
const POPULAR_CASES = ['pembunuhan','mencuri motor','KDRT','penipuan online','narkoba','korupsi','pelecehan seksual','tidak pakai helm','judi online','politik uang'];

function caseScore(q, c) {
  const nq = norm(q);
  if (!nq) return 0;
  let s = 0;
  for (const kw of c.keywords) {
    const nk = norm(kw);
    if (nk && nq.includes(nk)) s += nk.length + 4;
  }
  // nama kasus cocok sebagian
  const nn = norm(c.nama);
  if (nq.includes(nn) || nn.includes(nq)) s += 12;
  return s;
}
function searchCases(q) {
  const nq = norm(q);
  if (!nq) return CASES.slice(0, 8);
  return CASES.map(c => ({ c, s: caseScore(q, c) }))
    .filter(x => x.s > 0)
    .sort((a, b) => b.s - a.s)
    .map(x => x.c);
}
function caseCard(c, i) {
  const f = featById[c.uu_id];
  return `<article class="card" style="animation-delay:${Math.min(i * 60, 420)}ms" onclick="openCase('${c.id}')">
    <span class="cat-tag">${esc(c.kategori)}</span>
    <h3>${esc(c.nama)}</h3>
    <div class="meta">${esc(c.uu)} · <b>${esc(c.pasal)}</b></div>
    <div class="verdict"><div class="lbl">Ancaman pidana</div><div class="big">${esc(c.ancaman)}</div></div>
    <p class="desc">${esc(c.penjelasan)}</p>
    <div class="lapor">📍 ${esc(c.lapor)}</div>
  </article>`;
}
function renderCases(q) {
  const res = searchCases(q);
  $('case-results').innerHTML = res.length
    ? res.slice(0, 12).map(caseCard).join('')
    : `<div class="empty">Tidak ada kasus yang cocok. Coba kata kunci lain — mis. pembunuhan, pencurian, KDRT, penipuan online, narkoba, korupsi.</div>`;
  $('case-count').textContent = res.length
    ? `Menampilkan ${Math.min(res.length, 12)} dari ${res.length} kasus yang cocok` + (q ? ` untuk “${q}”` : ' (kasus populer)')
    : '';
}
$('case-chips').innerHTML = POPULAR_CASES.map(k => `<button class="chip gold" onclick="caseChip('${esc(k)}')">${esc(k)}</button>`).join('');
window.caseChip = q => { $('case-q').value = q; renderCases(q); };
$('case-btn').addEventListener('click', () => renderCases($('case-q').value));
$('case-q').addEventListener('input', e => renderCases(e.target.value));
$('case-q').addEventListener('keydown', e => { if (e.key === 'Enter') renderCases(e.target.value); });

/* ---------- Cari UU ---------- */
let lawFilter = { q: '', status: '', shown: 30 };
function filteredLaws() {
  const q = norm(lawFilter.q);
  return LAWS.filter(l => {
    if (lawFilter.status && l.status !== lawFilter.status) return false;
    if (!q) return true;
    const hay = norm(`${l.judul} ${l.tentang} ${l.nomor} ${l.tahun} uu ${l.nomor} ${l.tahun}`);
    return q.split(' ').every(w => hay.includes(w));
  }).sort((a, b) => b.tahun - a.tahun || b.nomor - a.nomor);
}
function lawCard(l, i) {
  const badge = l.status === 'Berlaku' ? 'berlaku' : l.status === 'Dicabut' ? 'dicabut' : l.status === 'Diubah' ? 'diubah' : 'tidak';
  return `<article class="card" style="animation-delay:${Math.min(i * 40, 300)}ms" onclick="openLaw('${l.id}')">
    <span class="badge ${badge}">${esc(l.status)}</span>
    <h3 style="margin-top:8px">UU No. ${l.nomor} Tahun ${l.tahun}</h3>
    <p class="desc">${esc(l.tentang)}</p>
  </article>`;
}
function renderLaws() {
  const res = filteredLaws();
  $('law-results').innerHTML = res.length
    ? res.slice(0, lawFilter.shown).map(lawCard).join('')
    : `<div class="empty">Tidak ada UU yang cocok. Coba kata kunci lain.</div>`;
  $('law-count').textContent = `Menampilkan ${Math.min(res.length, lawFilter.shown)} dari ${res.length.toLocaleString('id-ID')} UU` + (lawFilter.q ? ` untuk “${lawFilter.q}”` : '');
  $('law-more').style.display = res.length > lawFilter.shown ? 'block' : 'none';
}
$('law-btn').addEventListener('click', () => { lawFilter.q = $('law-q').value; lawFilter.shown = 30; renderLaws(); });
$('law-q').addEventListener('input', e => { lawFilter.q = e.target.value; lawFilter.shown = 30; renderLaws(); });
$('law-more').addEventListener('click', () => { lawFilter.shown += 30; renderLaws(); });
document.querySelectorAll('#law-status-chips .chip').forEach(ch => {
  ch.addEventListener('click', () => {
    document.querySelectorAll('#law-status-chips .chip').forEach(x => x.classList.remove('on'));
    ch.classList.add('on');
    lawFilter.status = ch.dataset.status; lawFilter.shown = 30; renderLaws();
  });
});

/* ---------- UU Unggulan ---------- */
function renderFeatured(cat) {
  const cats = [...new Set(FEATURED.map(f => f.kategori))];
  $('feat-chips').innerHTML = ['Semua', ...cats].map(k =>
    `<button class="chip ${cat === k || (!cat && k === 'Semua') ? 'on' : ''}" onclick="renderFeatured('${k === 'Semua' ? '' : esc(k)}')">${esc(k)}</button>`).join('');
  const list = cat ? FEATURED.filter(f => f.kategori === cat) : FEATURED;
  $('feat-results').innerHTML = list.map((f, i) => `
    <article class="card" style="animation-delay:${Math.min(i * 50, 400)}ms" onclick="openLaw('${f.id}')">
      <span class="cat-tag">${esc(f.kategori)}</span>
      <h3>${esc(f.nama)} <small style="color:var(--muted);font-weight:600">· UU ${f.nomor || ''}/${f.tahun || ''}</small></h3>
      <span class="badge ${f.status === 'Berlaku' ? 'berlaku' : f.status === 'Dicabut' ? 'dicabut' : 'diubah'}">${esc(f.status)}</span>
      <p class="desc">${esc(f.ringkasan)}</p>
      <div class="meta">${f.pasal_penting.length ? f.pasal_penting.length + ' pasal penting dibahas' : 'Ringkasan + tautan resmi'}</div>
    </article>`).join('');
}
window.renderFeatured = renderFeatured;

/* ---------- Isi lengkap UU (pembaca pasal) ---------- */
// UU yang teks lengkapnya sudah ada di aplikasi (data/law-texts/).
// Dipakai supaya modal tidak lagi menampilkan catatan "belum diverifikasi"
// untuk UU yang sebenarnya sudah bisa dibaca lengkap di dalam aplikasi.
const LAW_TEXT_IDS = new Set(['uu-1-1974','uu-1-1993','uu-1-1996','uu-1-1997','uu-1-1998','uu-1-1999','uu-1-2000','uu-1-2001','uu-1-2002','uu-1-2008','uu-1-2012','uu-1-2017','uu-1-2020','uu-1-2021','uu-1-2022','uu-1-2023','uu-1-2024','uu-1-2025','uu-1-2026','uu-10-1998','uu-10-1999','uu-10-2005','uu-10-2006','uu-10-2012','uu-10-2013','uu-10-2014','uu-10-2015','uu-10-2018','uu-10-2019','uu-10-2022','uu-10-2023','uu-10-2024','uu-10-2025','uu-10-2026','uu-100-2024','uu-101-2024','uu-102-2024','uu-103-2024','uu-104-2024','uu-105-2024','uu-106-2024','uu-107-2024','uu-108-2024','uu-11-1998','uu-11-1999','uu-11-2003','uu-11-2012','uu-11-2013','uu-11-2018','uu-11-2019','uu-11-2022','uu-11-2023','uu-11-2024','uu-11-2025','uu-110-2024','uu-111-2024','uu-112-2024','uu-113-2024','uu-114-2024','uu-117-2024','uu-118-2024','uu-119-2024','uu-12-1999','uu-12-2011','uu-12-2020','uu-12-2022','uu-12-2024','uu-12-2025','uu-120-2024','uu-121-2024','uu-122-2024','uu-123-2024','uu-124-2024','uu-125-2024','uu-126-2024','uu-127-2024','uu-128-2024','uu-129-2024','uu-13-1999','uu-13-2003','uu-13-2014','uu-13-2015','uu-13-2022','uu-13-2023','uu-13-2024','uu-13-2025','uu-130-2024','uu-131-2024','uu-132-2024','uu-133-2024','uu-134-2024','uu-135-2024','uu-136-2024','uu-137-2024','uu-138-2024','uu-139-2024','uu-14-1999','uu-14-2009','uu-14-2023','uu-14-2024','uu-14-2025','uu-140-2024','uu-141-2024','uu-142-2024','uu-143-2024','uu-144-2024','uu-145-2024','uu-146-2024','uu-147-2024','uu-148-2024','uu-149-2024','uu-15-2008','uu-15-2009','uu-15-2022','uu-15-2023','uu-15-2025','uu-150-2024','uu-16-1999','uu-16-2002','uu-16-2003','uu-16-2009','uu-16-2019','uu-16-2022','uu-16-2024','uu-16-2025','uu-17-2004','uu-17-2009','uu-17-2022','uu-17-2023','uu-17-2024','uu-17-2025','uu-18-2007','uu-18-2023','uu-18-2024','uu-18-2025','uu-19-1999','uu-19-2001','uu-19-2004','uu-19-2009','uu-19-2011','uu-19-2014','uu-19-2023','uu-19-2024','uu-19-2025','uu-2-1996','uu-2-1999','uu-2-2005','uu-2-2015','uu-2-2022','uu-2-2023','uu-2-2024','uu-2-2025','uu-2-2026','uu-20-2003','uu-20-2004','uu-20-2007','uu-20-2023','uu-20-2024','uu-20-2025','uu-21-1999','uu-21-2003','uu-21-2004','uu-21-2007','uu-21-2022','uu-21-2024','uu-21-2025','uu-22-2006','uu-22-2009','uu-22-2023','uu-22-2024','uu-23-2000','uu-23-2004','uu-23-2014','uu-24-1999','uu-25-2002','uu-25-2022','uu-25-2024','uu-26-1999','uu-26-2014','uu-27-1999','uu-27-2000','uu-27-2022','uu-27-2024','uu-27-2026','uu-28-1999','uu-28-2000','uu-28-2014','uu-29-1999','uu-29-2024','uu-3-1994','uu-3-1998','uu-3-2000','uu-3-2010','uu-3-2012','uu-3-2016','uu-3-2019','uu-3-2024','uu-3-2025','uu-3-2026','uu-30-1997','uu-30-2002','uu-30-2024','uu-31-1999','uu-31-2024','uu-32-2009','uu-32-2024','uu-33-1999','uu-33-2024','uu-34-2008','uu-34-2009','uu-34-2024','uu-35-1999','uu-35-2000','uu-35-2004','uu-35-2008','uu-35-2009','uu-35-2014','uu-35-2024','uu-36-2000','uu-36-2024','uu-37-1999','uu-37-2000','uu-37-2009','uu-37-2024','uu-38-1999','uu-38-2008','uu-38-2024','uu-39-1999','uu-39-2007','uu-39-2008','uu-39-2014','uu-39-2024','uu-4-1998','uu-4-2000','uu-4-2004','uu-4-2010','uu-4-2014','uu-4-2015','uu-4-2022','uu-4-2023','uu-4-2024','uu-4-2025','uu-4-2026','uu-40-2007','uu-40-2024','uu-41-2009','uu-41-2024','uu-42-2007','uu-42-2024','uu-43-2024','uu-44-2007','uu-44-2024','uu-45-1999','uu-45-2024','uu-46-1999','uu-46-2024','uu-47-1999','uu-47-2007','uu-47-2024','uu-48-1999','uu-48-2007','uu-48-2024','uu-49-1999','uu-49-2024','uu-5-1994','uu-5-1995','uu-5-1998','uu-5-1999','uu-5-2009','uu-5-2012','uu-5-2015','uu-5-2016','uu-5-2022','uu-5-2023','uu-5-2024','uu-5-2025','uu-5-2026','uu-50-1999','uu-50-2024','uu-51-1999','uu-51-2024','uu-52-1999','uu-52-2024','uu-53-2024','uu-54-1999','uu-54-2024','uu-55-1999','uu-55-2024','uu-56-1999','uu-56-2024','uu-57-2024','uu-58-2024','uu-59-2024','uu-6-1994','uu-6-1998','uu-6-1999','uu-6-2009','uu-6-2010','uu-6-2012','uu-6-2014','uu-6-2015','uu-6-2016','uu-6-2022','uu-6-2023','uu-6-2024','uu-6-2025','uu-60-2024','uu-61-2024','uu-62-2024','uu-63-2024','uu-64-2024','uu-65-2024','uu-66-2024','uu-67-2024','uu-68-2024','uu-69-2024','uu-7-1993','uu-7-1994','uu-7-1997','uu-7-1998','uu-7-1999','uu-7-2006','uu-7-2009','uu-7-2015','uu-7-2017','uu-7-2022','uu-7-2023','uu-7-2025','uu-70-2024','uu-71-2024','uu-72-2024','uu-73-2024','uu-74-2024','uu-75-2024','uu-76-2024','uu-77-2024','uu-78-2024','uu-79-2024','uu-8-1998','uu-8-1999','uu-8-2005','uu-8-2006','uu-8-2009','uu-8-2014','uu-8-2023','uu-8-2024','uu-8-2025','uu-80-2024','uu-81-2024','uu-82-2024','uu-83-2024','uu-84-2024','uu-85-1958','uu-85-2024','uu-86-2024','uu-87-2024','uu-88-2024','uu-89-2024','uu-9-1997','uu-9-1998','uu-9-1999','uu-9-2005','uu-9-2012','uu-9-2014','uu-9-2018','uu-9-2019','uu-9-2022','uu-9-2023','uu-9-2024','uu-9-2025','uu-90-2024','uu-91-2024','uu-92-2024','uu-93-2024','uu-94-2024','uu-95-2024','uu-96-2024','uu-97-2024','uu-98-2024','uu-99-2024']);
const LAW_TEXTS = {};
function pasalNumOf(s) { const m = String(s || '').match(/\d+[a-z]?/i); return m ? m[0] : ''; }
async function fetchJson(url) { try { const r = await fetch(url); if (!r.ok) return null; return await r.json(); } catch (e) { return null; } }
async function loadLawText(id) {
  if (LAW_TEXTS[id] !== undefined) return LAW_TEXTS[id];
  let d = await fetchJson(`data/law-texts/${id}.json`);
  if (!d) {
    // Vercel: file besar dipecah jadi beberapa bagian
    const parts = await Promise.all(Array.from({ length: 10 }, (_, i) =>
      fetchJson(`data/law-texts/${id}-part-${String(i + 1).padStart(2, '0')}.json`)));
    const ok = parts.filter(Boolean);
    if (ok.length) {
      const pasal = ok.flatMap(x => x.pasal || []);
      pasal.sort((a, b) => (parseInt(a.nomor) || 0) - (parseInt(b.nomor) || 0));
      d = { id, nama: ok[0].nama, sumber: ok[0].sumber, jumlah_pasal: ok[0].jumlah_pasal, pasal, catatan: ok[0].catatan || '' };
    }
  }
  LAW_TEXTS[id] = d || null;
  return LAW_TEXTS[id];
}
window.readerFilter = q => {
  const nq = norm(q);
  let shown = 0;
  document.querySelectorAll('#reader-list .pasal-item').forEach(el => {
    const hit = !nq || norm(el.textContent).includes(nq);
    el.style.display = hit ? '' : 'none';
    if (hit) shown++;
  });
  const c = $('reader-count');
  if (c) c.textContent = nq ? `Menampilkan ${shown} pasal yang cocok` : '';
};
window.openLawReader = async (id, target) => {
  // Pembaca harus bisa buka SEMUA UU, bukan cuma 29 UU Unggulan.
  // (Bug 9 Des: f hanya dicari di featById, jadi UU non-unggulan seperti
  // UU 5/2026 langsung "return" diam-diam — tombol tidak berbuat apa-apa.)
  let f = featById[id];
  if (!f) {
    const l = LAWS.find(x => x.id === id);
    if (!l) return;
    f = {
      nama: `UU No. ${l.nomor} Tahun ${l.tahun}`,
      judul: l.judul || l.tentang || '',
      status: l.status,
      kategori: 'Undang-Undang',
      ringkasan: '',
      pasal_id: l.url_pasal || '',
      dpr: DPR_YEAR(l.tahun),
      pdf: ''
    };
  }
  const t = target ? String(target) : '';
  openModal(`<h2>${esc(f.nama)}</h2><p>Memuat isi UU…</p>`);
  const d = await loadLawText(id);
  if (!d || !d.pasal || !d.pasal.length) {
    openModal(`
      <span class="cat-tag">${esc(f.kategori)}</span>
      <h2>${esc(f.nama)}</h2>
      <div class="sub">${esc(f.judul)}<br>Status: <b>${esc(f.status)}</b></div>
      <p>${esc(f.ringkasan)}</p>
      <div class="note">ℹ️ Isi lengkap UU ini belum tersedia di aplikasi — baca teks asli lewat tautan resmi di bawah.</div>
      <div class="btnrow">
        ${f.pasal_id ? `<a class="btn primary" href="${f.pasal_id}" target="_blank" rel="noopener">📜 Baca di pasal.id</a>` : ''}
        <a class="btn" href="${f.dpr}" target="_blank" rel="noopener">🏛️ Dokumen resmi (JDIH DPR)</a>
        ${f.pdf ? `<a class="btn gold" href="${f.pdf}" target="_blank" rel="noopener">📄 PDF asli (JDIH)</a>` : ''}
      </div>
      <div class="note">⚠️ Informasi ini bersifat edukasi umum, <b>BUKAN nasihat hukum</b>. Putusan akhir ada di pengadilan.</div>`);
    return;
  }
  const tIdx = t ? d.pasal.findIndex(p => p.nomor === t) : -1;
  const items = d.pasal.map((p, i) => `
    <div class="pasal-item${i === tIdx ? ' pasal-highlight' : ''}" id="pasal-${i}">
      <div class="pasal-nomor">Pasal ${esc(p.nomor)}</div>
      <div class="pasal-isi">${esc(p.isi)}</div>
    </div>`).join('');
  openModal(`
    <span class="cat-tag">${esc(f.kategori)}</span>
    <h2>${esc(f.nama)}</h2>
    <div class="sub">${esc(f.judul)}<br>Status: <b>${esc(f.status)}</b> · ${d.jumlah_pasal} pasal</div>
    ${d.catatan ? `<div class="note">ℹ️ ${esc(d.catatan)}</div>` : ''}
    <input class="reader-search" placeholder="Cari pasal — ketik nomor atau kata, mis. 466 atau penganiayaan" oninput="readerFilter(this.value)">
    <div class="meta" id="reader-count"></div>
    <div id="reader-list">${items}</div>
    <div class="note">Sumber teks: ${esc(d.sumber || 'peraturan.info')}. Kalau ada selisih, dokumen resmi yang berlaku.</div>
    <div class="btnrow">
      ${f.pasal_id ? `<a class="btn" href="${f.pasal_id}" target="_blank" rel="noopener">📜 Baca di pasal.id</a>` : ''}
      <a class="btn" href="${f.dpr}" target="_blank" rel="noopener">🏛️ Dokumen resmi (JDIH DPR)</a>
      ${f.pdf ? `<a class="btn gold" href="${f.pdf}" target="_blank" rel="noopener">📄 PDF asli (JDIH)</a>` : ''}
    </div>
    <div class="note">⚠️ Informasi ini bersifat edukasi umum, <b>BUKAN nasihat hukum</b>. Putusan akhir ada di pengadilan.</div>`);
  if (tIdx >= 0) {
    const el = document.getElementById('pasal-' + tIdx);
    if (el) setTimeout(() => el.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80);
  }
};

/* ---------- Modal ---------- */
function openModal(html) {
  $('modal-body').innerHTML = html;
  $('modal-back').classList.add('open');
  document.body.style.overflow = 'hidden';
}
function closeModal() { $('modal-back').classList.remove('open'); document.body.style.overflow = ''; }
$('modal-close').addEventListener('click', closeModal);
$('modal-back').addEventListener('click', e => { if (e.target === $('modal-back')) closeModal(); });

window.openCase = id => {
  const c = caseById[id]; if (!c) return;
  const f = featById[c.uu_id];
  const dpr = f ? f.dpr : DPR_YEAR((LAWS.find(l => l.id === c.uu_id) || {}).tahun || '');
  const pdf = f && f.pdf ? `<a class="btn gold" href="${f.pdf}" target="_blank" rel="noopener">📄 PDF asli (JDIH)</a>` : '';
  const num = pasalNumOf(c.pasal);
  openModal(`
    <span class="cat-tag">${esc(c.kategori)}</span>
    <h2>${esc(c.nama)}</h2>
    <div class="sub">${esc(c.uu)} · <b>${esc(c.pasal)}</b></div>
    <div class="verdict"><div class="lbl">Ancaman pidana</div><div class="big">${esc(c.ancaman)}</div></div>
    <div class="section-lbl">Rangkuman ketentuan</div>
    <p>${esc(c.ancaman_detail)}</p>
    <div class="section-lbl">Isi ${esc(c.pasal)} (teks asli)</div>
    <div class="isi-pasal-box" id="case-isi-pasal">Memuat isi pasal…</div>
    <div class="section-lbl">Contoh kenapa bisa dikenakan</div>
    <p>${esc(c.penjelasan)}</p>
    ${c.catatan ? `<div class="note">ℹ️ ${esc(c.catatan)}</div>` : ''}
    <p class="lapor" style="color:var(--green);font-weight:600">📍 ${esc(c.lapor)}</p>
    <div class="btnrow">
      ${f ? `<a class="btn primary" href="#" onclick="openLawReader('${f.id}','${num}');return false">📖 Baca isi ${esc(c.pasal)}</a>` : ''}
      ${f ? `<a class="btn" href="#" onclick="openLaw('${f.id}','${c.id}');return false">📜 Baca ${esc(f.nama)}</a>` : ''}
      <a class="btn" href="${dpr}" target="_blank" rel="noopener">🏛️ Dokumen resmi (JDIH DPR)</a>
      ${pdf}
    </div>
    <div class="note">⚠️ Informasi ini bersifat edukasi umum, <b>BUKAN nasihat hukum</b>. Putusan akhir ada di pengadilan.</div>`);
  // Isi pasal asli di dalam modal kasus (kalau tersedia)
  const box = $('case-isi-pasal');
  if (f && num) {
    loadLawText(f.id).then(d => {
      if (!box) return;
      const p = d && d.pasal ? d.pasal.find(x => x.nomor === num) : null;
      box.innerHTML = p
        ? `<b>Pasal ${esc(p.nomor)}</b><div class="pasal-isi">${esc(p.isi)}</div>`
        : `Isi lengkap pasal ini belum tersedia di aplikasi — ketuk “Baca isi ${esc(c.pasal)}” untuk membaca di pembaca, atau baca teks asli lewat tautan resmi di bawah.`;
    });
  } else if (box) {
    box.textContent = 'Isi lengkap pasal ini belum tersedia di aplikasi — baca teks asli lewat tautan resmi di bawah.';
  }
};

window.openLaw = (id, caseId) => {
  const f = featById[id];
  if (f) {
    const c = caseId ? caseById[caseId] : null;
    const caseNum = c ? (c.pasal.match(/\d+/) || [''])[0] : '';
    const others = f.pasal_penting.filter(p => !caseNum || (p.pasal.match(/\d+/) || [''])[0] !== caseNum);
    const rows = others.map(p => {
      const n = (p.pasal.match(/\d+/) || [''])[0];
      return `<tr class="pasal-row" onclick="openLawReader('${f.id}','${n}')" title="Ketuk untuk membaca isi ${esc(p.pasal)}"><td>${esc(p.pasal)}</td><td>${esc(p.isi)}<br><b>${esc(p.ancaman)}</b></td><td class="go">›</td></tr>`;
    }).join('');
    const caseBox = c ? `<div class="pasal-kasus">⚖️ <b>Pasal untuk kasus “${esc(c.nama)}”</b><br><b>${esc(c.pasal)}</b> — ${esc(c.penjelasan)}<br><b>${esc(c.ancaman_detail || c.ancaman)}</b><br><br><a class="btn primary" href="#" onclick="openLawReader('${f.id}','${caseNum}');return false">📖 Baca isi ${esc(c.pasal)}</a></div>` : '';
    openModal(`
      <span class="cat-tag">${esc(f.kategori)}</span>
      <h2>${esc(f.nama)}</h2>
      <div class="sub">${esc(f.judul)}<br>Status: <b>${esc(f.status)}</b></div>
      <p>${esc(f.ringkasan)}</p>
      ${f.catatan ? `<div class="note">ℹ️ ${esc(f.catatan)}</div>` : ''}
      ${caseBox}
      ${rows ? `<h4>${c ? 'Pasal-pasal penting lainnya di UU ini' : 'Pasal-pasal penting'}</h4><table>${rows}</table>` : (f.pasal_penting.length ? '' : (LAW_TEXT_IDS.has(f.id) ? `<div class="note">✅ Isi lengkap UU ini tersedia di aplikasi — ketuk tombol “Baca isi lengkap UU ini” di bawah untuk membaca pasal demi pasal.</div>` : `<div class="note">ℹ️ Pasal-pasal kunci UU ini belum diverifikasi satu per satu — silakan baca teks asli melalui tautan resmi di bawah.</div>`))}
      <div class="btnrow">
        <a class="btn primary" href="#" onclick="openLawReader('${f.id}');return false">📖 Baca isi lengkap UU ini</a>
        ${f.pasal_id ? `<a class="btn" href="${f.pasal_id}" target="_blank" rel="noopener">📜 Baca di pasal.id</a>` : ''}
        <a class="btn" href="${f.dpr}" target="_blank" rel="noopener">🏛️ Dokumen resmi (JDIH DPR)</a>
        ${f.pdf ? `<a class="btn gold" href="${f.pdf}" target="_blank" rel="noopener">📄 PDF asli (JDIH)</a>` : ''}
      </div>
      <div class="note">⚠️ Informasi ini bersifat edukasi umum, <b>BUKAN nasihat hukum</b>. Putusan akhir ada di pengadilan.</div>`);
    return;
  }
  const l = LAWS.find(x => x.id === id);
  if (!l) return;
  const badge = l.status === 'Berlaku' ? 'berlaku' : l.status === 'Dicabut' ? 'dicabut' : l.status === 'Diubah' ? 'diubah' : 'tidak';
  const hasText = LAW_TEXT_IDS.has(l.id);
  openModal(`
    <h2>UU No. ${l.nomor} Tahun ${l.tahun}</h2>
    <div class="sub">${esc(l.judul)}<br>Status: <span class="badge ${badge}">${esc(l.status)}</span></div>
    ${hasText ? `<div class="note">✅ Isi lengkap UU ini tersedia di aplikasi — ketuk tombol “Baca isi lengkap UU ini” di bawah untuk membaca pasal demi pasal.</div>` : `<p>Undang-undang ini ada di indeks CariPasal (metadata). Detail pasal-pasalnya belum dibahas di aplikasi — baca teks aslinya melalui tautan resmi di bawah.</p>`}
    <div class="btnrow">
      ${hasText ? `<a class="btn primary" href="#" onclick="openLawReader('${l.id}');return false">📖 Baca isi lengkap UU ini</a>` : ''}
      <a class="btn${hasText ? '' : ' primary'}" href="${l.url_pasal}" target="_blank" rel="noopener">📜 Baca di pasal.id</a>
      <a class="btn" href="${DPR_YEAR(l.tahun)}" target="_blank" rel="noopener">🏛️ Dokumen resmi (JDIH DPR)</a>
    </div>
    <div class="note">⚠️ Informasi ini bersifat edukasi umum, <b>BUKAN nasihat hukum</b>. Putusan akhir ada di pengadilan.</div>`);
};

/* ---------- Kuis ---------- */
let quizIdx = 0, quizScore = 0;
function quizShow() {
  const q = QUIZ[quizIdx];
  $('quiz-progress').textContent = `Soal ${quizIdx + 1} dari ${QUIZ.length} · Skor: ${quizScore}`;
  $('quiz-q').textContent = q.pertanyaan;
  $('quiz-explain').textContent = '';
  $('quiz-next').style.display = 'none';
  $('quiz-opts').innerHTML = q.jawaban.map((a, i) =>
    `<button class="quiz-opt" onclick="quizAnswer(${i})">${esc(a)}</button>`).join('');
}
window.quizAnswer = i => {
  const q = QUIZ[quizIdx];
  document.querySelectorAll('#quiz-opts .quiz-opt').forEach((b, j) => {
    b.disabled = true;
    if (j === q.benar) b.classList.add('correct');
    else if (j === i) b.classList.add('wrong');
  });
  if (i === q.benar) quizScore++;
  $('quiz-explain').textContent = `✓ ${q.penjelasan} (${q.pasal})`;
  $('quiz-progress').textContent = `Soal ${quizIdx + 1} dari ${QUIZ.length} · Skor: ${quizScore}`;
  $('quiz-next').style.display = 'block';
  $('quiz-next').textContent = quizIdx + 1 < QUIZ.length ? 'Soal berikutnya →' : 'Lihat hasil';
};
$('quiz-next').addEventListener('click', () => {
  quizIdx++;
  if (quizIdx < QUIZ.length) quizShow();
  else {
    $('quiz-progress').textContent = '';
    $('quiz-q').textContent = '';
    $('quiz-opts').innerHTML = '';
    $('quiz-explain').textContent = '';
    $('quiz-next').style.display = 'none';
    $('quiz-start').style.display = 'block';
    $('quiz-start').textContent = 'Ulangi kuis';
    const box = $('quiz-box');
    const s = document.createElement('div');
    s.className = 'quiz-score';
    s.textContent = `Skor kamu: ${quizScore} dari ${QUIZ.length} 🎉`;
    box.insertBefore(s, $('quiz-start'));
  }
});
$('quiz-start').addEventListener('click', () => {
  document.querySelectorAll('.quiz-score').forEach(e => e.remove());
  $('quiz-start').style.display = 'none';
  quizIdx = 0; quizScore = 0; quizShow();
});

/* ---------- Chatbot "Tanya Hukum" ---------- */
const QUICK_Q = [
  'Pembunuhan dihukum berapa tahun?',
  'KDRT kena pasal apa?',
  'Penipuan online lapor ke mana?',
  'Mencuri motor kena pasal apa?',
  'Narkoba kena berapa tahun?',
  'Korupsi hukumannya apa?',
  'Pelecehan seksual kena pasal apa?',
  'Tidak pakai helm dendanya berapa?',
];
$('chat-chips').innerHTML = QUICK_Q.map(q => `<button onclick="chatAsk('${esc(q)}')">${esc(q)}</button>`).join('');
/* Setelah pengguna bertanya, sembunyikan pertanyaan cepat supaya percakapan lega dibaca;
   tombol kecil di bawahnya bisa menampilkan lagi. */
function hideChatChips(){ $('chat-chips').classList.add('hidden'); $('chat-chips-toggle').classList.add('show'); }
$('chat-chips-toggle').addEventListener('click', () => { $('chat-chips').classList.remove('hidden'); $('chat-chips-toggle').classList.remove('show'); });

let chatGreeted = false;
function chatOpen() {
  $('chat-panel').classList.add('open');
  if (!chatGreeted) {
    chatGreeted = true;
    botSay('Halo! Saya <b>Tanya Hukum</b>, chatbot di dalam CariPasal. Tanya apa saja soal hukum dengan bahasa sehari-hari — mis. “pembunuhan dihukum berapa tahun?” atau “KDRT kena pasal apa?”. Saya jawab dari data terverifikasi di aplikasi ini.');
  }
  $('chat-text').focus();
}
$('chat-fab').addEventListener('click', chatOpen);
$('chat-close').addEventListener('click', () => $('chat-panel').classList.remove('open'));

function bubble(html, who) {
  const d = document.createElement('div');
  d.className = 'bubble ' + who;
  d.innerHTML = html;
  $('chat-body').appendChild(d);
  $('chat-body').scrollTop = $('chat-body').scrollHeight;
}
function botSay(html) { bubble(html, 'bot'); }

function lawLinksFor(c) {
  const f = featById[c.uu_id];
  const dpr = f ? f.dpr : DPR_YEAR((LAWS.find(l => l.id === c.uu_id) || {}).tahun || '');
  let links = `<div class="linkbtns">`;
  if (f) links += `<a href="#" onclick="openLawReader('${f.id}','${pasalNumOf(c.pasal)}');return false">📖 Baca isi ${esc(c.pasal)}</a>`;
  links += `<a href="#" onclick="openCase('${c.id}');return false">⚖️ Lihat detail kasus</a>`;
  links += `<a href="${dpr}" target="_blank" rel="noopener">🏛️ Dokumen resmi (JDIH DPR)</a>`;
  if (f && f.pdf) links += `<a class="gold" href="${f.pdf}" target="_blank" rel="noopener">📄 PDF asli (JDIH)</a>`;
  links += `</div>`;
  return links;
}

function answerChat(q) {
  const nq = norm(q);
  const wantsLapor = /lapor|melapor|kemana|ke mana|adukan|mengadu/.test(nq);
  // 1) cari kasus terbaik
  let best = null, bestScore = 0;
  for (const c of CASES) {
    const s = caseScore(q, c);
    if (s > bestScore) { bestScore = s; best = c; }
  }
  if (best && bestScore >= 6) {
    let ans = `<b>${esc(best.nama)}</b> diatur di <b>${esc(best.uu)} ${esc(best.pasal)}</b>, ancaman <b>${esc(best.ancaman)}</b>.`;
    if (wantsLapor) ans += `<br>📍 ${esc(best.lapor)}`;
    ans += lawLinksFor(best);
    return ans;
  }
  // 2) cari UU unggulan berdasarkan nama/nomor
  for (const f of FEATURED) {
    const nf = norm(f.nama);
    const num = `uu ${f.nomor} ${f.tahun}`;
    if ((nf.length > 2 && nq.includes(nf)) || nq.includes(num) || nq.includes(norm(f.judul).slice(0, 30))) {
      return `<b>${esc(f.nama)}</b> — ${esc(f.ringkasan)}<div class="linkbtns"><a href="#" onclick="openLaw('${f.id}');return false">📜 Baca ${esc(f.nama)}</a><a href="${f.dpr}" target="_blank" rel="noopener">🏛️ Dokumen resmi (JDIH DPR)</a>${f.pdf ? `<a class="gold" href="${f.pdf}" target="_blank" rel="noopener">📄 PDF asli (JDIH)</a>` : ''}</div>`;
    }
  }
  // 2b) cari di indeks 1.903 UU: berdasarkan nomor (+tahun) atau kata kunci judul.
  //     Supaya "uu no 27" tidak lagi mentok — chatbot harus bisa menjawab soal UU apa pun,
  //     minimal memberi info + tautan ke UU-nya, bukan cuma "belum punya data".
  const nums = (nq.match(/\d+/g) || []).map(Number);
  const hasUU = /\buu\b/.test(nq);
  let lawHits = [], byNumber = false;
  if (hasUU && nums.length) {
    const no = nums.find(n => n >= 1 && n <= 500);
    const yr = nums.find(n => n >= 1945 && n <= 2030);
    if (no) { lawHits = LAWS.filter(l => l.nomor === no && (!yr || l.tahun === yr)).sort((a, b) => b.tahun - a.tahun); byNumber = true; }
  }
  if (!lawHits.length && hasUU) {
    const stop = new Set(['tentang', 'tahun', 'nomor', 'undang', 'hukum', 'pasal', 'berapa', 'apakah', 'adalah', 'dimana', 'bagaimana', 'kenapa', 'yang', 'atau', 'saja']);
    const words = nq.split(' ').filter(w => w.length >= 4 && !stop.has(w) && w !== 'uu');
    if (words.length) {
      lawHits = LAWS.filter(l => {
        const t = norm(l.tentang + ' ' + l.judul);
        return words.every(w => t.includes(w));
      }).sort((a, b) => b.tahun - a.tahun).slice(0, 3);
    }
  }
  if (lawHits.length === 1) {
    const l = lawHits[0];
    const hasText = LAW_TEXT_IDS.has(l.id);
    return `<b>UU No. ${l.nomor} Tahun ${l.tahun}</b> — ${esc(l.tentang)}.<br>Status: <b>${esc(l.status)}</b>.${hasText ? `<br>✅ Isi lengkap UU ini sudah bisa dibaca di aplikasi.` : `<br>ℹ️ Teks lengkap UU ini sedang dimasukkan ke aplikasi — sementara baca ringkasannya di bawah.`}<div class="linkbtns">${hasText ? `<a href="#" onclick="openLawReader('${l.id}');return false">📖 Baca isi lengkap UU ini</a>` : ''}<a href="#" onclick="openLaw('${l.id}');return false">📜 Baca UU No. ${l.nomor} Tahun ${l.tahun}</a><a href="${l.url_pasal}" target="_blank" rel="noopener">📜 Baca di pasal.id</a><a href="${DPR_YEAR(l.tahun)}" target="_blank" rel="noopener">🏛️ Dokumen resmi (JDIH DPR)</a></div>`;
  }
  if (lawHits.length > 1) {
    const rows = lawHits.slice(0, 5).map(l => `<a href="#" onclick="openLaw('${l.id}');return false">📜 UU No. ${l.nomor} Tahun ${l.tahun} — ${esc(l.tentang)} (${esc(l.status)})</a>`).join('');
    const head = byNumber ? `Ketemu ${lawHits.length} UU nomor ${lawHits[0].nomor} — ketuk salah satu untuk membacanya:` : `Ketemu ${lawHits.length} UU yang cocok — ketuk salah satu untuk membacanya:`;
    return `${head}<div class="linkbtns">${rows}</div>`;
  }
  return FALLBACK;
}

window.chatAsk = q => {
  bubble(esc(q), 'user');
  hideChatChips();
  setTimeout(() => botSay(answerChat(q)), 250);
};
function chatSend() {
  const v = $('chat-text').value.trim();
  if (!v) return;
  $('chat-text').value = '';
  bubble(esc(v), 'user');
  hideChatChips();
  setTimeout(() => botSay(answerChat(v)), 250);
}
$('chat-send').addEventListener('click', chatSend);
$('chat-text').addEventListener('keydown', e => { if (e.key === 'Enter') chatSend(); });

/* ---------- Boot ---------- */
loadData().then(() => {
  renderCases('');
  renderLaws();
  renderFeatured('');
}).catch(err => {
  $('case-results').innerHTML = `<div class="empty">Gagal memuat data. Periksa koneksi lalu muat ulang halaman.</div>`;
  console.error(err);
});
