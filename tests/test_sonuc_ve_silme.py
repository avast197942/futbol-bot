"""Pazar bazlı sonuç tutarlılığı (sabah sonuç raporu) ve 24/72 saatlik mesaj silme. Ağ kullanmaz, Telegram'a göndermez."""
import os, sys, json, time, tempfile
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
os.environ["FUTBOL_HOME"] = TMP
import futbol_hedef as H
import futbol_sonuc as S

hata = []
def kontrol(ad, k):
    print(("OK   " if k else "HATA ") + ad)
    if not k:
        hata.append(ad)

CHAT = -1001234567890
KONU = {"GUNLUK": 2, "IY05": 6, "IYKORNER": 13, "IYMS": 17, "MS": 20, "KG": 23, "CANLI": 26, "SONUC": 29, "SS": 31, "UYE": 34, "IY15": 40, "MS25": 42}
os.makedirs(os.path.dirname(H.MAP), exist_ok=True)
json.dump({"forum": {"chat": CHAT, "konu": KONU}, "forum_sabit": {"IY05": 7, "GUNLUK": 3}}, open(H.MAP, "w"))

FT = lambda hh, ha, fh, fa: dict(durum="FT", hh=hh, ha=ha, fh=fh, fa=fa)
G = dict(tur="gunluk", gunler=["2026-12-18"], maclar={
    "a": dict(tarih="2026-12-18", saat="20:00", lig="x", ev="A", dep="B", gunluk=True, yon="ÜST", ms_oneri="1", msu_oneri="1.5 ÜST",
              kg_oneri="KG VAR", combo="1/1", combo_top3=[["1/1", .3], ["X/1", .2], ["1/X", .1]], kor_iy_oneri="3.5 ÜST", sonuc=FT(1, 0, 2, 1)),
    "b": dict(tarih="2026-12-18", saat="21:00", lig="x", ev="C", dep="D", gunluk=True, yon="ALT", ms_oneri="X", msu_oneri="2.5 ALT",
              kg_oneri="KG YOK", combo="X/X", combo_top3=[["X/X", .3], ["X/1", .2], ["1/X", .1]], sonuc=FT(0, 1, 0, 1)),
    "c": dict(tarih="2026-12-18", saat="22:00", lig="x", ev="E", dep="F", gunluk=True, yon="ÜST", kg_oneri="KG VAR", sonuc=None),
})

# --- İY 0.5
m = S.pazar_sonuc_mesaji(G, "G", "IY05")
kontrol("IY05: tutan 1 (A-B ÜST, İY 1-0)", "A - B — İY 0,5 ÜST (gerçek İY 1-0)" in m)
kontrol("IY05: ALT tutmadı (C-D İY 0-1)", "❌ Tutmayan (1)" in m and "C - D — İY 0,5 ALT" in m)
kontrol("IY05: tutarlılık 1/2 (%50)", "📈 Tutarlılık: 1/2 (%50), 1 sonuç yok" in m)
# --- KG
m = S.pazar_sonuc_mesaji(G, "G", "KG")
kontrol("KG: VAR tuttu, YOK tuttu (MS 0-1) -> 2/2", "📈 Tutarlılık: 2/2 (%100)" in m and "A - B — KG VAR" in m and "C - D — KG YOK" in m)
kontrol("KG: sonuçsuz maç listede, orana girmez", "⚪ Sonuç yok (1)" in m and "E - F" in m)
# --- MS
m = S.pazar_sonuc_mesaji(G, "G", "MS")
kontrol("MS: 1/X/2 + gol çizgisi 3/4 (%75)", "📈 Tutarlılık: 3/4 (%75)" in m)
kontrol("MS: alt kırılım", "MS 1/X/2: 1/2" in m and "MS gol çizgisi: 2/2" in m)
# --- İY/MS
m = S.pazar_sonuc_mesaji(G, "G", "IYMS")
kontrol("IYMS: ilk 3 içinde -> 1/2 (C-D gerçek 2/2)", "📈 Tutarlılık: 1/2 (%50)" in m)
kontrol("IYMS: 1. seçim 1/2", "1. seçim (en olası İY/MS) tutarlılığı: 1/2 (%50)" in m)

