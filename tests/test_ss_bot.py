"""SS-25.11 regresyon birim testleri (Telegram'a hiçbir şey göndermez; ağ kullanmaz)."""
import io, json, os, sys, tempfile, contextlib, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import futbol_tgbot as T
import futbol_ss as S
import futbol_lib as F
hata = []
def kontrol(ad, kosul):
    print(("OK   " if kosul else "HATA ") + ad); (None if kosul else hata.append(ad))

# --- 1) dinleyici yetki + kuyruk (dry)
b = T.Bot("x", dry=True); b.me = {"id": 1, "username": "grokfutbolanalizbot"}
b.yetkili = (time.time(), {680205596})
T.STATE = os.path.join(tempfile.mkdtemp(), "st.json")          # günlük sayaç gerçek dosyayı bozmasın
def calis(upd):
    f = io.StringIO()
    with contextlib.redirect_stdout(f):
        b.isle(upd)
    return f.getvalue()
now = int(time.time())
dm_ok = {"update_id": 1, "message": {"message_id": 5, "date": now, "chat": {"id": 680205596, "type": "private"}, "from": {"id": 680205596}, "photo": [{"file_id": "F1"}]}}
o = calis(dm_ok); kontrol("DM yetkili fotoğraf -> SS kuyruğu (foto)", "SS KUYRUĞU" in o and '"tur": "foto"' in o)
dm_no = {"update_id": 2, "message": {"message_id": 6, "date": now, "chat": {"id": 111, "type": "private"}, "from": {"id": 111}, "text": "Atalanta Inter?"}}
o = calis(dm_no); kontrol("DM yetkisiz -> ret, kuyruk yok", "yalnızca yetkili" in o and "SS KUYRUĞU" not in o)
kn_foto = {"update_id": 3, "channel_post": {"message_id": 7, "date": now, "chat": {"id": T.KANAL, "type": "channel"}, "photo": [{"file_id": "F2"}]}}
o = calis(kn_foto); kontrol("Kanal fotoğraf -> SS kuyruğu", '"tur": "foto"' in o and '"kanal": true' in o)
kn_txt = {"update_id": 4, "channel_post": {"message_id": 8, "date": now, "chat": {"id": T.KANAL, "type": "channel"}, "text": "günaydın"}}
o = calis(kn_txt); kontrol("Kanal soru işaretsiz metin -> yok sayılır", o.strip() == "")
kn_q = {"update_id": 5, "channel_post": {"message_id": 9, "date": now, "chat": {"id": T.KANAL, "type": "channel"}, "text": "Atalanta Inter maçı ne olur?"}}
o = calis(kn_q); kontrol("Kanal soru -> SS kuyruğu (metin)", '"tur": "metin"' in o)
yab = {"update_id": 6, "channel_post": {"message_id": 1, "date": now, "chat": {"id": -100999, "type": "channel"}, "photo": [{"file_id": "F3"}]}}
o = calis(yab); kontrol("Başka kanal -> yok sayılır", o.strip() == "")
o = calis({"update_id": 7, "message": {"message_id": 10, "date": now, "chat": {"id": 680205596, "type": "private"}, "from": {"id": 680205596}, "text": "/karne"}})
kontrol("/karne -> SS kuyruğu (karne)", '"tur": "karne"' in o)

# --- 2) karne değerlendirme (geçici dosya)
S.KARNE = os.path.join(tempfile.mkdtemp(), "karne.json")
k = {"mkid": 4475152, "tarih": "2026-11-22", "saat": "22:45", "ulke": "İtalya", "lig": "Serie A", "ev": "Atalanta", "dep": "Inter",
     "iy": ["VAR (İY 0.5 ÜST)", 0.68, 0.68], "kg": ["KG YOK", 0.6, 0.4], "msu": ["1.5 ÜST", 0.77]}
S.karne_ekle(k, 1); S.karne_ekle(k, 1)
kr = S.karne_yukle()["tahmin"]["4475152"]
kontrol("karne: aynı maç tekrar sorulunca çift kayıt yok", kr["sorulma"] == 2)
d = S.degerlendir(kr, 1, 2, 4, 4)
kontrol("karne: İY 1-2 -> İY VAR tuttu; KG YOK tutmadı; 1.5 ÜST tuttu", d == {"iy": True, "kg": False, "msu": True})
S.karne_ekle(dict(k, mkid=1, pas=True), 1)
kontrol("karne: pas tahmini kaydedilmez", "1" not in S.karne_yukle()["tahmin"])

