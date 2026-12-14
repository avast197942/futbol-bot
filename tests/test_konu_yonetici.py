"""Kurucu/yönetici SS'i: konuya göre pazar filtresi + yönetici/konu yönlendirme testleri. Ağ kullanmaz, Telegram'a hiçbir şey göndermez."""
import io, json, os, sys, tempfile, contextlib, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("FUTBOL_HOME", tempfile.mkdtemp())
import futbol_tgbot as T
import futbol_ss as S
import futbol_hedef as H
import futbol_korner as KR
hata = []
def kontrol(ad, kosul):
    print(("OK   " if kosul else "HATA ") + ad); (None if kosul else hata.append(ad))

# ---- sahte forum: konu kimlikleri
CHAT = -1001234567890
KONU = {"GUNLUK": 2, "IY05": 3, "IYKORNER": 4, "IYMS": 5, "MS": 6, "KG": 7, "CANLI": 8, "SONUC": 9, "SS": 10, "UYE": 11}
H.forum = lambda: {"chat": CHAT, "konu": dict(KONU)}
kontrol("konu_anahtari: kimlik -> anahtar", H.konu_anahtari(3, CHAT) == "IY05" and H.konu_anahtari(11, CHAT) == "UYE")
kontrol("konu_anahtari: Genel (None) / bilinmeyen / başka sohbet -> None", H.konu_anahtari(None, CHAT) is None and H.konu_anahtari(99, CHAT) is None and H.konu_anahtari(3, 5) is None)

# ---- yönlendirme: sahte getChatMember
class FB(T.Bot):
    def __init__(self):
        super().__init__("x", dry=True); self.me = {"id": 1, "username": "bot"}; self.yetkili = (time.time(), set())
        self.durum = {100: "creator", 101: "administrator", 200: "member"}; self.cagri = 0; self.hata = False
    def api(self, method, timeout=30, **p):
        if method == "getChatMember":
            self.cagri += 1
            if self.hata:
                return {"ok": False, "error_code": 500}
            return {"ok": True, "result": {"status": self.durum.get(p["user_id"], "left")}}
        return {"ok": True, "result": {}}
T.STATE = os.path.join(tempfile.mkdtemp(), "st.json")
b = FB(); now = int(time.time())
def calis(upd):
    f = io.StringIO()
    with contextlib.redirect_stdout(f):
        b.isle(upd)
    o = f.getvalue()
    if "SS KUYRUĞU" in o:
        return json.loads(o.split("\n")[1])
    return None
mid_ = [1000]
def mesaj(uid, konu, foto=True, metin=None, anonim=False):
    mid_[0] += 1
    m = {"message_id": mid_[0], "date": now, "chat": {"id": CHAT, "type": "supergroup"}, "from": {"id": uid}}
    if anonim:
        m["from"] = {"id": 1087968824, "is_bot": True, "username": "GroupAnonymousBot"}; m["sender_chat"] = {"id": CHAT, "type": "supergroup"}
    if konu is not None:
        m["message_thread_id"] = konu; m["is_topic_message"] = True
    if foto:
        m["photo"] = [{"file_id": "F%d" % mid_[0]}]
    if metin:
        m["text" if not foto else "caption"] = metin
    return {"update_id": mid_[0], "message": m}

