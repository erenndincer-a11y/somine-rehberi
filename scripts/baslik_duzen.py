"""Başlık hiyerarşisi düzenleyici (H2/H3) — Yanar Şömine WP (HTML) ve sominerehberi (Markdown).

Kural seti (metin DEĞİŞMEZ, yalnızca başlık düzeyleri ve eklenen kısa üst başlıklar):
  1. Ardışık numaralı öğe H2'leri ("1. …", "1. Adım: …", "Neden 1: …") → H3; önlerine tek bir üst H2 eklenir.
  2. Sorun yazılarında ardışık belirti H2'leri ("… Geliyorsa", "… Çıkıyorsa") → H3, üst H2 "Belirtiye Göre Çözüm".
  3. Alternatif yazılarında "Artıları/Eksileri" içeren ardışık seçenek H2'leri → H3, üst H2 "Alternatifler".
  4. H2 bölümü içinde tek başına satır olan kalın ara başlık → H3 (H3 altındaysa kalın kalır; H4 kullanılmaz).
  5. SSS soruları (WP <summary>) → <h3> (görünüm aynı kalır).
  6. Ürün H3'lerinin ardından gelen "### Karşılaştırma Tablosu" → H2.
"""
import re

H3_INLINE = 'style="display:inline;font-size:inherit;line-height:inherit;margin:0;font-weight:inherit;"'
RUNS = [  # (desen, üst başlık) — sıra önemli: özelden genele
    (re.compile(r'^\d+\.\s*Adım\b'), "Adım Adım Seçim"),
    (re.compile(r'^Neden \d+\s*:'), "Olası Nedenler"),
    (re.compile(r'^\d+\.\s+\S'), "Öne Çıkan Seçenekler"),
    (re.compile(r'(?:[ıiuü]yorsa|[ıiuü]rse|[ae]rse|sa|se)$', re.I), "Belirtiye Göre Çözüm"),
]
SYMPTOM = re.compile(r'[ıiuü]?yorsa$|[ıiuü]yorsa\??$', re.I)


def _plain(s):
    return re.sub(r'<[^>]+>', '', s).replace('&#8217;', "'").strip()


def _runs(items, alt_flags=None, secenek=True):
    """items: [(index, text)] H2 listesi. Dönen: [(start_i, end_i, parent)] (items indeksleri)."""
    out, i = [], 0
    while i < len(items):
        txt = items[i][1]
        pat = None
        if re.match(r'^\d+\.\s*Adım\b', txt): pat = (r'^\d+\.\s*Adım\b', "Adım Adım Seçim")
        elif re.match(r'^Neden \d+\s*:', txt): pat = (r'^Neden \d+\s*:', "Olası Nedenler")
        elif secenek and re.match(r'^\d+\.\s+\S', txt): pat = (r'^\d+\.\s+\S', "Öne Çıkan Seçenekler")
        elif SYMPTOM.search(txt): pat = ('SYM', "Belirtiye Göre Çözüm")
        elif alt_flags and alt_flags[i]: pat = ('ALT', "Alternatifler")
        if not pat:
            i += 1; continue
        j = i
        while j + 1 < len(items):
            t2 = items[j + 1][1]
            ok = (SYMPTOM.search(t2) if pat[0] == 'SYM' else alt_flags[j + 1] if pat[0] == 'ALT'
                  else re.match(pat[0], t2))
            if not ok: break
            j += 1
        if j > i: out.append((i, j, pat[1]))
        i = j + 1
    return out


# ── WordPress HTML ────────────────────────────────────────────────────────
def duzenle_html(h):
    secenek = 'yss-en-iyiler' in h  # düz numaralı H2 yalnız 'en iyiler' listelerinde seçenektir
    deg = []
    # 5. SSS soruları
    n0 = h
    h = re.sub(r'(<summary class="yss-faq-q">)(?!<h3)(.*?)(</summary>)', rf'\1<h3 {H3_INLINE}>\2</h3>\3', h, flags=re.S)
    if h != n0: deg.append("sss-h3")
    h2s = list(re.finditer(r'<h2([^>]*)>(.*?)</h2>', h, re.S))
    items = [(m, _plain(m.group(2))) for m in h2s]
    # bölüm içerikleri (alternatif seçenek tespiti için)
    alt = []
    for k, (m, _) in enumerate(items):
        end = items[k + 1][0].start() if k + 1 < len(items) else len(h)
        alt.append(bool(re.search(r'<strong>\s*(Artıları|Eksileri)', h[m.end():end])))
    runs = _runs(items, alt, secenek)
    # sondan başa uygula (indeksler kaymasın)
    for a, b, parent in reversed(runs):
        for k in range(b, a - 1, -1):
            m = items[k][0]
            h = h[:m.start()] + f'<h3{m.group(1)}>{m.group(2)}</h3>' + h[m.end():]
        prev = items[a - 1][1] if a > 0 else ""
        if prev != parent:
            m = items[a][0]
            h = h[:m.start()] + f'<h2>{parent}</h2>\n' + h[m.start():]
        deg.append(f"grup:{parent}({b - a + 1})")
    # 4. H2 bağlamındaki kalın ara başlık paragrafları → H3
    out, ctx, pos = [], 2, 0
    for m in re.finditer(r'<h([23])[^>]*>|<p>\s*<strong>([^<]{4,120})</strong>\s*</p>', h):
        if m.group(1):
            ctx = int(m.group(1)); continue
        if ctx == 2 and not re.match(r'^(Artıları|Eksileri|Dikkat|Nasıl anlaşılır|Ne yapılabilir|Nelere bakılır)', m.group(2)):
            out.append((m.start(), m.end(), f'<h3>{m.group(2).strip().rstrip(":")}</h3>'))
    for s, e, r in reversed(out):
        h = h[:s] + r + h[e:]
    if out: deg.append(f"kalin-h3({len(out)})")
    return h, deg


# ── Markdown (sominerehberi) ─────────────────────────────────────────────
def duzenle_md(t):
    deg = []
    fm_end = t.index('\n---', 3) + 4
    fm, body = t[:fm_end], t[fm_end:]
    lines = body.split('\n')
    h2 = [(i, l[3:].strip()) for i, l in enumerate(lines) if l.startswith('## ')]
    runs = _runs(h2, secenek='category: en-iyiler' in fm)
    for a, b, parent in reversed(runs):
        for k in range(a, b + 1):
            i = h2[k][0]; lines[i] = '### ' + lines[i][3:]
        prev = h2[a - 1][1] if a > 0 else ""
        if prev != parent:
            lines.insert(h2[a][0], f'## {parent}\n')
        deg.append(f"grup:{parent}({b - a + 1})")
    # 6. ürün H3'lerinden sonra gelen "### Karşılaştırma Tablosu"
    for i, l in enumerate(lines):
        if re.match(r'^### (Model )?Karşılaştırma Tablosu\s*$', l):
            lines[i] = '## ' + l[4:]; deg.append("tablo-h2")
    # 4. kalın ara başlık
    ctx, n = 2, 0
    for i, l in enumerate(lines):
        if l.startswith('## '): ctx = 2
        elif l.startswith('### '): ctx = 3
        elif ctx == 2 and re.match(r'^\*\*[^*]{4,140}\*\*\s*$', l) and (i + 1 < len(lines)):
            lines[i] = '### ' + l.strip()[2:-2].strip().rstrip(':'); n += 1
    if n: deg.append(f"kalin-h3({n})")
    return fm + '\n'.join(lines), deg
