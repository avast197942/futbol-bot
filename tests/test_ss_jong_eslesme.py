"""FB-9: SS eşleştirmede Jong / II / B takımları (Telegram'a göndermez; Maçkolik gün listesi sahte veriyle verilir)."""
import os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import futbol_ss as S
import futbol_canli as C

hata = []
def kontrol(ad, kosul):
    print(("OK   " if kosul else "HATA ") + ad); (None if kosul else hata.append(ad))

def satir(mid, ev, dep, ulke, lig, tarih="18/12/2026", futbol=1):
    r = [None] * 37
    r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7] = mid, 1, ev, 2, dep, 0, "", ""
    r[12], r[13], r[16], r[35] = 0, 0, "22:00", tarih
    lg = [None] * 12
    lg[1], lg[3], lg[5], lg[9], lg[11] = ulke, lig, "2026/2027", "", futbol
    r[36] = lg
    return r

LISTE = [
    satir(1, "PSV II", "FC Eindhoven", "Hollanda", "Eerste Divisie"),
    satir(2, "RKC Waalwijk", "Ajax II", "Hollanda", "Eerste Divisie"),
    satir(3, "Helmond Sport", "AZ Alkmaar II", "Hollanda", "Eerste Divisie"),
    satir(4, "VVV-Venlo", "Utrecht II", "Hollanda", "Eerste Divisie", "19/12/2026"),
    satir(5, "Calamocha", "Barcelona II", "İspanya", "2. Lig RFEF Grup 2", "20/12/2026"),
    satir(6, "Telstar", "Willem II", "Hollanda", "Eredivisie"),
    satir(7, "Benevento", "Pisa", "İtalya", "Serie B", "19/12/2026"),
    satir(8, "ADO Den Haag (K)", "PEC Zwolle (K)", "Hollanda", "Kadınlar Eredivisie"),
    satir(9, "Pisa U19", "Benevento U19", "İtalya", "Primavera"),
    satir(10, "Nice U19", "Monaco U19", "Fransa", "U19 Ulusal Şampiyona"),
    satir(11, "Efes", "Fenerbahçe", "Türkiye", "Basketbol Süper Ligi", futbol=0),
    satir(12, "Galatasaray Kadın", "Beşiktaş Kadın", "Türkiye", "Kadınlar Ligi"),
]
S.gun_listesi = lambda d: list(LISTE)

def bul(**kw):
    m, s = S.mac_ara(**kw)
    return (m["mkid"], round(s, 3)) if m else (None, round(s, 3))

# --- Jong / II / B eşleşmeleri (ev/dep ve metin modu)
for kw, bek, ad in [
    (dict(ev="Jong PSV Eindhoven", dep="FC Eindhoven"), 1, "Jong PSV Eindhoven - FC Eindhoven -> PSV II"),
    (dict(metin="Jong PSV Eindhoven FC Eindhoven"), 1, "metin 'Jong PSV Eindhoven FC Eindhoven' -> PSV II"),
    (dict(ev="FC Eindhoven", dep="Jong PSV Eindhoven"), 1, "ters sıra FC Eindhoven - Jong PSV Eindhoven -> PSV II"),
    (dict(ev="PSV II", dep="FC Eindhoven"), 1, "PSV II - FC Eindhoven -> PSV II"),
    (dict(metin="PSV II FC Eindhoven"), 1, "metin 'PSV II FC Eindhoven' -> PSV II"),
    (dict(ev="Jong Ajax", dep="RKC Waalwijk"), 2, "Jong Ajax -> Ajax II"),
    (dict(metin="Jong Ajax RKC Waalwijk"), 2, "metin Jong Ajax -> Ajax II"),
    (dict(ev="Helmond Sport", dep="Jong AZ"), 3, "Jong AZ -> AZ Alkmaar II"),
    (dict(ev="Helmond Sport", dep="Jong AZ Alkmaar"), 3, "Jong AZ Alkmaar -> AZ Alkmaar II"),
    (dict(metin="Jong AZ Alkmaar Helmond Sport"), 3, "metin Jong AZ -> AZ Alkmaar II"),
    (dict(ev="Jong FC Utrecht", dep="VVV-Venlo"), 4, "Jong FC Utrecht -> Utrecht II"),
    (dict(metin="Jong Utrecht VVV Venlo"), 4, "metin Jong Utrecht -> Utrecht II"),
    (dict(ev="Calamocha", dep="Barcelona B"), 5, "Barcelona B -> Barcelona II"),
    (dict(metin="Barcelona B Calamocha"), 5, "metin Barcelona B -> Barcelona II"),
    (dict(ev="Telstar", dep="Willem II"), 6, "Willem II (kulüp adı) -> Willem II"),
    (dict(metin="Willem II Telstar"), 6, "metin Willem II -> Willem II"),
    (dict(ev="Benevento", dep="Pisa"), 7, "Serie B maçı SS'te artık bulunur"),
]:
    mid, s = bul(**kw)
    kontrol(f"{ad} (skor {s})", mid == bek and s >= 0.72)

