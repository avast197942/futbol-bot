"""⚽ Telegram hedef sohbetleri (yönlendirme) ve sabit yasal uyarı. Yalnızca standart kütüphane; gizli bilgi içermez.

Dört hedef:
  CANLI   -> kanal  "Canlı Takip Edilen Maçlar"          (canlı tarayıcı uyarıları)
  GUNLUK  -> kanal  "Günlük Belirlenen Maçlar"           (günlük/hafta sonu/ŞL raporları ve sonuç mesajları)
  SS      -> kanal  "SS Alınacak Maçlar"                 (günlük listeden ekran görüntüsü alınacak maçlar)
  UYE     -> GRUP   "Futbol Analiz - Üye SS ve Canlı Maç" (üyeler SS yazar/gönderir; bot orada cevaplar; korumasız)

Sohbet kimliği şu sırayla bulunur: ortam değişkeni FUTBOL_CHAT_<AD> -> state/chat_haritasi.json (bot sohbete eklenince başlığa göre
kendiliğinden doldurulur) -> eski FUTBOL_TELEGRAM_CHAT_ID (geri dönüş; davranış değişmez). Belirtilmemiş hedefe gönderim yapılmaz.
"""
import json, os, re, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.environ.get("FUTBOL_HOME") or HERE
MAP = os.path.join(HOME, "state", "chat_haritasi.json")

BASLIK = {
    "CANLI": "Canlı Takip Edilen Maçlar",
    "GUNLUK": "Günlük Belirlenen Maçlar",
    "SS": "SS Alınacak Maçlar",
    "UYE": "Futbol Analiz - Üye SS ve Canlı Maç",
}
UYARI = "Yasal uyarı: Yasa dışı bahis suçtur. Bu {t} bahis tavsiyesi vermez; yalnızca maç analizleri paylaşır."


def uyari_metni(grup):
    return UYARI.format(t="grup" if grup else "kanal")


def _norm(s):
    s = (s or "").replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    s = s.replace("ç", "c").replace("ğ", "g").replace("ö", "o").replace("ş", "s").replace("ü", "u")
    return re.sub(r"[^a-z0-9]", "", s)


def _env(ad):
    v = (os.environ.get(ad) or "").strip()
    if v:
        return v
    try:                                   # zamanlanmış görevde kullanıcı değişkeni yoksa kayıt defteri (değer asla yazdırılmaz)
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return str(winreg.QueryValueEx(k, ad)[0]).strip()
    except Exception:
        return ""


def _yukle():
    try:
        return json.load(open(MAP, encoding="utf-8"))
    except Exception:
        return {}


def _kaydet(d):
    os.makedirs(os.path.dirname(MAP), exist_ok=True)
    tmp = MAP + ".tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, MAP)


def ayarli_mi(ad):
    """Bu hedef için özel bir sohbet tanımlı mı (geri dönüş hariç)?"""
    return bool(_env("FUTBOL_CHAT_" + ad) or (_yukle().get("hedef") or {}).get(ad))


def chat(ad):
    """Hedef sohbet kimliği (str). Özel hedef yoksa eski FUTBOL_TELEGRAM_CHAT_ID."""
    return _env("FUTBOL_CHAT_" + ad) or str((_yukle().get("hedef") or {}).get(ad) or "") or _env("FUTBOL_TELEGRAM_CHAT_ID")


def grup_mu(ad):
    return ad == "UYE"


def ad_bul(baslik):
    n = _norm(baslik)
    if not n:
        return None
    for ad, b in BASLIK.items():
        if _norm(b) in n or n in _norm(b) and len(n) > 8:
            return ad
    return None


def kayit(chat_obj):
    """Telegram 'chat' nesnesinden başlığa göre hedefi öğrenir. Döndürür: hedef adı ya da None."""
    ad = ad_bul(chat_obj.get("title"))
    if not ad:
        return None
    d = _yukle(); h = d.setdefault("hedef", {})
    if str(h.get(ad)) != str(chat_obj["id"]):
        h[ad] = chat_obj["id"]; _kaydet(d)
    return ad


def _api(tok, yontem, **kw):
    try:
        r = urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{tok}/{yontem}",
                                   data=urllib.parse.urlencode(kw).encode()), timeout=30)
        return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"ok": False, "error_code": e.code, "description": ""}
    except Exception as e:
        return {"ok": False, "description": type(e).__name__}


