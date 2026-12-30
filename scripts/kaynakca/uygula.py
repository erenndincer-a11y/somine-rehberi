#!/usr/bin/env python3
"""
sominerehberi.com — "Kaynaklar" bölümü (kaynak ataması) olmayan yazılara frontmatter `sources` ekler (Batch API).

Kütüphane: scripts/kaynak.py (elle doğrulanmış; model link yazamaz, yalnız kimlik seçer; anahtar kelime koruması).
Sayfa (src/pages/yazi/[slug].astro) `sources`u SSS'nin önünde "Kaynaklar" listesi ve BlogPosting "citation" olarak basar.
Yazının gövdesine dokunulmaz. Uygun kaynağı olmayanlar kaynak-yok.json'a yazılır (günlük çalışmada tekrar sorulmaz).

Kullanım: python uygula.py [--dry-run] [--slug a,b] [--limit N]
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
POSTS = ROOT / "src" / "content" / "yazilar"
YOK_DOSYA = HERE / "kaynak-yok.json"
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")


def _load(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


ky = _load("kaynak", HERE.parent / "kaynak.py")


def log(*a):
    print(*a, flush=True)


SISTEM = f"""Sen sominerehberi.com'daki bir şömine yazısına "Kaynaklar" bölümü için kaynak seçen editörsün.
Yazıyı değiştirmezsin; yalnız aşağıdaki kütüphaneden yazının ele aldığı konuları destekleyen kaynakları seçersin.

{ky.kural("sr")}"""


def bolumle(text):
    _, fm, body = text.split("---", 2)
    return fm, body


def var_mi(fm, body):
    return bool(re.search(r"^sources:", fm, re.M)) or bool(re.search(r"^##\s*(Kaynaklar|Kaynakça|Referanslar)\b", body, re.M | re.I))


def fm_ekle(fm, kayitlar):
    satir = ["sources:"]
    for k in kayitlar:
        satir.append(f"  - title: {json.dumps(k['title'], ensure_ascii=False)}")
        for alan in ("url", "publisher", "year"):
            satir.append(f"    {alan}: {json.dumps(k[alan], ensure_ascii=False)}")
    return fm.rstrip("\n") + "\n" + "\n".join(satir) + "\n"


def istek(slug, metin, geri=None):
    msgs = [{"role": "user", "content": f"YAZI ({slug}):\n\n{metin}"}]
    if geri:
        msgs += [{"role": "assistant", "content": geri[0] or "-"},
                 {"role": "user", "content": "Kontrolden geçmedi: " + geri[1] + ". Yalnız kütüphanedeki kimliklerle yeniden ver ya da YOK yaz."}]
    return {"custom_id": slug[:64], "params": {"model": MODEL, "max_tokens": 200,
            "system": [{"type": "text", "text": SISTEM, "cache_control": {"type": "ephemeral"}}], "messages": msgs}}


def batch_calistir(client, istekler):
    b = client.messages.batches.create(requests=istekler)
    log(f"Batch {b.id}: {len(istekler)} istek")
    t0 = time.time()
    while client.messages.batches.retrieve(b.id).processing_status != "ended":
        if time.time() - t0 > 5 * 3600:
            sys.exit("Batch 5 saatte bitmedi")
        time.sleep(30)
    out = {}
    for r in client.messages.batches.results(b.id):
        out[r.custom_id] = (next((c.text for c in r.result.message.content if c.type == "text"), "")
                            if r.result.type == "succeeded" else None)
    log(f"Batch bitti ({int(time.time() - t0)} sn)")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--slug", default="")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    yok = set(json.loads(YOK_DOSYA.read_text())) if YOK_DOSYA.exists() else set()
    hedef = {}
    for f in sorted(POSTS.glob("*.md")):
        if a.slug and f.stem not in a.slug.split(","):
            continue
        if not a.slug and f.stem in yok:
            continue
        fm, body = bolumle(f.read_text(encoding="utf-8"))
        if re.search(r"^draft:\s*true", fm, re.M) or var_mi(fm, body):
            continue
        hedef[f.stem[:64]] = (f, fm, body)
    if a.limit:
        hedef = dict(list(hedef.items())[:a.limit])
    log(f"Hedef yazı: {len(hedef)} (kaynak-yok listesinde: {len(yok)})")
    if not hedef:
        return
    import anthropic
    client = anthropic.Anthropic()
    bitti, bos, geri = {}, [], {}
    for tur in (1, 2):
        bekleyen = [s for s in hedef if s not in bitti and s not in bos]
        if not bekleyen:
            break
        cev = batch_calistir(client, [istek(s, hedef[s][1] + "\n" + hedef[s][2], geri.get(s)) for s in bekleyen])
        for s in bekleyen:
            f, fm, body = hedef[s]
            yanit = cev.get(s) or ""
            ids = ky.ayristir(yanit, "sr")
            gecen, elenen = ky.sec(ids, fm + " " + body, "sr", f.stem)
            if not ids and "yok" in yanit.lower():
                bos.append(s)
                log(f"[tur {tur}] – {s}: uygun kaynak yok")
                continue
            if not gecen:
                geri[s] = (yanit, f"seçilen kaynakların konusu yazıda geçmiyor ({', '.join(elenen) or 'geçersiz yanıt'})")
                log(f"[tur {tur}] ✗ {s}: {geri[s][1]} · yanıt: {yanit[:120]!r}")
                if tur == 2:
                    bos.append(s)
                continue
            bitti[s] = gecen
            log(f"[tur {tur}] ✓ {s}: {', '.join(gecen)}" + (f" (elenen: {', '.join(elenen)})" if elenen else ""))
    for s, gecen in bitti.items():
        f, fm, body = hedef[s]
        if not a.dry_run:
            f.write_text("---" + fm_ekle(fm, ky.sr_kayitlari(gecen)) + "---" + body, encoding="utf-8")
    if not a.dry_run and bos:
        YOK_DOSYA.write_text(json.dumps(sorted(yok | set(bos)), ensure_ascii=False, indent=0) + "\n")
    sayac = {}
    for g in bitti.values():
        for k in g:
            sayac[k] = sayac.get(k, 0) + 1
    log(f"\nHazır: {len(bitti)} · uygun kaynak yok: {len(bos)} {bos}")
    log("Kaynak kullanımı: " + ", ".join(f"{k}={v}" for k, v in sorted(sayac.items(), key=lambda x: -x[1])))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as g:
            g.write(f"degisen={0 if a.dry_run else len(bitti)}\nyok={len(bos)}\n")


if __name__ == "__main__":
    main()