# --- hafta sonu partisi: yalnız pazar konularına giden maçlar; KG saklanmaz
W = dict(tur="hafta", liste_boyu=dict(iy05=2, istenen=1, sonuc=3), maclar={
    "a": dict(tarih="2026-12-19", saat="20:00", lig="x", ev="A", dep="B", sira=1, iy05_genel=True, p=0.7, combo="1/1",
              ms_dagilim={"1": .5, "X": .3, "2": .2}, sonuc=FT(1, 0, 2, 0)),
    "b": dict(tarih="2026-12-19", saat="21:00", lig="x", ev="C", dep="D", sira=2, p=0.3, combo="X/2",
              ms_dagilim={"1": .2, "X": .3, "2": .5}, sonuc=FT(0, 0, 0, 1)),
    "c": dict(tarih="2026-12-19", saat="21:00", lig="x", ev="E", dep="F", sira=9, p=0.8, combo="1/1", sonuc=FT(0, 0, 0, 0)),
})
m = S.pazar_sonuc_mesaji(W, "H", "IY05")
kontrol("hafta sonu IY05: listedeki 2 maç, liste dışı E-F yok", "2/2 (%100)" in m and "E - F" not in m and "İY 0,5 ALT" in m)
kontrol("hafta sonu MS: ms_dagilim en olası sonuç", "2/2 (%100)" in S.pazar_sonuc_mesaji(W, "H", "MS"))
kontrol("hafta sonu IYMS: 1. seçim", "2/2 (%100)" in S.pazar_sonuc_mesaji(W, "H", "IYMS"))
kontrol("hafta sonu KG: saklanmadığı için atlanır", S.pazar_sonuc_mesaji(W, "H", "KG") is None)

# --- boş pazar atlanır
B = dict(tur="gunluk", maclar={"c": dict(G["maclar"]["c"], sonuc=None)})
kontrol("sonucu bilinen tahmin yoksa mesaj yok", all(S.pazar_sonuc_mesaji(B, "G", ad) is None for ad in S.PAZAR_SONUC_SIRA))

# --- gönderim: sıra, boş atlama, hata yalıtımı, calistir entegrasyonu
giden = []
def fake(parts, dry=False, hedef="GUNLUK"):
    if hedef == "MS":
        raise RuntimeError("ağ")
    giden.append(hedef); return True
kontrol("gönderim sırası IY05 ilk, MS hatası diğerlerini durdurmaz", S.pazar_sonuc_gonder(G, "G", fake) == ["IY05", "IYMS", "KG"] and giden == ["IY05", "IYMS", "KG"])
kontrol("IYKORNER sonuç almaz", "IYKORNER" not in S.PAZAR_SONUC_SIRA)

os.environ["FUTBOL_STATE_FILE"] = os.path.join(TMP, "tahminler.json")
import copy
GG = copy.deepcopy(G)
for _r in GG["maclar"].values():
    _r["tarih"] = "2026-12-15"
json.dump({"batches": {"G2026-12-15": dict(GG, gonderildi="x", raporlandi=None)}}, open(S.state_path(), "w"))
S.guncelle = lambda st, now, **k: 0
S.F.RAPOR = os.path.join(TMP, "rapor")
giden.clear()
def fake2(parts, dry=False, hedef="GUNLUK"):
    if hedef == "KG":
        raise RuntimeError("ağ")
    giden.append(hedef); return True
S.calistir("gunluk", fake2)
st = json.load(open(S.state_path()))
kontrol("calistir: GUNLUK, SONUC sonra pazar konuları", giden == ["GUNLUK", "SONUC", "IY05", "IYMS", "MS"])
kontrol("calistir: pazar hatası raporlandı işaretini bozmaz", bool(st["batches"]["G2026-12-15"].get("raporlandi")))

# --- silme: 24 / 72 saat
H_ = 3600
now = time.time()
def yaz(kayitlar):
    os.makedirs(os.path.dirname(H.GUNLUK_LOG), exist_ok=True)
    open(H.GUNLUK_LOG, "w").write("".join(json.dumps(k) + "\n" for k in kayitlar))
def oku():
    return [json.loads(x) for x in open(H.GUNLUK_LOG).read().splitlines() if x.strip()]