def uyari_kur(tok, ad, chat_id, log=print):
    """Açıklamaya yasal uyarıyı yazar, uyarı mesajını gönderip en üste sabitler (bir kez; yetki yoksa sonra yeniden denenir)."""
    d = _yukle(); k = d.setdefault("uyari", {})
    if str(chat_id) in k and k[str(chat_id)].get("sabit"):
        return True
    metin = uyari_metni(grup_mu(ad))
    kk = k.setdefault(str(chat_id), {})
    r = _api(tok, "setChatDescription", chat_id=chat_id, description=metin)
    kk["aciklama"] = bool(r.get("ok")) or "not modified" in str(r.get("description", "")).lower()
    if not kk["aciklama"]:
        log(f"açıklama yazılamadı ({ad}): {r.get('error_code')} {str(r.get('description'))[:80]}")
    mid = kk.get("mid")
    if not mid:
        r = _api(tok, "sendMessage", chat_id=chat_id, text=metin, disable_notification="true")
        if r.get("ok"):
            mid = kk["mid"] = r["result"]["message_id"]
        else:
            log(f"uyarı gönderilemedi ({ad}): {r.get('error_code')} {str(r.get('description'))[:80]}")
    if mid:
        r = _api(tok, "pinChatMessage", chat_id=chat_id, message_id=mid, disable_notification="true")
        kk["sabit"] = bool(r.get("ok"))
        if not kk["sabit"]:
            log(f"uyarı sabitlenemedi ({ad}): {r.get('error_code')} {str(r.get('description'))[:80]}")
    _kaydet(d)
    return bool(kk.get("sabit"))


# ------------------------------------------------------------------ otomatik temizlik (yalnızca CANLI/GUNLUK/SS kanalları; UYE grubu ve sabit uyarı hariç)
GUNLUK_LOG = os.path.join(HOME, "state", "kanal_mesajlari.jsonl")
TEMIZ_SN = 47 * 3600          # Telegram deleteMessage 48 saatten eski mesajlarda çalışmaz
KANALLAR = ("CANLI", "GUNLUK", "SS")


def mesaj_kaydet(ad, chat_id, message_id):
    """Bot bu kanallardan birine mesaj gönderince çağrılır (kanal tanımlı olmalı; UYE ve eski kanal kaydedilmez)."""
    if ad not in KANALLAR or not message_id or not ayarli_mi(ad):
        return
    try:
        import time
        os.makedirs(os.path.dirname(GUNLUK_LOG), exist_ok=True)
        with open(GUNLUK_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"chat": chat_id, "mid": message_id, "ts": int(time.time())}) + "\n")
    except Exception:
        pass


def temizle(tok, log=print):
    """47 saati dolan kanal mesajlarını siler. Sabit yasal uyarı ve üye grubu asla silinmez. Döndürür: silinen sayısı."""
    import time
    try:
        satirlar = open(GUNLUK_LOG, encoding="utf-8").read().splitlines()
    except Exception:
        return 0
    d = _yukle()
    korunan = {(str(c), (v or {}).get("mid")) for c, v in (d.get("uyari") or {}).items()}
    izinli = {str(chat(a)) for a in KANALLAR if ayarli_mi(a)}
    simdi = time.time(); kalan = []; silinen = 0
    for s in satirlar:
        try:
            k = json.loads(s)
        except Exception:
            continue
        if (str(k["chat"]), k["mid"]) in korunan or str(k["chat"]) not in izinli:
            continue
        if simdi - k["ts"] < TEMIZ_SN:
            kalan.append(s); continue
        if simdi - k["ts"] > 47.9 * 3600:         # silinemeyecek kadar eski: kaydı bırak
            continue
        r = _api(tok, "deleteMessage", chat_id=k["chat"], message_id=k["mid"])
        if r.get("ok") or "not found" in str(r.get("description", "")).lower():
            silinen += 1
        elif r.get("error_code") == 429:
            kalan.append(s); break
        else:
            log(f"silinemedi ({k['chat']}/{k['mid']}): {r.get('error_code')} {str(r.get('description'))[:60]}")
    tmp = GUNLUK_LOG + ".tmp"
    open(tmp, "w", encoding="utf-8").write("".join(x + "\n" for x in kalan))
    os.replace(tmp, GUNLUK_LOG)
    if silinen:
        log(f"temizlik: {silinen} eski kanal mesajı silindi")
    return silinen