# --- 3) KG modeli (futbol_lib)
H = dict(nftw=20.0, nft=20, gff=30.0, gaf=20.0, kg=12.0); A = dict(nftw=20.0, nft=20, gff=22.0, gaf=26.0, kg=11.0)
p = dict(kg=0.52, fhg=1.5, fag=1.2)
kg = F.kg_hesap(H, A, p); et, po = F.kg_oneri(kg)
kontrol(f"KG modeli olasılık aralığı ({kg['p']}) ve öneri ({et})", 0.3 < kg["p"] < 0.8 and et in ("KG VAR", "KG YOK"))
kontrol("KG modeli lig verisi yoksa None", F.kg_hesap(H, A, dict(fhg=1.5, fag=1.2)) is None)

# --- 4) sezon adları
kontrol("sezon adları (Avrupa)", S.sezonlar("2026/2027")[:2] == ["2026/2027", "2025/2026"] and len(S.sezonlar("2026/2027")) == 5)
kontrol("sezon adları (takvim yılı)", S.sezonlar("2026") == ["2026", "2025", "2024", "2023", "2022"])
# --- 5) soru tipi (KG / MS / İY 0,5) tanıma (25.11)
for q, bek in [("Atalanta Inter KG var mı?", {"kg"}), ("Atalanta Inter KG var mi", {"kg"}), ("Karşılıklı gol olur mu Lecce Atalanta", {"kg"}),
               ("Atalanta Inter MS?", {"ms"}), ("Atalanta Inter 2,5 üst mü", {"ms"}), ("Atalanta Inter maç sonucu", {"1x2"}),
               ("İY 0,5 üst mü Atalanta Inter", {"iy"}), ("Atalanta Inter iy alt mı", {"iy"}), ("İ.Y 0.5 Ü", {"iy"}), ("ilk yarı gol olur mu", {"iy"}),
               ("Atalanta Inter KG ve MS", {"kg", "ms"}), ("Atalanta Inter ne olur?", None), ("günaydın", None), ("iyi akşamlar", None)]:
    kontrol(f"soru tipi: {q!r} -> {bek}", T.soru_tipi(q) == bek)
kontrol("soru_temizle takım adlarını bırakır", T.soru_temizle("Atalanta Inter KG var mı?") == "atalanta inter")
kn_kg = {"update_id": 8, "channel_post": {"message_id": 11, "date": now, "chat": {"id": T.KANAL, "type": "channel"}, "text": "Atalanta Inter KG var mı"}}
o = calis(kn_kg); kontrol("Kanal: soru işaretsiz 'KG var mı' -> SS kuyruğu", '"tur": "metin"' in o)
kn_iy = {"update_id": 9, "channel_post": {"message_id": 12, "date": now, "chat": {"id": T.KANAL, "type": "channel"}, "text": "Atalanta Inter İY 0,5 alt mı"}}
o = calis(kn_iy); kontrol("Kanal: soru işaretsiz 'İY 0,5 alt' -> SS kuyruğu", '"tur": "metin"' in o)
o = calis({"update_id": 10, "channel_post": {"message_id": 13, "date": now, "chat": {"id": T.KANAL, "type": "channel"}, "text": "bugün hava güzel"}})
kontrol("Kanal: sıradan metin hâlâ yok sayılır", o.strip() == "")
kr2 = dict(k, mkid=2, iy=[None, None, 0.6], kg=["KG VAR", 0.6, 0.6], msu=[None, None], tip=["kg"])
kontrol("karne: kısa cevapta yalnız sorulan pazar değerlendirilir", S.degerlendir(kr2, 0, 0, 1, 1) == {"kg": True})

