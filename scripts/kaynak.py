#!/usr/bin/env python3
"""
Yanar Şömine — kaynak ataması ortak modülü (yanarsomine.com.tr + sominerehberi.com).

KAYNAKLAR: elle doğrulanmış kaynak kütüphanesi (2026-12-30; her URL açıldı, "dayanak" metni kaynağın kendisinden).
Model link YAZAMAZ; yalnız bu listeden kimlik seçer. Seçim ayrıca anahtar kelime korumasından geçer:
yazıda kaynağın konusu geçmiyorsa o kaynak eklenmez. Uygun kaynak yoksa yazıya hiç kaynak eklenmez.

Görünen blok: <div class="yss-kaynaklar"><h2>Kaynaklar</h2><ul><li data-yayinci=…><a href=…>Ad</a> — Yayıncı, yıl</li>…
claude-bridge (v1.42.0+) bu bloğu okuyup BlogPosting şemasına "citation" ekler.
Kopyalar: destek-talebi repo scripts/kaynak.py (asıl) + somine-rehberi repo scripts/kaynak.py (aynı kütüphane; değişince ikisini birlikte güncelle).
"""
import html
import re

KAYNAKLAR = {
    "yangin-yonetmeligi": {
        "ad": "Binaların Yangından Korunması Hakkında Yönetmelik (Madde 58: sobalar ve bacalar)",
        "yayinci": "Mevzuat Bilgi Sistemi",
        "yil": "2007, güncel metin",
        "url": "https://www.mevzuat.gov.tr/mevzuatmetin/21.5.200712937.htm",
        "anahtar": r"baca",
        "dayanak": "Madde 58: baca tesisatı ilgili Türk Standartlarına uygun olmalıdır; soba ve şofben boruları kazan "
                   "bacalarına bağlanamaz; baca çekişinin azalmaması için bacalar mümkünse komşu yüksek binalardan en az "
                   "6 m uzakta yapılmalı ve bina mahyasının en az 0,8 m üzerine çıkarılmalıdır; sıvı ve katı yakıtlı "
                   "kazan bacaları yılda en az iki defa yetkili kişilere temizletilmelidir; baca temizliğinden bina "
                   "sahibi ve yöneticisi sorumludur.",
    },
    "olduren-bacalar": {
        "ad": "Öldüren Bacalar ve Çözümleri",
        "yayinci": "T.C. Çevre ve Şehircilik Bakanlığı",
        "yil": "2017",
        "url": "https://webdosya.csb.gov.tr/db/karabuk/editordosya/file/OldurenBacalar.pdf",
        "anahtar": r"baca|soba",
        "dayanak": "Bakanlık rehberi: pencere veya duvar delinerek yapılan yanlış baca uygulamaları, baca başlığının "
                   "önemi, yüksek engellerin ve rüzgârın bacaya etkisi, lodoslu ve inversiyonlu havalarda bacalar, "
                   "bacaları temizlemenin önemi ve baca temizleme esasları.",
    },
    "kati-yakit-yonetmeligi": {
        "ad": "Katı Yakıtların Kontrolü Yönetmeliği",
        "yayinci": "Resmî Gazete (sayı 33372)",
        "yil": "16 Eylül 2026",
        "url": "https://www.resmigazete.gov.tr/eskiler/2026/09/20260916-1.htm",
        "anahtar": r"kömür|pelet|briket|katı yakıt",
        "dayanak": "Amacı hava kalitesinin korunması için ithal ve yerli katı yakıtların kontrolüdür; biyoyakıt "
                   "peleti/briketi torbalı olarak ve Satış İzin Belgesi alınarak piyasaya arz edilir.",
    },
    "gaz-yakan-cihazlar": {
        "ad": "Gaz Yakan Cihazlara Dair Yönetmelik (2016/426/AB)",
        "yayinci": "Resmî Gazete",
        "yil": "5 Mayıs 2018",
        "url": "https://resmigazete.gov.tr/eskiler/2018/05/20180505-1.htm",
        "anahtar": r"doğalgaz|doğal gaz|gazlı",
        "dayanak": "Amacı, gaz yakan cihazların normal kullanımda insanların, evcil hayvanların ve eşyaların "
                   "güvenliğini tehlikeye atmayacak şekilde piyasaya arz edilmesini sağlamaktır.",
    },
    "alcak-gerilim": {
        "ad": "Belirli Gerilim Sınırları İçin Tasarlanan Elektrikli Ekipman ile İlgili Yönetmelik (2014/35/AB)",
        "yayinci": "Mevzuat Bilgi Sistemi",
        "yil": "2016",
        "url": "https://www.mevzuat.gov.tr/MevzuatMetin/yonetmelik/7.5.22898.htm",
        "anahtar": r"elektrikli",
        "dayanak": "Elektrikli ekipmanın insan, evcil hayvan ve mal güvenliğini koruyacak gereklilikleri düzenler; "
                   "elektrikli şömineler bu tür ekipmanlardandır.",
    },
    "en-16647": {
        "ad": "EN 16647: Sıvı yakıtlı (alkol bazlı) dekoratif şömineler standardı",
        "yayinci": "BSI",
        "yil": "2015",
        "url": "https://knowledge.bsigroup.com/products/fireplaces-for-liquid-fuels-decorative-appliances-producing-a-flame-using-alcohol-based-or-gelatinous-fuel-use-in-private-households/standard",
        "anahtar": r"etanol|bioetanol|biyoetanol|alkol",
        "dayanak": "Konutlarda kullanılan, alkol bazlı ya da jel yakıtla alev üreten dekoratif şöminelerin yapım ve "
                   "çalışma koşullarını, testlerini ve etiketlemesini tanımlayan Avrupa standardı.",
    },
    "co-bilgi-notu": {
        "ad": "Soru ve Yanıtlarla Karbonmonoksit Zehirlenmeleri",
        "yayinci": "Hacettepe Üniversitesi Tıp Fakültesi Halk Sağlığı Anabilim Dalı",
        "yil": "2026",
        "url": "https://halksagligi.hacettepe.edu.tr/duyurular/halkayonelik/cobilginotu2026.pdf",
        "anahtar": r"karbonmonoksit|karbon monoksit|zehirlen|baca|havalandırma",
        "dayanak": "Karbonmonoksit renksiz, kokusuz zehirli bir gazdır; odun, kömür, doğalgaz gibi yakıtların tam "
                   "yanmamasıyla oluşur; tıkanmış veya yanlış tasarlanmış bacalar ve kapalı ortamda şömine ya da "
                   "sobada kömür veya odun yakılması riski artırır.",
    },
    "epa-burn-wise": {
        "ad": "Best Wood-Burning Practices (Burn Wise)",
        "yayinci": "ABD Çevre Koruma Ajansı (EPA)",
        "yil": "arşiv",
        "url": "https://www.epa.gov/burnwise/best-wood-burning-practices",
        "anahtar": r"odun",
        "dayanak": "Yalnız kuru, yarılmış ve iyi kurutulmuş odun yakılmalı; odun en az altı ay kurutulmalı, dışarıda, "
                   "yerden yüksekte ve yalnız üstü örtülerek saklanmalı; odun nem oranı yüzde 20'nin altındayken en "
                   "iyi yanar, yakmadan önce nem ölçerle kontrol edilmeli; iyi kurumuş odun daha koyu, daha hafiftir "
                   "ve birbirine vurulduğunda boş ses verir.",
    },
}

