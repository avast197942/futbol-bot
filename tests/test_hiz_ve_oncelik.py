"""FB-6: Telegram hız sınırı, 429 retry_after, ağ hatası yeniden deneme, İ.Y 0.5 önceliği. Gerçek ağa çıkmaz."""
import io, os, sys, json, tempfile, inspect, urllib.error, urllib.request
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ["FUTBOL_HOME"] = tempfile.mkdtemp()
import futbol_hedef as H
import futbol_run as R
import futbol_canli as C

hata = []
def kontrol(ad, k):
    print(("OK   " if k else "HATA ") + ad); (None if k else hata.append(ad))

# sahte saat: sleep saati ilerletir
SAAT = [1000.0]; UYKU = []
def sahte_sleep(s):
    UYKU.append(s); SAAT[0] += s
H.time.time = lambda: SAAT[0]
H.time.sleep = sahte_sleep

class Yanit(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): pass

def http_hata(kod, govde):
    return urllib.error.HTTPError("https://api.telegram.org/x", kod, "err", {}, io.BytesIO(json.dumps(govde).encode()))

def kur(yanitlar):
    """yanitlar: sırayla dönecek değerler (dict = başarı, Exception = hata). Çağrı zamanlarını kaydeder."""
    kayit = []
    def fake(req, timeout=None):
        kayit.append(SAAT[0])
        y = yanitlar.pop(0)
        if isinstance(y, Exception):
            raise y
        return Yanit(json.dumps(y).encode())
    urllib.request.urlopen = fake
    H.urllib.request.urlopen = fake
    return kayit

OK = {"ok": True, "result": {"message_id": 1}}
G = "-100999"

# 1) 429: retry_after JSON'dan, bekleme retry_after + 1
kayit = kur([http_hata(429, {"ok": False, "error_code": 429, "description": "Too Many Requests: retry after 27", "parameters": {"retry_after": 27}}),
             http_hata(429, {"ok": False, "error_code": 429, "description": "Too Many Requests: retry after 22", "parameters": {"retry_after": 22}}),
             OK])
UYKU.clear()
r = H.tg_istek("https://api.telegram.org/x", b"a", chat=G, hiz=True)
kontrol("429 sonrası retry_after+1 beklenip başarıyla gönderildi", r.get("ok") and 28 in UYKU and 23 in UYKU)
kontrol("retry_after metinden okunur", H.tg_429_bekle({}, "Too Many Requests: retry after 11") == 12)
kontrol("retry_after üst sınırı 90", H.tg_429_bekle({"parameters": {"retry_after": 500}}) == 90)

# 2) 429 en çok 5 kez yeniden denenir, sonra hata döner (sonsuz döngü yok)
kur([http_hata(429, {"ok": False, "error_code": 429, "parameters": {"retry_after": 3}})] * 10)
r = H.tg_istek("https://api.telegram.org/x", b"a", chat=G)
kontrol("429 denemeleri sınırlı ve sonunda hata", not r.get("ok") and r.get("error_code") == 429)

# 3) URLError (WinError 10060/10054) yeniden denenir: 2, 5 sn
for ad, e in (("URLError 10060", urllib.error.URLError(OSError(10060, "zaman aşımı"))), ("ConnectionResetError", ConnectionResetError(10054, "reset")), ("TimeoutError", TimeoutError())):
    kur([e, e, OK]); UYKU.clear()
    r = H.tg_istek("https://api.telegram.org/x", b"a", chat="-100888")
    kontrol(f"{ad} sonrası yeniden deneme başarılı (2, 5 sn)", r.get("ok") and UYKU[:2] == [2, 5])
kur([urllib.error.URLError("x")] * 6); UYKU.clear()
r = H.tg_istek("https://api.telegram.org/x", b"a", chat="-100888")
kontrol("ağ hatası 4 denemeden sonra hata döner", not r.get("ok") and r.get("_istisna") == "URLError" and UYKU == [2, 5, 10])
kur([http_hata(502, {"ok": False, "error_code": 502}), OK])
kontrol("HTTP 502 yeniden denenir", H.tg_istek("https://api.telegram.org/x", b"a").get("ok"))
kur([http_hata(400, {"ok": False, "error_code": 400, "description": "Bad Request"}), OK]); UYKU.clear()
r = H.tg_istek("https://api.telegram.org/x", b"a")
kontrol("HTTP 400 yeniden denenmez", r.get("error_code") == 400 and not UYKU)

# 4) dosya indirme (SS fotoğrafı) ağ hatasında yeniden denenir
kur([urllib.error.URLError(OSError(10060, "t")), OK])
kontrol("SS dosya indirme URLError sonrası başarılı", H.tg_indir("https://api.telegram.org/file/x") is not None)

