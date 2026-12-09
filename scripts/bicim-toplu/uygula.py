#!/usr/bin/env python3
"""
sominerehberi.com — eski yazılara tablo + madde listesi ekler (toplu, Anthropic Batch API).

Model yazıyı yeniden YAZMAZ; yalnızca işlem listesi döndürür:
  {"tur": "tablo", "baslik": "<mevcut ## / ### başlık metni>", "yeni_bolum": "<isteğe bağlı yeni ## başlık>",
   "giris": "<tabloyu tanıtan 1 cümle>", "satirlar": [["başlık1", ...], ["...", ...]]}
  {"tur": "liste", "paragraflar": ["<mevcut paragrafın birebir metni>", ...], "numarali": false}
Script işlemleri uygular → metin korunur (liste: paragraflar aynen madde olur; tablo: yalnızca eklenir).
Sonuç bicim_kontrol.eksikler_md + metin-koruma kontrolünden geçmezse geri bildirimle ikinci tur yapılır.
Değişiklikler git geçmişinde saklanır (yedek = önceki commit).

Kullanım: python uygula.py [--dry-run] [--slug a,b] [--limit N]
Env: ANTHROPIC_API_KEY (CLAUDE_MODEL isteğe bağlı)
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

import anthropic

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
POSTS = ROOT / "src" / "content" / "yazilar"
KATEGORILER = {"somine-sorunlari", "somine-bilgisi", "en-iyiler"}
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")


def _load(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


bk = _load("bicim_kontrol", HERE.parent / "bicim_kontrol.py")
bd = _load("baslik_duzen", HERE.parent / "baslik_duzen.py")


def log(*a):
    print(*a, flush=True)


SISTEM = f"""Sen sominerehberi.com'da yayımlanmış bir şömine yazısının BİÇİMİNİ iyileştiren editörsün.
Görevin: yazıya okurun bir bakışta tarayabileceği tablo ve madde listesi kazandırmak. Yazıyı yeniden YAZMA.

YALNIZCA şu JSON'u döndür (başka metin, kod çiti yok):
{{"islemler": [ ... ]}}

İşlem türleri:
1) Tablo ekle (1 ya da 2 adet; en az 1 zorunlu):
   {{"tur": "tablo", "baslik": "<yazıdaki mevcut ## ya da ### başlığın metni, # işaretleri olmadan, BİREBİR>",
     "yeni_bolum": "<boş bırak ya da bu başlıktan ÖNCE eklenecek yeni ## bölüm başlığı, ör. 'X Bir Bakışta'>",
     "giris": "<tabloyu tanıtan tek cümle>",
     "satirlar": [["Sütun 1", "Sütun 2", "Sütun 3"], ["...", "...", "..."], ...]}}
   - yeni_bolum boşsa tablo, "baslik" başlığının hemen altına (o bölümün ilk paragrafından önce) eklenir.
   - İlk satır sütun başlıkları. {bk.SUTUN_MIN}-{bk.SUTUN_MAX} sütun, {bk.SATIR_MIN}-7 veri satırı, hücreler kısa ifade (en fazla ~15 kelime), boş hücre yok.
   - İlk sütun karşılaştırılan konu/durum/kriter/seçenek olsun.
   - Tabloya YALNIZCA yazıda zaten geçen bilgiyi koy. Fiyat, ölçü, yüzde, süre, garanti gibi yazıda olmayan bilgi ya da sayı EKLEME.
     Rakip firma/marka adı yazma. Hücrelerde markdown link ve | karakteri kullanma.
2) Paragrafları listeye çevir (yazıda gövdede hiç madde listesi yoksa en az 1 zorunlu, varsa isteğe bağlı):
   {{"tur": "liste", "paragraflar": ["<paragraf 1'in BİREBİR tam metni>", "<paragraf 2>", "..."], "numarali": false}}
   - Yalnızca ARDIŞIK, her biri kısa (1-3 cümle) ve aynı türden öğe sayan 3-7 paragrafı seç (adımlar, uyarılar, kontrol maddeleri).
   - Paragraf metnini kelimesi kelimesine aynen kopyala; değiştirme. Adım sırası anlatıyorsa numarali: true.
3) Uygun ardışık kısa paragraf YOKSA liste yerine bölüm sonuna özet liste ekle:
   {{"tur": "ozet_liste", "baslik": "<mevcut ## / ### başlık, BİREBİR>", "giris": "<listeyi tanıtan kısa cümle>",
     "maddeler": ["...", "..."], "numarali": false}}
   - 3-6 madde; her madde o bölümde ZATEN yazan bir bilgiyi tek cümleyle özetler. Yeni bilgi, sayı, ürün ya da öneri ekleme.