# Siteye özel kendi veri kaynakları (iç kaynak)
KENDI = {
    "wp": {
        "yz-raporu": {
            "ad": "Yapay Zekâ Şömine Soruları Raporu 2026",
            "yayinci": "Yanar Şömine",
            "yil": "2026",
            "url": "https://www.yanarsomine.com.tr/yapay-zeka-somine-sorulari-raporu-2026/",
            "anahtar": r"yapay zek",
            "dayanak": "200 Türkçe şömine sorusunun 5 yapay zekâ platformundaki 1.000 yanıtının (30 Kasım 2026) incelendiği özgün araştırma.",
        },
    },
    "sr": {
        "yz-raporu": {
            "ad": "Yapay Zekâya Şömine Sorarken Dikkat Edilecekler (araştırma)",
            "yayinci": "Şömine Rehberi",
            "yil": "2026",
            "url": "https://sominerehberi.com/yazi/yapay-zekaya-somine-sorarken-dikkat-edilecekler",
            "anahtar": r"yapay zek",
            "dayanak": "200 Türkçe şömine sorusunun 5 yapay zekâ platformundaki 1.000 yanıtının incelendiği özgün araştırma.",
        },
        "il81": {
            "ad": "81 İl Şömine ve Isınma Kuralları 2026–2027",
            "yayinci": "Şömine Rehberi",
            "yil": "2026",
            "url": "https://sominerehberi.com/yazi/81-il-somine-isinma-kurallari-2026-2027",
            "anahtar": r"mahalli çevre|valilik|il çevre|yasak|kömür",
            "dayanak": "İllerin mahalli çevre kurulu kararlarından derlenen ısınma ve katı yakıt kuralları tablosu.",
        },
    },
}