# 5) hız sınırı: ilk mesaj beklemez, grup içinde en az 3.2 sn, 60 sn içinde en çok 18
import glob
for f in glob.glob(os.path.join(H.HOME, "state", "tg_hiz_*")): os.remove(f)
kayit = kur([OK] * 40)
for i in range(25):
    H.tg_istek("https://api.telegram.org/x", b"a", chat="-100777", hiz=True)
kontrol("ilk mesaj beklemeden gitti", kayit[1] - kayit[0] >= 3.2 - 1e-6)
kontrol("gruba ardışık mesajlar arası >= 3.2 sn", all(b - a >= 3.2 - 1e-6 for a, b in zip(kayit, kayit[1:])))
en_cok = max(sum(1 for t in kayit if x <= t < x + 60) for x in kayit)
kontrol(f"herhangi 60 sn içinde en çok 18 mesaj (gözlenen {en_cok})", en_cok <= 18)
# başka grup ayrı sayılır
kayit2 = kur([OK]); t0 = SAAT[0]
H.tg_istek("https://api.telegram.org/x", b"a", chat="-100666", hiz=True)
kontrol("farklı sohbetin ilk mesajı beklemez", kayit2[0] - t0 < 1e-6)

# 6) futbol_run: IY05, GUNLUK'ten önce
for ad in ("cmd_gunluk10", "cmd_rapor", "cmd_ucl"):
    src = inspect.getsource(getattr(R, ad))
    i_iy, i_g = src.find("iy05_once_gonder"), src.find("tg_send(")
    kontrol(f"{ad}: İ.Y 0.5 konusu GUNLUK gönderiminden önce", 0 <= i_iy < i_g)
src = inspect.getsource(R.cmd_gunluk10)
kontrol("gunluk10: kalan pazar konuları IY05 hariç", 'haric=("IY05",)' in src)

CHAT = -1001234567890
KONU = {"GUNLUK": 2, "IY05": 6, "IYKORNER": 13, "IYMS": 17, "MS": 20, "KG": 23, "CANLI": 26, "SONUC": 29, "SS": 31, "UYE": 34}
os.makedirs(os.path.dirname(H.MAP), exist_ok=True)
json.dump({"forum": {"chat": CHAT, "konu": KONU}}, open(H.MAP, "w"))
giden = []
R.tg_send = lambda parts, dry, hedef="GUNLUK": giden.append(hedef) or True
lig = next(iter(R.F.REGK))
def mac(i):
    return dict(lig=lig, ev=f"Ev{i}", dep=f"Dep{i}", tarih="2026-12-16", saat="21:00", p=0.72, guven="Orta",
                ms={"1": 0.45, "X": 0.27, "2": 0.28}, combo=[("1/1", 0.31)], kg={"p": 0.55}, korner={"yok": "veri yok"})
sec = [(mac(1), "ÜST")]
R.iy05_once_gonder(lambda **kw: R.pazar_konularina_gonder(sec, "2026-12-16", "2026-12-17", **kw))
R.tg_send(["g"], dry=False)
R.pazar_konularina_gonder(sec, "2026-12-16", "2026-12-17", haric=("IY05",))
kontrol("sıra: IY05 -> GUNLUK -> diğer pazarlar; IY05 bir kez", giden == ["IY05", "GUNLUK", "IYKORNER", "IYMS", "MS", "KG"])

# 7) canlı: İY 0.5 uyarıları ilk mesaj
from datetime import datetime
C.now = lambda: datetime(2026, 12, 19, 18, 0)
C.aktif_mi = lambda t: True
C.mac_onu_guncelle = lambda *a, **k: {}
C.state_yolu = lambda t: os.path.join(tempfile.mkdtemp(), "canli.json")
maclar = [{"hn": "A", "an": "B", "iid": 1, "dk": 50, "tur": "y2", "per": "IY"}, {"hn": "C", "an": "D", "iid": 2, "dk": 25, "tur": "iy05", "per": 1},
          {"hn": "E", "an": "F", "iid": 3, "dk": 20, "tur": "iy05", "per": 1}]
C.canli_maclar = lambda: maclar
C.aday_turu = lambda m: m["tur"]
sira_detay = []
def deg(m, tur, pre):
    sira_detay.append(tur); return {"guven": "Yüksek", "p": 0.8}
C.degerlendir = deg
msj = []
C.tg_gonder = lambda metin, dry: msj.append(metin) or True
C.tara(dry=True, no_tg=False, zorla=True)
kontrol("canlı: İY 0.5 adayları önce değerlendirilir", sira_detay[:2] == ["iy05", "iy05"])
kontrol("canlı: ilk mesaj yalnızca İY 0.5 ÜST", len(msj) == 2 and "İY 0.5 ÜST" in msj[0] and "2. YARI" not in msj[0])
kontrol("canlı: 2. yarı uyarıları ikinci mesaj", len(msj) == 2 and "2. YARI" in msj[1] and "İY 0.5 ÜST" not in msj[1])

print("\nSONUÇ:", "TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA")
sys.exit(1 if hata else 0)