Kurallar: hiçbir paragrafı silme, kısaltma ya da yeniden yazma. Tablo metni özetler, yerine geçmez.
Güvenlik konularında (baca içi, gaz, elektrik) tabloya müdahale önerisi koyma; yazının uyarı diliyle uyumlu kal."""


def bolumle(text):
    fm, body = text.split("---", 2)[1:]
    return "---" + fm + "---", body


def kategori(fm):
    m = re.search(r"^category:\s*(\S+)", fm, re.M)
    return m.group(1) if m else ""


def tablo_md(satirlar):
    t = lambda r: "| " + " | ".join(c.replace("|", "/").strip() for c in r) + " |"  # noqa: E731
    return "\n".join([t(satirlar[0]), "|" + "---|" * len(satirlar[0])] + [t(r) for r in satirlar[1:]])


def _norm(s):
    return re.sub(r"\s+", " ", s).strip()


def _kaba(s):
    return " ".join(re.findall(r"\w+", s.lower()))


def _bul(bloklar, p):
    """Paragrafı birebir, olmazsa kelime dizisi benzerliğiyle (>= %90) bulur; yazıdaki ASIL metin kullanılır."""
    import difflib
    i = next((i for i, b in enumerate(bloklar) if _norm(b) == _norm(p)), None)
    if i is not None:
        return i
    hedef = _kaba(p)
    skor = [(difflib.SequenceMatcher(None, _kaba(b), hedef).ratio(), i) for i, b in enumerate(bloklar)]
    en = max(skor, default=(0, None))
    return en[1] if en[0] >= 0.9 else None


def uygula(body, islemler):
    """İşlemleri uygular; (yeni_body, sorunlar) döndürür."""
    sorun = []
    for op in islemler:
        if op.get("tur") == "liste":
            pars = [p for p in op.get("paragraflar", []) if p.strip()]
            if len(pars) < bk.MADDE_MIN:
                sorun.append("liste işlemi en az 3 paragraf içermeli")
                continue
            bloklar = re.split(r"\n\s*\n", body)
            idx = [_bul(bloklar, p) for p in pars]
            if any(i is not None and re.match(r"\s*(#|\||[-*] |\d+\. )", bloklar[i]) for i in idx):
                sorun.append("liste işlemi başlık, tablo ya da mevcut liste satırı içeremez")
                continue
            if None in idx:
                eksik = pars[idx.index(None)][:70]
                sorun.append(f"liste işlemindeki paragraf yazıda birebir bulunamadı: '{eksik}…' — metni aynen kopyala")
                continue
            if idx != list(range(idx[0], idx[0] + len(idx))):
                sorun.append("liste işlemindeki paragraflar yazıda ardışık değil")
                continue
            num = bool(op.get("numarali"))
            maddeler = [(f"{k}. " if num else "- ") + _norm(bloklar[i]) for k, i in enumerate(idx, 1)]
            bloklar[idx[0]: idx[-1] + 1] = ["\n".join(maddeler)]
            body = "\n\n".join(bloklar)
        elif op.get("tur") == "ozet_liste":
            maddeler = [_norm(str(x)) for x in op.get("maddeler", []) if str(x).strip()]
            baslik = _norm(op.get("baslik", "")).lstrip("#").strip()
            m = next((mm for mm in re.finditer(r"(?m)^(#{2,3}) (.+)$", body) if _norm(mm.group(2)).lower() == baslik.lower()), None)
            if not m:
                sorun.append(f"özet liste başlığı yazıda yok: '{baslik[:70]}'")
                continue
            if not 3 <= len(maddeler) <= 6:
                sorun.append("özet liste 3-6 madde olmalı")
                continue
            sonraki = re.compile(r"(?m)^#{2,3} ").search(body, m.end())
            yer = sonraki.start() if sonraki else len(body)
            num = bool(op.get("numarali"))
            liste = "\n".join((f"{k}. " if num else "- ") + x for k, x in enumerate(maddeler, 1))
            giris = _norm(op.get("giris", ""))
            body = body[:yer].rstrip() + "\n\n" + (giris + "\n\n" if giris else "") + liste + "\n\n" + body[yer:]
        elif op.get("tur") == "tablo":
            satirlar = [[_norm(str(c)) for c in r] for r in op.get("satirlar", [])]
            baslik = _norm(op.get("baslik", "")).lstrip("#").strip()
            m = None
            for mm in re.finditer(r"(?m)^(#{2,3}) (.+)$", body):
                if _norm(mm.group(2)).lower() == baslik.lower():
                    m = mm
                    break
            if not m:
                sorun.append(f"tablo işlemindeki başlık yazıda yok: '{baslik[:70]}' — mevcut bir ## / ### başlığı birebir yaz")
                continue
            if re.search(r"\d[\d.,]*\s?(TL|₺|lira)\b", json.dumps(satirlar, ensure_ascii=False), re.I):
                sorun.append("tabloda fiyat var")
                continue
            giris = _norm(op.get("giris", ""))
            blok = (giris + "\n\n" if giris else "") + tablo_md(satirlar) if satirlar else ""
            yeni = _norm(op.get("yeni_bolum", "")).lstrip("#").strip()
            if yeni:
                body = body[:m.start()] + f"## {yeni}\n\n{blok}\n\n" + body[m.start():]
            else:
                body = body[:m.end()] + f"\n\n{blok}\n" + body[m.end():]
        else:
            sorun.append(f"bilinmeyen işlem türü: {op.get('tur')}")
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body, sorun


def koruma(eski, yeni):
    """Eski metnin cümlelerinin yeni metinde korunma oranı (liste işaretleri yok sayılır)."""
    temiz = lambda s: re.findall(r"\w+", re.sub(r"(?m)^\s*(?:[-*]|\d+\.)\s+", "", s).lower())  # noqa: E731
    w1, w2 = temiz(eski), temiz(yeni)
    s1 = {" ".join(w1[i:i + 6]) for i in range(len(w1) - 5)}
    s2 = {" ".join(w2[i:i + 6]) for i in range(len(w2) - 5)}
    return len(s1 & s2) / max(1, len(s1))


def denetle(eski, yeni, op_sorun):
    s = bk.eksikler_md(yeni)
    if s:
        s = list(op_sorun) + s  # başarısız işlem ancak sonuç kurala uymuyorsa sorun sayılır
    k = koruma(eski, yeni)
    if k < 0.97:
        s.append(f"metin korunmadı (%{k * 100:.0f}); paragrafları değiştirme")
    return s


def istek(slug, body, geri=None):
    msgs = [{"role": "user", "content": f"YAZI ({slug}):\n\n{body}"}]
    if geri:
        msgs += [{"role": "assistant", "content": geri["cevap"]},
                 {"role": "user", "content": "Uygulanamadı ya da kontrolden geçmedi: " + "; ".join(geri["sorun"])
                  + ". Düzeltilmiş JSON'un TAMAMINI ver."}]
    return {"custom_id": slug[:64], "params": {"model": MODEL, "max_tokens": 3000,
                                               "system": [{"type": "text", "text": SISTEM, "cache_control": {"type": "ephemeral"}}],
                                               "messages": msgs}}


def batch_calistir(client, istekler):
    b = client.messages.batches.create(requests=istekler)
    log(f"Batch {b.id}: {len(istekler)} istek gönderildi")
    t0 = time.time()
    while True:
        b = client.messages.batches.retrieve(b.id)
        if b.processing_status == "ended":
            break
        if time.time() - t0 > 5 * 3600:
            sys.exit("Batch 5 saatte bitmedi")
        time.sleep(30)
    out = {}
    for r in client.messages.batches.results(b.id):
        if r.result.type == "succeeded":
            out[r.custom_id] = next((c.text for c in r.result.message.content if c.type == "text"), "")
        else:
            out[r.custom_id] = None
    log(f"Batch bitti ({int(time.time() - t0)} sn)")
    return out


def cozumle(cevap):
    cevap = re.sub(r"```(?:json)?", "", cevap or "")
    i = cevap.find("{")
    return json.JSONDecoder().raw_decode(cevap, i)[0]["islemler"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--slug", default="")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    hedef = {}
    for f in sorted(POSTS.glob("*.md")):
        text = f.read_text(encoding="utf-8")
        fm, body = bolumle(text)
        if a.slug and f.stem not in a.slug.split(","):
            continue
        if kategori(fm) not in KATEGORILER or not bk.eksikler_md(body) or bk.say_md(body)[0]:
            continue  # zaten tablosu olan (ör. orijinal veri tabloları) yazılara dokunma
        hedef[f.stem[:64]] = (f, fm, body)
    if a.limit:
        hedef = dict(list(hedef.items())[:a.limit])
    log(f"Hedef yazı: {len(hedef)}")
    if not hedef:
        return
    client = anthropic.Anthropic()
    bitti, geri = {}, {}
    for tur in (1, 2):
        bekleyen = [s for s in hedef if s not in bitti]
        if not bekleyen:
            break
        cevaplar = batch_calistir(client, [istek(s, hedef[s][2], geri.get(s)) for s in bekleyen])
        for s in bekleyen:
            f, fm, body = hedef[s]
            c = cevaplar.get(s)
            try:
                yeni, op_sorun = uygula(body, cozumle(c))
                sorun = denetle(body, yeni, op_sorun)
            except Exception as e:  # noqa: BLE001
                sorun, yeni = [f"JSON çözümlenemedi ({e})"], None
            if sorun:
                geri[s] = {"cevap": c or "{}", "sorun": sorun}
                log(f"[tur {tur}] ✗ {s}: {'; '.join(sorun)[:300]}")
            else:
                bitti[s] = yeni
                log(f"[tur {tur}] ✓ {s}")
    degisen = []
    for s, yeni in bitti.items():
        f, fm, _ = hedef[s]
        if not a.dry_run:
            f.write_text(bd.duzenle_md(fm + yeni)[0], encoding="utf-8")
        degisen.append(s)
    kalan = [s for s in hedef if s not in bitti]
    log(f"\nGüncellenen: {len(degisen)} · Kalan: {len(kalan)} {kalan}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as g:
            g.write(f"degisen={len(degisen) if not a.dry_run else 0}\n")


if __name__ == "__main__":
    main()
