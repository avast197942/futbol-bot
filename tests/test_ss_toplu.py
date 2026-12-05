"""SS-05.12 testleri: tek ana maç seçimi + toplu fotoğraf (tek tek, tekrar yok). Ağ kullanmaz, Telegram'a hiçbir şey göndermez."""
import io, json, os, sys, time, contextlib, tempfile
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("FUTBOL_HOME", tempfile.mkdtemp())
import futbol_tgbot as T
import futbol_ss as S
hata = []; AD_ = S.AD + "\n"
def kontrol(ad, kosul):
    print(("OK   " if kosul else "HATA ") + ad); (None if kosul else hata.append(ad))

# 1) ana maç seçimi (canlı kayıtlardaki durum: ana maç + yan şeritteki Konyaspor-Gaziantep)
ana = {"ana": True, "ev": "Nürnberg", "dep": "Bochum", "dakika": 31, "skor_ev": 1, "skor_dep": 0, "istatistik": {"sut": [5, 3], "korner": [2, 1]}, "oranlar": [{"pazar": "x", "oran": 1.8}]}
yan = {"ev": "Konyaspor", "dep": "Gaziantep FK", "dakika": None}
kontrol("iki maç -> yalnız ana maç (ana önce)", [x["ev"] for x in S.ana_mac_sec([ana, yan])] == ["Nürnberg"])
kontrol("iki maç -> yalnız ana maç (yan önce gelse de)", [x["ev"] for x in S.ana_mac_sec([yan, ana])] == ["Nürnberg"])
kontrol("işaret yok, ayrıntı zengini kazanır", [x["ev"] for x in S.ana_mac_sec([dict(yan), {k: v for k, v in ana.items() if k != "ana"}])] == ["Nürnberg"])
kontrol("başlıkta takım varsa o maç (yan maç bile olsa)", [x["ev"] for x in S.ana_mac_sec([ana, yan], "Konyaspor KG var mı")] == ["Konyaspor"])
kontrol("başlıkta Türkçe harf/büyük küçük harf", [x["ev"] for x in S.ana_mac_sec([ana, yan], "NÜRNBERG maçı")] == ["Nürnberg"])
kontrol("başlıkta 'real' gibi genel kelime yanlış eşleşmez", [x["ev"] for x in S.ana_mac_sec([ana, dict(ev="Real Sociedad", dep="Girona")], "Real Madrid")] == ["Nürnberg"])
kontrol("boş / takımsız satırlar elenir", S.ana_mac_sec([{"ev": "", "dep": "X"}, None]) == [] and S.ana_mac_sec([]) == [])
kontrol("model 6 maç döndürse bile 1 çıkar", len(S.ana_mac_sec([dict(ev=f"A{i}", dep=f"B{i}") for i in range(6)])) == 1)

# 2) toplu gönderim: her görsel ayrı mesaj, sıralı, aynı maç tekrar edilmez
gonderilen = []
class FB:
    def indir(self, fid): return fid.encode(), "image/png"
    def gonder(self, chat, metin, mid=None): gonderilen.append((mid, metin.replace(AD_, "").strip().split("\n")[0]))
S.karne_ekle = lambda k, c: None
gecmis = os.path.join(tempfile.mkdtemp(), "g.jsonl"); S.GECMIS = gecmis
EV = {"a": ("A1", "B1", 1), "b": ("A2", "B2", 2), "c": ("A1", "B1", 1), "d": ("A3", "B3", 3)}
def sahte(img, mime, notu="", once=None, tip=None):
    ev, dep, mk = EV[img.decode()]
    return [(f"⚽ {ev} - {dep}\nanaliz", {"mkid": mk, "ev": ev, "dep": dep})], "test"
S.analiz_gorsel = sahte
S._TOPLU.clear()
t0 = time.time()
for i, k in enumerate("abcd"):
    S.is_isle(FB(), {"tur": "foto", "file_id": k, "chat": 7, "mid": 100 + i, "grup": "G1", "ts": t0})
kontrol("4 görsel -> 4 ayrı mesaj, sırayla, her biri kendi görselinin cevabı", [m for m, _ in gonderilen] == [100, 101, 102, 103])
kontrol("her görselde tek maç; tekrar eden maç ikinci kez analiz edilmez", [x[1] for x in gonderilen][:2] == ["⚽ A1 - B1", "⚽ A2 - B2"] and "zaten analiz edildi" in gonderilen[2][1] and gonderilen[3][1] == "⚽ A3 - B3")
gonderilen.clear()
S.is_isle(FB(), {"tur": "foto", "file_id": "a", "chat": 7, "mid": 200, "grup": "G2", "ts": t0})
kontrol("yeni medya grubunda aynı maç yeniden analiz edilir", gonderilen[0][1] == "⚽ A1 - B1")
S._TOPLU[7]["ts"] -= 1000
gonderilen.clear()
S.is_isle(FB(), {"tur": "foto", "file_id": "a", "chat": 7, "mid": 201, "ts": t0})
kontrol("3 dk sonra gelen fotoğraf yeni gönderim sayılır", gonderilen[0][1] == "⚽ A1 - B1")
kontrol("metin işi toplu kümesinden etkilenmez", S._toplu_grup({"tur": "foto", "chat": 8}) is not S._toplu_grup({"tur": "foto", "chat": 7}))

# 3) dinleyici: albüm başlığı tüm fotoğraflara uygulanır, grup kimliği işe yazılır (dry)
b = T.Bot("x", dry=True); b.me = {"id": 1, "username": "x"}; b.yetkili = (time.time(), {5})
def calis(upd):
    f = io.StringIO()
    with contextlib.redirect_stdout(f): b.isle(upd)
    return f.getvalue()
now = int(time.time())
def foto(uid_mid, mg, cap=None):
    m = {"message_id": uid_mid, "date": now, "chat": {"id": 5, "type": "private"}, "from": {"id": 5}, "photo": [{"file_id": f"F{uid_mid}"}], "media_group_id": mg}
    if cap: m["caption"] = cap
    return {"update_id": uid_mid, "message": m}
o1 = calis(foto(1, "ALB", "Konyaspor KG")); o2 = calis(foto(2, "ALB")); o3 = calis(foto(3, "ALB")); o4 = calis(foto(4, "BAŞKA"))
js = lambda o: json.loads(o.split("\n")[1])
kontrol("albüm: 3 fotoğraf = 3 ayrı kuyruk işi", all("SS KUYRUĞU" in o for o in (o1, o2, o3)))
kontrol("albüm: başlık 2. ve 3. fotoğrafa da uygulanır", js(o2)["notu"] == "Konyaspor KG" and js(o3)["notu"] == "Konyaspor KG")
kontrol("albüm: grup kimliği işe yazılır", js(o1)["grup"] == js(o3)["grup"] == "ALB" and js(o4)["grup"] == "BAŞKA")
kontrol("başka albümün başlığı sızmaz", js(o4)["notu"] == "")
print("\nSONUÇ:", "TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA: {hata}")
sys.exit(1 if hata else 0)