# --- A takım, rezerv takımla karışmaz
for kw, ad in [
    (dict(ev="PSV Eindhoven", dep="FC Eindhoven"), "PSV Eindhoven (A takım) PSV II ile eşleşmez"),
    (dict(metin="PSV Eindhoven FC Eindhoven"), "metin PSV Eindhoven (A takım) PSV II ile eşleşmez"),
    (dict(ev="Ajax", dep="RKC Waalwijk"), "Ajax (A takım) Ajax II ile eşleşmez"),
    (dict(metin="Ajax RKC Waalwijk"), "metin Ajax (A takım) Ajax II ile eşleşmez"),
    (dict(ev="Barcelona", dep="Calamocha"), "Barcelona (A takım) Barcelona II ile eşleşmez"),
]:
    mid, s = bul(**kw)
    kontrol(f"{ad} (sonuç {mid}, skor {s})", mid is None)
kontrol("ss_benzer: Jong PSV Eindhoven ~ PSV II yüksek", S.ss_benzer("Jong PSV Eindhoven", "PSV II") >= 0.9)
kontrol("ss_benzer: PSV Eindhoven ~ PSV II düşük", S.ss_benzer("PSV Eindhoven", "PSV II") < 0.5)
kontrol("ss_benzer: Barcelona B ~ Barcelona II", S.ss_benzer("Barcelona B", "Barcelona II") >= 0.9)

# --- hariç listesi: kadın / genç / futbol dışı hâlâ elenir, II / B elenmez
for t, bek in [
    ("PSV II FC Eindhoven Hollanda Eerste Divisie", False),
    ("VVV-Venlo Utrecht II Hollanda Eerste Divisie", False),
    ("Calamocha Barcelona B İspanya", False),
    ("Hoffenheim II Wehen Wiesbaden Almanya 3. Lig", False),
    ("Benevento Pisa İtalya Serie B", False),
    ("ADO Den Haag (K) PEC Zwolle (K) Hollanda", True),
    ("Galatasaray Kadın Beşiktaş Kadın", True),
    ("Arsenal Women Chelsea Women", True),
    ("Pisa U19 Benevento U19 İtalya Primavera", True),
    ("Al Ain U23 Sharjah U23", True),
    ("Efes Fenerbahçe Basketbol Süper Ligi", True),
    ("Hazırlık Maçı Galatasaray Ajax", True),
]:
    kontrol(f"SS_HARIC {t!r} -> {'elenir' if bek else 'elenmez'}", bool(S.SS_HARIC.search(t)) == bek)
for kw in [dict(ev="ADO Den Haag (K)", dep="PEC Zwolle (K)"), dict(ev="Pisa U19", dep="Benevento U19"),
           dict(metin="Pisa U19 Benevento U19"), dict(ev="Nice U19", dep="Monaco U19")]:
    mid, s = bul(**kw)
    kontrol(f"kadın/genç maç SS'te bulunmaz {kw} (sonuç {mid})", mid not in (8, 9, 10))

# --- canlı/günlük filtre değişmedi
kontrol("C.HARIC hâlâ II takımlarını eler (canlı/günlük değişmedi)", bool(C.HARIC.search("PSV II FC Eindhoven")))

print("\nSONUÇ: " + ("TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA: " + "; ".join(hata)))
sys.exit(1 if hata else 0)