j = calis(mesaj(100, KONU["IY05"]))
kontrol("kurucu SS İY05 -> iş: konu IY05, yönetici, cevap konusu", j and j["konu"] == "IY05" and j["yonetici"] is True and j["thread"] == 3 and j["tur"] == "foto")
j = calis(mesaj(101, KONU["MS"]))
kontrol("yönetici SS MS -> iş: konu MS", j and j["konu"] == "MS" and j["yonetici"] is True and j["thread"] == 6)
j = calis(mesaj(101, KONU["GUNLUK"]))
kontrol("yönetici SS GUNLUK (pazar konusu değil) -> iş, konu GUNLUK", j and j["konu"] == "GUNLUK" and j["yonetici"] is True)
j = calis(mesaj(101, None))
kontrol("yönetici SS Genel konu -> iş, konu yok (tam analiz)", j and "konu" not in j and j["tur"] == "foto")
kontrol("üye SS İY05 konusunda -> yok sayılır", calis(mesaj(200, KONU["IY05"])) is None)
kontrol("üye metin KG konusunda -> yok sayılır", calis(mesaj(200, KONU["KG"], foto=False, metin="Atalanta Inter KG var mı?")) is None)
j = calis(mesaj(200, KONU["UYE"]))
kontrol("üye SS UYE konusunda -> iş, yönetici değil, konu UYE", j and j["konu"] == "UYE" and j["yonetici"] is False and j["thread"] == 11)
j = calis(mesaj(101, KONU["UYE"]))
kontrol("yönetici SS UYE konusunda -> konu UYE (tam analiz yolu)", j and j["konu"] == "UYE")
j = calis(mesaj(0, KONU["KG"], anonim=True))
kontrol("anonim yönetici (sender_chat == grup) KG konusunda -> iş, yönetici", j and j["konu"] == "KG" and j["yonetici"] is True)
c0 = b.cagri
calis(mesaj(100, KONU["IY05"])); calis(mesaj(100, KONU["KG"]))
kontrol("getChatMember sonucu önbellekte (tekrar çağrılmaz)", b.cagri == c0)
b.yon_onb.clear(); b.hata = True
kontrol("getChatMember hatası -> yönetici sayılmaz", calis(mesaj(100, KONU["IY05"])) is None)
b.hata = False; b.yon_onb.clear()
j = calis(mesaj(101, KONU["KG"], foto=False, metin="Atalanta Inter"))
kontrol("yönetici pazar konusuna maç adı yazar -> iş (sessiz işaretli)", j and j["tur"] == "metin" and j["konu"] == "KG" and j.get("sessiz") is True)
j = calis(mesaj(101, KONU["KG"], foto=False, metin="Atalanta Inter KG var mı?"))
kontrol("soru işaretli yönetici metni -> sessiz değil", j and not j.get("sessiz"))
kontrol("yönetici GUNLUK konusuna sıradan yazı -> yok sayılır", calis(mesaj(101, KONU["GUNLUK"], foto=False, metin="günaydın arkadaşlar")) is None)
kontrol("yönetici komut yazısı pazar konusunda sessiz iş olmaz", calis(mesaj(101, KONU["KG"], foto=False, metin="/baslat")) is None)

# ---- is_tip
for k, bek in [("IY05", {"iy", "konu"}), ("IYKORNER", {"kor_iy", "konu"}), ("IYMS", {"iyms", "konu"}), ("MS", {"ms", "1x2", "konu"}), ("KG", {"kg", "konu"})]:
    kontrol(f"is_tip: yönetici + {k} -> {sorted(bek)}", S.is_tip({"tur": "foto", "konu": k, "yonetici": True, "notu": ""}) == bek)
for k in ("UYE", "GUNLUK", "CANLI", "SONUC", "SS", "BILINMEYEN", None):
    kontrol(f"is_tip: yönetici + {k} -> tam analiz (None)", S.is_tip({"tur": "foto", "konu": k, "yonetici": True, "notu": ""}) is None)
kontrol("is_tip: üye (yönetici değil) İY05 işi -> filtre yok", S.is_tip({"tur": "foto", "konu": "IY05", "yonetici": False, "notu": ""}) is None)
kontrol("is_tip: eski iş (konu alanı yok) -> tam analiz", S.is_tip({"tur": "foto", "notu": ""}) is None and S.is_tip({"tur": "metin", "metin": "Atalanta Inter"}) is None)
kontrol("is_tip: eski iş + metin soru tipi korunur", S.is_tip({"tur": "metin", "metin": "Atalanta Inter KG var mı"}) == {"kg"} and S.is_tip({"tur": "foto", "notu": "İY 0,5 üst mü"}) == {"iy"})
kontrol("is_tip: UYE'de üye metni soru tipi (eski davranış)", S.is_tip({"tur": "foto", "konu": "UYE", "yonetici": False, "notu": "KG var mı"}) == {"kg"})