# --- 6) KA-21 korner + İY/MS iptali
import futbol_korner as KR, futbol_sonuc as SO, futbol_run as RUN
kontrol("korner olasılık: NB P(>8.5 | mu=10) Poisson'dan düşük kuyruk farkı makul", 0.55 < KR.p_ust(10, 8.5, 1.3) < 0.75 and 0.6 < KR.p_ust(10, 8.5, 1.0) < 0.75)
kontrol("korner olasılık monoton (8.5 > 9.5 > 10.5)", KR.p_ust(9.8, 8.5, 1.3) > KR.p_ust(9.8, 9.5, 1.3) > KR.p_ust(9.8, 10.5, 1.3))
kontrol("korner öneri: eşik altı -> pas", KR.oneri({8.5: 0.55, 9.5: 0.45, 10.5: 0.42}) == (None, None))
kontrol("korner öneri: 8.5 ÜST %70", KR.oneri({8.5: 0.70, 9.5: 0.5, 10.5: 0.45})[0] == "8.5 ÜST")
kontrol("korner öneri: 10.5 ALT %68", KR.oneri({8.5: 0.5, 9.5: 0.42, 10.5: 0.32})[0] == "10.5 ALT")
kontrol("korner: fd verisi olmayan lig -> yetersiz", KR.korner_hesap("UKR1", "Shakhtar", "Dynamo Kyiv", "2026-11-25").get("yok") is not None)
kontrol("korner metni: veri yoksa 'korner verisi yetersiz'", KR.satir({"yok": "x"}).startswith("Korner: korner verisi yetersiz") and KR.tam(None)[0].startswith("Korner: korner verisi yetersiz, pas"))
kk = KR.korner_hesap("ENG1", "Nottingham Forest", "Chelsea", "2026-11-25")
kontrol(f"korner: Premier Lig örnek hesap ({kk.get('mu_ms')}, {kk.get('yok')})", not kk.get("yok") and 6 < kk["mu_ms"] < 14 and abs(kk["mu_iy"] - 0.45 * kk["mu_ms"]) < 0.02)
kontrol("korner: fd ad eşleme (Nott'm Forest / Man City / Ath Madrid)", KR.eslestir("Nottingham Forest", ["Nott'm Forest", "Forest Green"]) == "Nott'm Forest"
        and KR.eslestir("Manchester City", ["Man City", "Man United"]) == "Man City" and KR.eslestir("Atletico Madrid", ["Ath Madrid", "Ath Bilbao", "Real Madrid"]) == "Ath Madrid")
kk_eski = KR.korner_hesap("ENG1", "Nottingham Forest", "Chelsea", "2024-01-01")
kontrol("korner: veri sızıntısı yok (tarih öncesi maçlar)", not kk_eski.get("yok") and kk_eski["ev_n"] < kk["ev_n"])
for q in ("Atalanta Inter korner kaç", "Atalanta Inter korner 9,5 üst mü", "Atalanta Inter iy korner"):
    kontrol(f"soru tipi: {q!r} -> {{'kor'}}", T.soru_tipi(q) == {"kor"})
kontrol("soru_temizle korner sözcüklerini atar", T.soru_temizle("Atalanta Inter korner kaç") == "atalanta inter")
o = calis({"update_id": 11, "channel_post": {"message_id": 14, "date": now, "chat": {"id": T.KANAL, "type": "channel"}, "text": "Atalanta Inter korner kaç"}})
kontrol("Kanal: soru işaretsiz 'korner kaç' -> SS kuyruğu", '"tur": "metin"' in o)
rec = dict(tarih="2026-11-20", saat="20:00", lig="UKR1", ev="A", dep="B", gunluk=True, yon="ÜST", p=0.7, combo="1/1", iy_oneri="1", ms_oneri="1",
           kor_oneri="8.5 ÜST", sonuc=dict(durum="FT", hh=1, ha=0, fh=2, fa=1, korner=11))
g = SO.girdiler(rec); kats = [x[0] for x in g]
kontrol("10:45 raporu: İY/MS ve İY sonucu değerlendirilmez", "g_combo" not in kats and "g_iy" not in kats and "g_ms" in kats)
kontrol("10:45 raporu: korner tuttu (11 > 8.5)", ("g_kor", "Korner MS 8.5 ÜST", True) in g)
rec2 = dict(rec, gunluk=False, iy05_genel=True, iy={"1": 0.4}, ms={"1": 0.5}, combo="1/1")
kats2 = [x[0] for x in SO.girdiler(rec2)]
kontrol("hafta sonu sonuç: iy/combo yok, ms + kor var", "iy" not in kats2 and "combo" not in kats2 and "ms" in kats2 and "kor" in kats2)
kontrol("tuttu(): 10.5 ALT, 9 korner -> tuttu", KR.tuttu("10.5 ALT", 9) and not KR.tuttu("8.5 ÜST", 8))
r_ = dict(saat="20:00", tarih="2026-11-25", ev="A", dep="B", lig="ENG1", guven="Orta", combo=[("1/1", 0.3), ("X/1", 0.2), ("2/2", 0.1)], iy={"1": .4, "X": .35, "2": .25},
          ms={"1": .5, "X": .25, "2": .25}, ms_ust=None, kg=None, s20={}, ev_o05=10, n_ev=14, dep_o05=9, n_dep=14, lam_ev=0.6, lam_dep=0.5, lig_o05=0.7, p=0.7,
          korner={"yok": "test"})
L = "\n".join(RUN.g10_satirlar(1, r_, "ÜST", 0.7))
kontrol("günlük liste: İY/MS ve İY sonucu satırı yok, MS sonucu + korner var", "İY/MS" not in L and "İlk yarı sonucu" not in L and "Maç sonu sonucu" in L and "Korner: korner verisi yetersiz" in L)

print("\nSONUÇ:", "TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA: {hata}")
sys.exit(1 if hata else 0)
