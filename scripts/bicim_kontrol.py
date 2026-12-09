"""Tablo / madde işareti biçim kuralları — Yanar Şömine (WP) ve sominerehberi.com üreticileri ortak modülü.

Aynı dosya iki repoda da vardır: destek-talebi/scripts/bicim_kontrol.py ve somine-rehberi/scripts/bicim_kontrol.py.

Kullanım (üretici içinde):
    KURAL_MD                 → markdown gövde üreten istemlere eklenecek kural metni
    eksikler_md(body)        → markdown gövdede eksik/hatalı biçim için Türkçe sorun listesi (validate()'e eklenir)
    say_md(body) / say_html(h) → (tablo_sayısı, liste_sayısı) ölçümü

Kurallar (tüm seriler):
  * Gövdede 1-2 tablo: 3-5 sütun, en az 3 veri satırı, başlık satırı, hücreler kısa.
  * Gövdede en az 1 madde listesi (3-7 madde); Kısaca kutusu sayılmaz.
  * Tablo ve liste metni özetler, paragrafların yerine geçmez; yalnız metinde geçen bilgi, fiyat/sayı uydurma yok.
"""

import re

TABLO_MIN, TABLO_MAX = 1, 2
SUTUN_MIN, SUTUN_MAX = 3, 5
SATIR_MIN = 3
HUCRE_MAX = 140  # karakter
LISTE_MIN = 1
MADDE_MIN = 3

KURAL_MD = f"""TABLO VE MADDE İŞARETİ (zorunlu):
- Gövdede {TABLO_MIN}-{TABLO_MAX} adet markdown tablo kullan (| başlık | başlık | ... | ardından |---|---| satırı).
  Tablo {SUTUN_MIN}-{SUTUN_MAX} sütun ve en az {SATIR_MIN} veri satırı olsun; ilk sütun karşılaştırılan konu/durum/kriter olsun.
  Hücreler kısa ifade (en fazla ~15 kelime); tablonun hemen üstünde onu tanıtan bir cümle yaz, tabloyu bir "## " bölümünün içine koy.
  Tabloya yalnızca yazıda anlattığın bilgiyi koy; fiyat, ölçü, yüzde gibi sayı uydurma.
- Gövdede en az {LISTE_MIN} madde listesi ("- " ile, {MADDE_MIN}-7 madde, her madde tek fikir) kullan; adım anlatıyorsan numaralı liste ("1. ") kullan.
- Paragrafları silme: tablo ve liste metni özetler, açıklamanın yerine geçmez. Her bölüm yine en az bir dolu paragraf içersin."""

KURAL_HTML = KURAL_MD.replace(
    'markdown tablo kullan (| başlık | başlık | ... | ardından |---|---| satırı)',
    'HTML tablo kullan (<table><thead><tr><th>…</th></tr></thead><tbody><tr><td>…</td></tr></tbody></table>)').replace(
    '"## " bölümünün', '<h2> bölümünün').replace(
    '("- " ile,', '(<ul><li> ile,').replace('numaralı liste ("1. ")', 'numaralı liste (<ol><li>)')


def _md_tablolar(body):
    """Ardışık '|' satır bloklarını döndürür: [[satır_hücreleri, ...], ...] (ayırıcı satır hariç) + ayırıcı var mı."""
    out, cur = [], []
    for line in body.splitlines() + [""]:
        s = line.strip()
        if s.startswith("|"):
            cur.append(s)
            continue
        if cur:
            out.append(cur)
            cur = []
    tablolar = []
    for blok in out:
        ayirici = len(blok) > 1 and re.fullmatch(r"\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?", blok[1]) is not None
        satirlar = [[c.strip() for c in r.strip("|").split("|")] for i, r in enumerate(blok) if not (ayirici and i == 1)]
        tablolar.append((satirlar, ayirici))
    return tablolar


def _md_listeler(body):
    """Ardışık madde bloklarının madde sayıları (boş satırla ayrılmış maddeler aynı liste sayılır)."""
    sayilar, n, bos = [], 0, False
    for line in body.splitlines():
        if re.match(r"^\s*(?:[-*]|\d+[.)])\s+\S", line):
            n += 1
            bos = False
        elif not line.strip() and n:
            bos = True
        else:
            if n:
                sayilar.append(n)
            n, bos = 0, False
    if n:
        sayilar.append(n)
    return sayilar