KAYNAK_MIN, KAYNAK_MAX = 1, 4


def kutuphane(site):
    k = dict(KAYNAKLAR)
    k.update(KENDI.get(site, {}))
    return k


def liste_metni(site):
    """Modele verilen kütüphane: kimlik, ad, yayıncı, neyi desteklediği."""
    return "\n".join(f"- {kid}: {v['ad']} ({v['yayinci']}). Dayanak: {v['dayanak']}"
                     for kid, v in kutuphane(site).items())


def kural(site):
    return f"""KAYNAK KÜTÜPHANESİ (yalnız bunlardan seçilir, başka kaynak ya da link YAZILMAZ):
{liste_metni(site)}

Kurallar:
- Her kaynak, yazının ana konusunu ya da yazıda bir bölüm boyunca anlatılan bir konuyu DOĞRUDAN desteklemeli;
  yazıda tek cümlede geçen yan konu (ör. hamam yazısında ısıtma seçeneklerinin adı) için kaynak seçme. En fazla {KAYNAK_MAX} kaynak.
- Yazının kendisi bir kaynak/araştırma ise onu kendine kaynak gösterme.
- Yazıda o konu yoksa o kaynağı seçme. Hiçbiri uymuyorsa YOK yaz; zorla kaynak ekleme.
- Yanıt yalnız kimliklerden oluşur, her satıra bir kimlik (ör. yangin-yonetmeligi)."""


def var_mi(icerik):
    """Kaynaklar bölümü zaten var mı (bizim blok ya da elle yazılmış "Kaynaklar/Referanslar" başlığı)."""
    i = icerik or ""
    return "yss-kaynaklar" in i or bool(re.search(r"<h[23][^>]*>\s*(Kaynaklar|Kaynakça|Referanslar)\b", i, re.I))


def duz(icerik):
    s = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", icerik or "")
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)))


def ayristir(metin, site):
    """Model yanıtından geçerli kimlikleri sırayla çıkarır (bilinmeyenleri atar)."""
    lib = kutuphane(site)
    out = []
    for kid in re.findall(r"[a-z0-9][a-z0-9-]+", (metin or "").lower()):
        if kid in lib and kid not in out:
            out.append(kid)
    return out


def sec(kimlikler, yazi_metni, site, kendi_url=""):
    """Anahtar kelime korumasından geçenler (en fazla KAYNAK_MAX) + elenenler. Yazı kendini kaynak gösteremez."""
    lib = kutuphane(site)
    t = (yazi_metni or "").lower()
    kendi = (kendi_url or "").rstrip("/").split("/")[-1]
    gecen, elenen = [], []
    for kid in kimlikler:
        ayni = kendi and lib[kid]["url"].rstrip("/").split("/")[-1] == kendi
        (gecen if re.search(lib[kid]["anahtar"], t) and not ayni else elenen).append(kid)
    return gecen[:KAYNAK_MAX], elenen


def blok_html(kimlikler, site="wp"):
    lib = kutuphane(site)
    e = lambda s: html.escape(s, quote=True)
    li = "\n".join(
        f'<li data-yayinci="{e(lib[k]["yayinci"])}"><a href="{e(lib[k]["url"])}" target="_blank" rel="noopener">'
        f'{e(lib[k]["ad"])}</a> — {e(lib[k]["yayinci"])}, {e(lib[k]["yil"])}</li>' for k in kimlikler)
    return f'<div class="yss-kaynaklar">\n<h2>Kaynaklar</h2>\n<ul>\n{li}\n</ul>\n</div>'


_CTA = re.compile(r'<div[^>]*>\s*<a [^>]*>\s*Ücretsiz Keşif İste\s*</a>\s*</div>')


def ekle(icerik, kimlikler, site="wp"):
    """Blok SSS bloğunun önüne; SSS yoksa CTA önüne; o da yoksa sona. Mevcut metne dokunmaz."""
    blok = blok_html(kimlikler, site)
    i = icerik.find('<div class="yss-faq-wrap"')
    if i < 0:
        m = _CTA.search(icerik)
        i = m.start() if m else -1
    if i < 0:
        return icerik.rstrip() + "\n\n" + blok + "\n"
    return icerik[:i] + blok + "\n\n" + icerik[i:]


def sr_kayitlari(kimlikler):
    """sominerehberi frontmatter 'sources' kaydı."""
    lib = kutuphane("sr")
    return [{"title": lib[k]["ad"], "url": lib[k]["url"], "publisher": lib[k]["yayinci"], "year": lib[k]["yil"]}
            for k in kimlikler]
