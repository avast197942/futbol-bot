"""Pazar bazlı sonuç tutarlılığı (sabah sonuç raporu). Ağ kullanmaz, Telegram'a göndermez."""
import os, sys, json, tempfile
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
              kg_oneri="KG VAR", combo="1/1", combo_top3=[["1/1", .3], ["X/1", .2], ["1/X", .1]], kor_iy_oneri="3.5 ÜST", sonuc=dict(FT(1, 0, 2, 1), iy_korner=5, iy_korner_par=[3, 2])),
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
kontrol("IYKORNER: tutan 1 (A-B 3.5 ÜST, gerçek İY korner 5)", "A - B — İY Korner 3.5 ÜST (gerçek İY korner 5 (3-2))" in (S.pazar_sonuc_mesaji(G, "G", "IYKORNER") or ""))
kontrol("gönderim sırası IY05 ilk, sonra IYKORNER; MS hatası diğerlerini durdurmaz", S.pazar_sonuc_gonder(G, "G", fake) == ["IY05", "IYKORNER", "IYMS", "KG"] and giden == ["IY05", "IYKORNER", "IYMS", "KG"])
kontrol("IYKORNER sırada (IY05 sonrası)", S.PAZAR_SONUC_SIRA[0] == "IY05" and "IYKORNER" in S.PAZAR_SONUC_SIRA)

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
kontrol("calistir: GUNLUK, SONUC sonra pazar konuları", giden == ["GUNLUK", "SONUC", "IY05", "IYKORNER", "IYMS", "MS"])
kontrol("calistir: pazar hatası raporlandı işaretini bozmaz", bool(st["batches"]["G2026-12-15"].get("raporlandi")))

print("\nSONUÇ:", "TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA")
sys.exit(1 if hata else 0)
