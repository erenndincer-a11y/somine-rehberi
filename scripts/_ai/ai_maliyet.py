"""ai_maliyet — Claude çağrılarını firma bazında kaydeder ve (istenirse) Batch API'ye yönlendirir.

Script'lere dokunmadan çalışır: aynı klasördeki sitecustomize.py, PYTHONPATH bu klasörü gösterdiğinde
anthropic'in Messages.create metodunu sarar.

Ortam değişkenleri:
  AI_FIRMA            Maliyetin yazılacağı marka (ör. "Rhen"). Yoksa hiçbir şey yapılmaz.
  AI_IS               İş / seri adı (ör. workflow adı). Varsayılan: çalışan script'in klasörü.
  CLAUDE_BATCH=1      Akışsız create çağrıları Message Batches API ile gönderilir (%50 ucuz).
                      Bir istek AI_BATCH_BEKLE_DK (varsayılan 30) dakikada bitmezse iptal edilir, normal
                      çağrıya düşülür ve o süreçte batch kapatılır — yayın hiç durmaz.
  INTERNAL_API_SECRET app.visibiy.com/api/internal/ai-maliyet için. Yoksa kayıt yalnız ekrana yazılır.
  AI_MALIYET_YEREL=1  (bilgisayarda) AI_FIRMA yoksa firma script'in yolundan tahmin edilir (YOL_FIRMA).
"""
import atexit
import json
import os
import sys
import time
import urllib.request

# USD / 1M token (giriş, çıkış). Önbellek okuma 0,1×, yazma 1,25× giriş; batch tümü 0,5×.
FIYAT = {
    "claude-opus-5-5": (5.0, 25.0), "claude-opus-5": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0), "claude-sonnet-5": (3.0, 15.0), "claude-sonnet-4-6": (3.0, 15.0),
    "claude-haiku-5-5": (1.0, 5.0), "claude-haiku-4-5": (1.0, 5.0),
}
URL = os.environ.get("AI_MALIYET_URL", "https://app.visibiy.com/api/internal/ai-maliyet")

# Yerel çalıştırmalarda script yolundaki anahtar kelime → firma (ilk eşleşen)
YOL_FIRMA = [
    ("purevits", "Purevits"), ("takviye-edici", "Purevits"), ("ozelbeslenme", "Purevits"),
    ("eosgb", "e-OSGB"), ("e-osgb", "e-OSGB"), ("osgbrehber", "e-OSGB"),
    ("goldes", "Goldes"), ("altin-taki", "Goldes"), ("altintaki", "Goldes"),
    ("eyyo", "Eyyo"), ("elbise-davet", "Eyyo"), ("elbisedavet", "Eyyo"),
    ("mmetalic", "MMETALIC"), ("erkek-giyim", "MMETALIC"), ("erkekgiyim", "MMETALIC"),
    ("vitogon", "Vitogon"), ("gummy", "Vitogon"),
    ("vivaq", "Vivaq"), ("kadin-canta", "Vivaq"),
    ("rhen", "Rhen"), ("kadin-giyim", "Rhen"),
    ("yanar", "Yanar Şömine"), ("somine", "Yanar Şömine"),
    ("nisantasi", "Nişantaşı Shoes"), ("kadin-ayakkabi", "Nişantaşı Shoes"),
    ("creavit", "Creavit"), ("erdener", "Erdener Şuvak"), ("zhesap", "Z Hesap"), ("z-hesap", "Z Hesap"),
    ("visibiy", "visibiy"), ("aivisibili", "visibiy"), ("yapay-zeka-gorunur", "visibiy"), ("yapayzekagorunur", "visibiy"),
]


def firma_bul():
    f = os.environ.get("AI_FIRMA", "").strip()
    if f or os.environ.get("AI_MALIYET_YEREL") != "1":
        return f
    yol = (os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else os.getcwd()).lower()
    yol = yol.replace("ş", "s").replace("ı", "i").replace("ö", "o").replace("ü", "u").replace("ç", "c").replace("ğ", "g")
    for anahtar, firma in YOL_FIRMA:
        if anahtar in yol:
            return firma
    return "(eşleşmeyen yerel iş)"


_FIRMA = ""
_kayitlar = []
_batch_acik = os.environ.get("CLAUDE_BATCH") == "1"
_kuruldu = False


def _fiyat(model):
    for k, v in FIYAT.items():
        if model.startswith(k):
            return v
    return (3.0, 15.0)


def _maliyet(model, u, batch):
    gi, ci = _fiyat(model)
    inp = getattr(u, "input_tokens", 0) or 0
    out = getattr(u, "output_tokens", 0) or 0
    cr = getattr(u, "cache_read_input_tokens", 0) or 0
    cw = getattr(u, "cache_creation_input_tokens", 0) or 0
    usd = (inp * gi + cr * gi * 0.1 + cw * gi * 1.25 + out * ci) / 1_000_000
    return (usd * 0.5 if batch else usd), inp + cr + cw, out