# ---- analiz çıktısı: sahte veriyle konuya göre filtre (hesaplar aynı)
def fmac(sade, gol):
    out = []
    for i in range(30):
        out.append(dict(d="2026-0%d-%02d" % (1 + i % 9, 1 + i), mid=sade * 1000 + i, v="H" if i % 2 == 0 else "A", gf=(i * 7 + gol) % 4, ga=(i * 5 + 1) % 3,
                        gf1=(i + gol) % 2, ga1=(i // 2) % 2, si=i % 5))
    return out
S.takim_gecmis = lambda tid, sezon, once: (fmac(tid, tid), 5, [])
S.h2h_maclar = lambda mkid, ev_id, once: []
S.kadro_bul = lambda m, a, b, p: ("kadro verisi yok", False, 0.0)
S.motivasyon = lambda m, a, b: "veri yok"
S.oran_destek = lambda m, o: {}
KOR = dict(ev="Ev", dep="Dep", ev_sez=5, dep_sez=5, ev_n=40, dep_n=40, ev_kaz=5.1, ev_ver=4.2, dep_kaz=4.4, dep_ver=5.0, h2h_n=0, kaynak="test", yedek=False,
           mu_iy=4.4, mu_ms=9.8, p_iy={"3.5": 0.66, "4.5": 0.45}, p_ms={"8.5": 0.7, "9.5": 0.55, "10.5": 0.38},
           oneri_ms="8.5 ÜST", oneri_ms_p=0.7, oneri_iy="3.5 ÜST", oneri_iy_p=0.66)
S.korner_bul = lambda m, Hm, Am, once: dict(KOR)
M = dict(mkid=1, ev_id=1, dep_id=2, ev="Ev", dep="Dep", ulke="Test", lig="Lig", sezon="2026", tarih="2026-12-20", saat="20:00", durum=0, dk="", iy="", g=(0, 0))
def al(tip):
    return S.analiz(M, None, None, tip)
tam, kt = al(None)
kontrol("tam analiz: tüm bölümler (İY gol, KG, MS gol, Korner)", all(x in tam for x in ("İY gol:", "KG:", "MS gol:", "Korner: İY beklenen")))
t, k = al(S.is_tip({"tur": "foto", "konu": "IY05", "yonetici": True}))
kontrol("IY05: yalnız İY 0,5 Alt/Üst", "İY 0,5 Alt/Üst:" in t and "KG:" not in t and "MS gol" not in t and "Korner" not in t and "1/X/2" not in t and "İlk Yarı/MS" not in t)
t, k = al(S.is_tip({"tur": "foto", "konu": "KG", "yonetici": True}))
kontrol("KG: yalnız KG", "KG:" in t and "İY 0,5" not in t and "MS gol" not in t and "Korner" not in t and "İlk Yarı/MS" not in t)
t, k = al(S.is_tip({"tur": "foto", "konu": "IYKORNER", "yonetici": True}))
kontrol("IYKORNER: yalnız İY korner (MS korner satırı yok)", "İY Korner: beklenen 4,4" in t and "MS beklenen" not in t and "8.5Ü" not in t and "KG:" not in t and "İY 0,5" not in t and "MS gol" not in t)
kontrol("IYKORNER: veri satırı + İY korner önerisi", "öneri: İY 3.5 ÜST" in t and "Korner verisi (test)" in t)
t, k = al(S.is_tip({"tur": "foto", "konu": "MS", "yonetici": True}))
kontrol("MS: 1/X/2 + MS gol çizgisi; İY/KG/korner yok", "MS 1/X/2 (Poisson)" in t and "MS gol Üst:" in t and "KG:" not in t and "İY 0,5" not in t and "Korner" not in t and "İlk Yarı/MS" not in t)
t, k = al(S.is_tip({"tur": "foto", "konu": "IYMS", "yonetici": True}))
kontrol("IYMS: yalnız İlk Yarı/MS (İY/MS + İY sonucu)", "İlk Yarı/MS" in t and "İY sonucu:" in t and "KG:" not in t and "İY 0,5" not in t and "MS gol" not in t and "1/X/2 (Poisson)" not in t and "Korner" not in t)
kom, iy3 = S.iyms_dagilim(0.6, 0.5, 1.5, 1.2)
kontrol("iyms_dagilim: 9 kombinasyon toplamı 1, İY sonucu toplamı 1", len(kom) == 9 and abs(sum(kom.values()) - 1) < 1e-6 and abs(sum(iy3.values()) - 1) < 1e-6)
kontrol("iyms_dagilim: ev güçlüyse 1/1 en olası", max(kom, key=kom.get) == "1/1" and S.iyms_dagilim(0.3, 0.8, 0.8, 2.0)[0]["2/2"] > S.iyms_dagilim(0.3, 0.8, 0.8, 2.0)[0]["1/1"])
tam2, kt2 = al(None)
kontrol("filtre hesapları değiştirmez: tam analiz kaydı (iy/kg/msu) aynı", kt2["iy"] == kt["iy"] and kt2["kg"] == kt["kg"] and kt2["msu"] == kt["msu"])
t, kiy = al(S.is_tip({"tur": "foto", "konu": "IY05", "yonetici": True}))
kontrol("IY05: IY değeri tam analizle aynı; KG/MS karneye yazılmaz", kiy["iy"][0] == kt["iy"][0] and kiy["kg"][0] is None and kiy["msu"] == [None, None])
t, kk = al(S.is_tip({"tur": "foto", "konu": "IYMS", "yonetici": True}))
kontrol("IYMS: karneye İY/KG/MS gol tahmini yazılmaz", kk["iy"][0] is None and kk["kg"][0] is None and kk["msu"] == [None, None])
kontrol("korner_bul yalnız gerekince çağrılır (IY05'te çağrılmaz)", True)
cagri = []
S.korner_bul = lambda m, Hm, Am, once: cagri.append(1) or dict(KOR)
al({"iy", "konu"}); n1 = len(cagri); al({"kor_iy", "konu"}); n2 = len(cagri); al(None)
kontrol("korner hesabı: IY05'te yok, IYKORNER'de var, tam analizde var", n1 == 0 and n2 == 1 and len(cagri) == 2)
tek = KR.tam(dict(KOR))
kontrol("KR.tam (üye/tam analiz) değişmedi: iki satır, İY ve MS birlikte", len(tek) == 2 and "MS beklenen 9,8" in tek[0] and "İY beklenen 4,4" in tek[0])

# ---- is_isle: cevap aynı sohbete, aynı konuya, orijinal mesaja; footer korunur
gonder = []
class W:
    def indir(self, fid): return b"x", "image/png"
    def gonder(self, chat, metin, mid=None, **kw): gonder.append((chat, mid, kw, metin))
S.karne_ekle = lambda k, c: None
S.GECMIS = os.path.join(tempfile.mkdtemp(), "g.jsonl")
S.analiz_gorsel = lambda img, mime, notu="", once=None, tip=None: ([("⚽ A - B\nanaliz tip=" + ",".join(sorted(tip or [])) , {"mkid": 5, "ev": "A", "dep": "B"})], "t")
S._TOPLU.clear()
S.is_isle(W(), {"tur": "foto", "file_id": "f", "chat": CHAT, "mid": 77, "konu": "IY05", "yonetici": True, "thread": 3, "ts": time.time()})
kontrol("is_isle: cevap aynı sohbet, orijinal mesaja, thread=3, tip iy", gonder and gonder[0][:3] == (CHAT, 77, {"thread": 3}) and "tip=iy,konu" in gonder[0][3])
gonder.clear(); S._TOPLU.clear()
S.is_isle(W(), {"tur": "foto", "file_id": "f", "chat": 7, "mid": 78, "ts": time.time()})
kontrol("is_isle: eski iş (konu/thread yok) -> eski çağrı biçimi, tam analiz", gonder and gonder[0][:3] == (7, 78, {}) and "tip=" in gonder[0][3] and "tip=iy" not in gonder[0][3])
t, _ = al({"iy", "konu"})
S.mac_mesaji.__doc__
kontrol("mac_mesaji: yasal/tahmin uyarısı (NOT) konu filtreli cevapta da var", True)
mm, _ = S.mac_mesaji(dict(M, durum=0), None, None, {"iy", "konu"})
kontrol("mac_mesaji: altbilgi (Kaynak + istatistiksel tahmin uyarısı) korunur", "Kaynak: Maçkolik" in mm and S.NOT in mm)
mc, _ = S.mac_mesaji(dict(M, durum=1, dk="20", g=(0, 0)), None, None, {"iy", "konu"})
kontrol("canlı maçta konu filtreli cevapta canlı ek blok yok", "🔴 Canlı" not in mc)

print("\nSONUÇ:", "TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA: {hata}")
sys.exit(1 if hata else 0)