def say_md(body):
    return len(_md_tablolar(body)), sum(1 for k in _md_listeler(body) if k >= MADDE_MIN)


def say_html(h):
    return len(re.findall(r"<table\b", h, re.I)), len(re.findall(r"<(?:ul|ol)\b", h, re.I))


def eksikler_md(body, tablo_min=TABLO_MIN, tablo_max=TABLO_MAX, liste_min=LISTE_MIN):
    sorun = []
    tablolar = _md_tablolar(body)
    if len(tablolar) < tablo_min:
        sorun.append(f"gövdede markdown tablo yok; en az {tablo_min} tablo gerekli ({SUTUN_MIN}-{SUTUN_MAX} sütun, en az "
                     f"{SATIR_MIN} veri satırı, başlık + |---| ayırıcı satırı) — uygun bir bölümü ---SECTION--- ile "
                     "tablo ekleyerek yeniden ver; tabloya yalnız yazıdaki bilgiyi koy")
    if len(tablolar) > tablo_max:
        sorun.append(f"gövdede {len(tablolar)} tablo var; en fazla {tablo_max} olmalı — fazlasını paragraf/listeye çevir")
    for i, (satirlar, ayirici) in enumerate(tablolar, 1):
        if not ayirici:
            sorun.append(f"{i}. tabloda başlıktan sonra |---|---| ayırıcı satırı yok")
            continue
        sut = {len(r) for r in satirlar}
        if len(sut) != 1:
            sorun.append(f"{i}. tablonun satırlarında sütun sayısı tutarsız ({sorted(sut)})")
        k = max(sut)
        if not SUTUN_MIN <= k <= SUTUN_MAX:
            sorun.append(f"{i}. tablo {k} sütun; {SUTUN_MIN}-{SUTUN_MAX} sütun olmalı")
        if len(satirlar) - 1 < SATIR_MIN:
            sorun.append(f"{i}. tabloda {len(satirlar) - 1} veri satırı var; en az {SATIR_MIN} olmalı")
        uzun = [c for r in satirlar for c in r if len(c) > HUCRE_MAX]
        if uzun:
            sorun.append(f"{i}. tabloda çok uzun hücre var ('{uzun[0][:60]}…'); hücreleri kısa ifadeye indir")
        if any(not c for r in satirlar[1:] for c in r):
            sorun.append(f"{i}. tabloda boş hücre var")
    listeler = [k for k in _md_listeler(body) if k >= MADDE_MIN]
    if len(listeler) < liste_min:
        sorun.append(f"gövdede en az {liste_min} madde listesi ('- ' ile {MADDE_MIN}-7 madde) olmalı — uygun bir bölüme "
                     "---EKLE--- ya da ---SECTION--- ile liste ekle")
    return sorun


def eksikler_html(h, tablo_min=TABLO_MIN, liste_min=LISTE_MIN):
    sorun = []
    tablolar = re.findall(r"<table\b[\s\S]*?</table>", h, re.I)
    if len(tablolar) < tablo_min:
        sorun.append(f"gövdede tablo yok; en az {tablo_min} HTML tablo gerekli")
    for i, t in enumerate(tablolar, 1):
        satirlar = re.findall(r"<tr\b[\s\S]*?</tr>", t, re.I)
        if len(satirlar) - 1 < SATIR_MIN:
            sorun.append(f"{i}. tabloda en az {SATIR_MIN} veri satırı olmalı")
        if satirlar:
            k = len(re.findall(r"<t[hd]\b", satirlar[0], re.I))
            if not SUTUN_MIN <= k <= SUTUN_MAX:
                sorun.append(f"{i}. tablo {k} sütun; {SUTUN_MIN}-{SUTUN_MAX} sütun olmalı")
    if len(re.findall(r"<(?:ul|ol)\b", h, re.I)) < liste_min:
        sorun.append(f"gövdede en az {liste_min} madde listesi olmalı")
    return sorun