def _kaydet(msg, batch):
    try:
        model = getattr(msg, "model", "") or ""
        usd, tin, tout = _maliyet(model, msg.usage, batch)
        _kayitlar.append({"model": model + (":batch" if batch else ""), "tokens_in": tin, "tokens_out": tout, "cost_usd": round(usd, 6)})
    except Exception:
        pass


def _batch_ile(self, orijinal, kwargs):
    """Tek isteklik batch gönderir, sonucu bekler; olmazsa None döner (çağıran normal create'e düşer)."""
    global _batch_acik
    params = {k: v for k, v in kwargs.items() if k not in ("timeout", "extra_headers", "extra_query", "extra_body")}
    try:
        client = self._client
        b = client.messages.batches.create(requests=[{"custom_id": "tek", "params": params}])
        bitis = time.time() + float(os.environ.get("AI_BATCH_BEKLE_DK", "30")) * 60
        bekle = 5
        while True:
            durum = client.messages.batches.retrieve(b.id)
            if durum.processing_status == "ended":
                break
            if time.time() > bitis:
                client.messages.batches.cancel(b.id)
                print("[ai_maliyet] batch süresi aştı, normal çağrıya geçiliyor", file=sys.stderr, flush=True)
                _batch_acik = False
                return None
            time.sleep(bekle)
            bekle = min(bekle * 2, 30)
        for r in client.messages.batches.results(b.id):
            if r.result.type == "succeeded":
                return r.result.message
            print(f"[ai_maliyet] batch sonucu {r.result.type}, normal çağrıya geçiliyor", file=sys.stderr, flush=True)
    except Exception as e:  # batch başarısızsa üretim durmasın
        print(f"[ai_maliyet] batch hatası ({e.__class__.__name__}: {e}), normal çağrı", file=sys.stderr, flush=True)
        _batch_acik = False
    return None


def _gonder():
    if not _kayitlar:
        return
    firma = _FIRMA
    is_ = os.environ.get("AI_IS") or os.path.basename(os.path.dirname(os.path.abspath(sys.argv[0] or "."))) or "icerik"
    toplam = sum(k["cost_usd"] for k in _kayitlar)
    print(f"[ai_maliyet] {firma} / {is_}: {len(_kayitlar)} çağrı, ≈ ${toplam:.4f}", file=sys.stderr, flush=True)
    secret = os.environ.get("INTERNAL_API_SECRET", "")
    if not secret or "SENSITIVE" in secret:  # bilgisayarda: ~/.local/share/ai-maliyet/.secret (chmod 600)
        try:
            secret = open(os.path.expanduser("~/.local/share/ai-maliyet/.secret")).read().strip()
        except OSError:
            secret = ""
    if not secret or "SENSITIVE" in secret:
        return
    # Aynı model için satırları birleştir (kayıt sayısını düşük tut)
    birlesik = {}
    for k in _kayitlar:
        b = birlesik.setdefault(k["model"], {"model": k["model"], "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0})
        b["tokens_in"] += k["tokens_in"]; b["tokens_out"] += k["tokens_out"]; b["cost_usd"] += k["cost_usd"]
    body = json.dumps({"firma": firma, "is": is_, "kayitlar": list(birlesik.values())}).encode()
    req = urllib.request.Request(URL, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "x-internal-secret": secret,
                                          "User-Agent": "ai-maliyet/1"})
    try:
        urllib.request.urlopen(req, timeout=20).read()
    except Exception as e:
        print(f"[ai_maliyet] kayıt gönderilemedi: {e}", file=sys.stderr, flush=True)


def kur():
    global _kuruldu, _FIRMA
    if _kuruldu:
        return
    _FIRMA = firma_bul()
    if not _FIRMA:
        return
    try:
        from anthropic.resources.messages import Messages
    except Exception:
        return
    orijinal = Messages.create

    def create(self, *args, **kwargs):
        if _batch_acik and not args and not kwargs.get("stream"):
            msg = _batch_ile(self, orijinal, kwargs)
            if msg is not None:
                _kaydet(msg, True)
                return msg
        msg = orijinal(self, *args, **kwargs)
        if not kwargs.get("stream"):
            _kaydet(msg, False)
        return msg

    Messages.create = create
    # Akışlı çağrılar (messages.stream): son mesaj alındığında say
    try:
        from anthropic.lib.streaming._messages import MessageStream
        ic_final = MessageStream.get_final_message

        def final(self):
            m = ic_final(self)
            if not getattr(self, "_ai_sayildi", False):
                self._ai_sayildi = True
                _kaydet(m, False)
            return m
        MessageStream.get_final_message = final
    except Exception:
        pass
    atexit.register(_gonder)
    _kuruldu = True