silinen_istek = []
yanit = {}
def fake_api(tok, yontem, **kw):
    silinen_istek.append(kw["message_id"]); return yanit.get(kw["message_id"], {"ok": True})
H._api = fake_api
kontrol("süreler: GUNLUK 24s, diğerleri 72s, eski kayıt 72s", H.temiz_suresi("GUNLUK") == 24 * H_ and
        all(H.temiz_suresi(a) == 72 * H_ for a in ("IY05", "IYKORNER", "IYMS", "MS", "KG", "CANLI", "SONUC", "SS", "IY15", "MS25")) and H.temiz_suresi(None) == 72 * H_)
H.mesaj_kaydet("IY15", CHAT, 500)
kontrol("mesaj_kaydet konu adını yazar", oku()[-1].get("ad") == "IY15")
yaz([
    {"chat": CHAT, "mid": 101, "ts": now - 25 * H_, "ad": "GUNLUK"},      # silinir
    {"chat": CHAT, "mid": 102, "ts": now - 23 * H_, "ad": "GUNLUK"},      # kalır
    {"chat": CHAT, "mid": 103, "ts": now - 25 * H_, "ad": "KG"},          # kalır (72s)
    {"chat": CHAT, "mid": 104, "ts": now - 73 * H_, "ad": "KG"},          # silinir
    {"chat": CHAT, "mid": 105, "ts": now - 71 * H_, "ad": "CANLI"},       # kalır
    {"chat": CHAT, "mid": 106, "ts": now - 80 * H_, "ad": "IY15"},        # silinir
    {"chat": CHAT, "mid": 107, "ts": now - 80 * H_, "ad": "MS25"},        # silinir
    {"chat": CHAT, "mid": 108, "ts": now - 80 * H_, "ad": "SONUC"},       # silinir
    {"chat": CHAT, "mid": 7, "ts": now - 200 * H_, "ad": "IY05"},         # sabit uyarı: korunur
    {"chat": CHAT, "mid": 109, "ts": now - 73 * H_},                      # eski kayıt, konusu bilinmez: 72s -> silinir
    {"chat": CHAT, "mid": 110, "ts": now - 30 * H_},                      # eski kayıt (30 saat): kalır
    {"chat": CHAT, "mid": 111, "ts": now - 90 * H_, "ad": "SS"},          # zaten silinmiş
    {"chat": CHAT, "mid": 112, "ts": now - 90 * H_, "ad": "IYMS"},        # silinemez
    {"chat": CHAT, "mid": 113, "ts": now - 90 * H_, "ad": "MS"},          # ağ hatası: kalır
])
yanit[111] = {"ok": False, "error_code": 400, "description": "Bad Request: message to delete not found"}
yanit[112] = {"ok": False, "error_code": 400, "description": "Bad Request: message can't be deleted"}
yanit[113] = {"ok": False, "error_code": 0, "description": "URLError"}
n = H.temizle("tok", log=lambda *a: None, simdi=now)
k = {x["mid"] for x in oku()}
kontrol("GUNLUK 25 saatlik silinir, 23 saatlik kalır", 101 in silinen_istek and 102 not in silinen_istek and 102 in k and 101 not in k)
kontrol("diğer konu 25 saatlik kalır, 73 saatlik silinir", 103 not in silinen_istek and 103 in k and 104 in silinen_istek)
kontrol("canlı konular 72 saat", 105 in k and 106 in silinen_istek and 107 in silinen_istek and 108 in silinen_istek)
kontrol("sabit uyarı silinmez", 7 not in silinen_istek)
kontrol("konusu bilinmeyen eski kayıt 72 saatte silinir", 109 in silinen_istek and 110 in k)
kontrol("zaten silinmiş / silinemez kayıt izlemeden çıkar", 111 not in k and 112 not in k)
kontrol("ağ hatasında kayıt kalır, sonra yeniden denenir", 113 in k)
kontrol("UYE hiç izlenmez", not H.mesaj_kaydet("UYE", CHAT, 999) and 999 not in {x["mid"] for x in oku()})

print("\nSONUÇ:", "TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA")
sys.exit(1 if hata else 0)
