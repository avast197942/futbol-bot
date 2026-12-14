"""⚽ Telegram hedef sohbetleri (yönlendirme) ve sabit yasal uyarı. Yalnızca standart kütüphane; gizli bilgi içermez.

Hedefler (tek forum grubundaki konular; eski ayrı kanal/grup kurulumu geriye uyumlu olarak çalışmaya devam eder):
  GUNLUK   -> 📅 Günlük Maç Tahminleri   (günlük/hafta sonu/ŞL raporları)
  IY05     -> 📊 İ.Y 0.5 Alt/Üst
  IYKORNER -> 🚩 İ.Y Korner Tahmini
  IYMS     -> 🎯 İlk Yarı MS
  MS       -> ⚽ MS (Maç Sonucu)
  KG       -> 🤝 KG Var/Yok
  CANLI    -> 🔴 Canlı Tahmin             (canlı tarayıcı uyarıları)
  SONUC    -> 📋 Günlük Sonuç Raporu
  SS       -> 📸 SS Alınacak Maçlar       (günlük listeden ekran görüntüsü alınacak maçlar)
  UYE      -> 💬 Üye SS ve Sohbet         (üyeler SS yazar/gönderir; bot orada cevaplar; açık konu)

Sohbet kimliği şu sırayla bulunur: ortam değişkeni FUTBOL_CHAT_<AD> -> state/chat_haritasi.json (bot sohbete eklenince başlığa göre
kendiliğinden doldurulur) -> eski FUTBOL_TELEGRAM_CHAT_ID (geri dönüş; davranış değişmez). Belirtilmemiş hedefe gönderim yapılmaz.
"""
import json, os, re, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.environ.get("FUTBOL_HOME") or HERE
MAP = os.path.join(HOME, "state", "chat_haritasi.json")

BASLIK = {
    "GUNLUK": "Günlük Maç Tahminleri",
    "IY05": "İ.Y 0.5 Alt/Üst",
    "IYKORNER": "İ.Y Korner Tahmini",
    "IYMS": "İlk Yarı MS",
    "MS": "MS (Maç Sonucu)",
    "KG": "KG Var/Yok",
    "CANLI": "Canlı Tahmin",
    "SONUC": "Günlük Sonuç Raporu",
    "SS": "SS Alınacak Maçlar",
    "UYE": "Üye SS ve Sohbet",
}
# Eski ayrı kanal/grup başlıkları (geriye uyum: başlığa göre kimlik öğrenme ve üye grubu ayrımı bozulmasın)
ESKI_BASLIK = {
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
    """Haritayı yazar. Windows'ta başka bir süreç (ör. çalışan dinleyici) MAP'i açık tutuyorsa os.replace
    PermissionError ([WinError 5]) verebilir; bu yüzden kısa aralıklarla yeniden denenir, son çare MAP'e doğrudan yazılır."""
    import time
    os.makedirs(os.path.dirname(MAP), exist_ok=True)
    tmp = MAP + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    for deneme in range(10):
        try:
            os.replace(tmp, MAP)
            return
        except PermissionError:
            time.sleep(0.2)
    with open(MAP, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    try:
        os.remove(tmp)
    except OSError:
        pass


def forum():
    """Tek forum grubu kuruluysa {"chat": id, "konu": {"CANLI": tid, ...}}, yoksa {}."""
    f = _yukle().get("forum") or {}
    return f if f.get("chat") and f.get("konu") else {}


def konu(ad, chat_id=None):
    """Hedefin forum konu kimliği (yalnızca sohbet forum grubuysa; kanal/eski hedefte None)."""
    f = forum()
    if not f or ad not in f["konu"]:
        return None
    if chat_id is not None and str(chat_id) != str(f["chat"]):
        return None
    return f["konu"][ad]


PAZAR_KONULARI = ("IY05", "IYKORNER", "IYMS", "MS", "KG")      # yönetici SS'inin yalnız o pazara göre analiz edildiği konular


def konu_anahtari(thread_id, chat_id=None):
    """Forum konu kimliği -> konu anahtarı (GUNLUK, IY05, ... UYE); bilinmeyen konu / Genel konu / forum dışı sohbet için None."""
    f = forum()
    if not f or thread_id is None:
        return None
    if chat_id is not None and str(chat_id) != str(f["chat"]):
        return None
    for ad, tid in f["konu"].items():
        if str(tid) == str(thread_id):
            return ad
    return None


def ayarli_mi(ad):
    """Bu hedef için özel bir sohbet/konu tanımlı mı (eski kanal geri dönüşü hariç)?"""
    return bool(_env("FUTBOL_CHAT_" + ad) or (_yukle().get("hedef") or {}).get(ad) or konu(ad))


def chat(ad):
    """Hedef sohbet kimliği (str): ortam değişkeni -> kanal haritası -> forum grubu -> eski FUTBOL_TELEGRAM_CHAT_ID."""
    f = forum()
    return (_env("FUTBOL_CHAT_" + ad) or str((_yukle().get("hedef") or {}).get(ad) or "")
            or (str(f["chat"]) if f and ad in f["konu"] else "") or _env("FUTBOL_TELEGRAM_CHAT_ID"))


def ekle_konu(govde, ad, chat_id):
    """sendMessage gövdesine (dict) forum konusunu ekler (hedef forum grubundaysa)."""
    t = konu(ad, chat_id)
    if t:
        govde["message_thread_id"] = t
    return govde


def grup_mu(ad):
    return ad == "UYE"


def ad_bul(baslik):
    n = _norm(baslik)
    if not n:
        return None
    for ad, b in BASLIK.items():
        if _norm(b) in n or n in _norm(b) and len(n) > 8:
            return ad
    for ad, b in ESKI_BASLIK.items():
        if _norm(b) in n or n in _norm(b) and len(n) > 8:
            return ad
    return None


def _uye_baslik_mi(baslik):
    """Başlık üye sohbetine mi ait (yeni 'Üye SS ve Sohbet' ya da eski 'Futbol Analiz - Üye SS ve Canlı Maç')?"""
    n = _norm(baslik)
    return bool(n) and n in (_norm(BASLIK["UYE"]), _norm(ESKI_BASLIK["UYE"]))


def kayit(chat_obj):
    """Telegram 'chat' nesnesinden başlığa göre hedefi öğrenir. Döndürür: hedef adı ya da None."""
    ad = ad_bul(chat_obj.get("title"))
    if not ad:
        return None
    if chat_obj.get("type") != "channel" and not _uye_baslik_mi(chat_obj.get("title")):
        return None            # kanal dışındaki gruplar forum akışıyla (forum_kur) işlenir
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


# ------------------------------------------------------------------ otomatik temizlik (UYE hariç tüm hedef kanallar/konular; UYE grubu/konusu ve sabit uyarı hariç)
GUNLUK_LOG = os.path.join(HOME, "state", "kanal_mesajlari.jsonl")
TEMIZ_SN = 47 * 3600          # Telegram deleteMessage 48 saatten eski mesajlarda çalışmaz
KANALLAR = ("GUNLUK", "IY05", "IYKORNER", "IYMS", "MS", "KG", "CANLI", "SONUC", "SS")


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
    korunan |= {(str((d.get("forum") or {}).get("chat")), v) for v in (d.get("forum_sabit") or {}).values()}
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


# ------------------------------------------------------------------ tek forum grubu (forex botundaki gibi: konular)
KONULAR = [("GUNLUK", "📅 Günlük Maç Tahminleri", True), ("IY05", "📊 İ.Y 0.5 Alt/Üst", True),
           ("IYKORNER", "🚩 İ.Y Korner Tahmini", True), ("IYMS", "🎯 İlk Yarı MS", True),
           ("MS", "⚽ MS (Maç Sonucu)", True), ("KG", "🤝 KG Var/Yok", True),
           ("CANLI", "🔴 Canlı Tahmin", True), ("SONUC", "📋 Günlük Sonuç Raporu", True),
           ("SS", "📸 SS Alınacak Maçlar", True), ("UYE", "💬 Üye SS ve Sohbet", False)]   # (ad, konu adı, yalnız yöneticiye açık)


def gorulen(chat_obj, log=print):
    """Bota ulaşan her kanal/grup bilgisini (id, başlık, tür) bir kez kaydeder; teşhis içindir."""
    if not chat_obj or chat_obj.get("type") == "private":
        return
    d = _yukle(); g = d.setdefault("gorulen", {})
    k = str(chat_obj["id"])
    if k not in g:
        g[k] = {"baslik": chat_obj.get("title"), "tur": chat_obj.get("type"), "forum": chat_obj.get("is_forum")}
        _kaydet(d)
        log(f"yeni sohbet görüldü: {chat_obj.get('type')} '{chat_obj.get('title')}' ({chat_obj['id']}) forum={chat_obj.get('is_forum')}")


def forum_aday(chat_obj):
    """Adı 'futbol' içeren grup/süpergrup forum adayıdır; kaydeder. Döndürür: aday kimliği ya da None."""
    if chat_obj.get("type") not in ("group", "supergroup"):
        return None
    if "futbol" not in _norm(chat_obj.get("title")) or _uye_baslik_mi(chat_obj.get("title")):
        return None
    d = _yukle()
    if (d.get("forum") or {}).get("chat") == chat_obj["id"] and forum() and all(a in forum()["konu"] for a, _n, _k in KONULAR):
        return None                                  # kurulu ve tüm konular mevcut; eksik (yeni) konu varsa kurulum yeniden denenir
    if d.get("aday") != chat_obj["id"]:
        d["aday"] = chat_obj["id"]; _kaydet(d)
    return chat_obj["id"]


def forum_kur(tok, chat_id, log=print):
    """Grup hazırsa: açıklamaya yasal uyarı, KONULAR listesindeki konular (UYE hariç yalnız yöneticiye açık), her konuda ve grupta sabit uyarı.
    Daha önce kurulmuş forumda eksik (yeni eklenen) konular açılır; mevcut konular korunur. Kısmi ilerleme kaydedilir.
    Eksik koşul varsa neyin eksik olduğunu state'e ('forum_durum') ve loga yazar; hiçbir şey değiştirmez. Döndürür: kuruldu mu."""
    d = _yukle()
    if forum() and str(forum()["chat"]) == str(chat_id) and all(a in forum()["konu"] and (d.get("forum_sabit") or {}).get(a) for a, _n, _k in KONULAR):
        return True

    def eksik(m):
        d2 = _yukle()
        if d2.get("forum_durum") != m:             # aynı sebebi her denemede tekrar yazma
            d2["forum_durum"] = m; _kaydet(d2); log("forum kurulamadı: " + m)
        return False

    c = _api(tok, "getChat", chat_id=chat_id)
    if not c.get("ok"):
        return eksik(f"getChat hatası {c.get('error_code')} {str(c.get('description'))[:60]}")
    c = c["result"]
    if c.get("type") != "supergroup" or not c.get("is_forum"):
        return eksik("grupta 'Konular' (forum) kapalı; Grup ayarları > Konular açılmalı")
    me = _api(tok, "getMe")["result"]["id"]
    m = _api(tok, "getChatMember", chat_id=chat_id, user_id=me)
    m = m.get("result") or {}
    if m.get("status") != "administrator":
        return eksik("bot yönetici değil")
    yok = [x for x in ("can_manage_topics", "can_pin_messages", "can_change_info", "can_delete_messages") if not m.get(x)]
    if yok:
        return eksik("bot yöneticisinde eksik yetki: " + ", ".join(yok))
    d = _yukle(); f = d.setdefault("forum", {"chat": chat_id, "konu": {}})
    if f.get("chat") != chat_id:
        f.clear(); f.update({"chat": chat_id, "konu": {}}); d["forum_sabit"] = {}
    sb = d.setdefault("forum_sabit", {})
    metin = uyari_metni(True)
    r = _api(tok, "setChatDescription", chat_id=chat_id, description=metin)
    if not r.get("ok") and "not modified" not in str(r.get("description", "")).lower():
        log(f"grup açıklaması yazılamadı: {r.get('error_code')} {str(r.get('description'))[:60]}")
    for ad, konu_adi, kapali in KONULAR:
        if ad not in f["konu"]:
            r = _api(tok, "createForumTopic", chat_id=chat_id, name=konu_adi)
            if r.get("error_code") == 429:          # çok hızlı istek: retry_after kadar bekle, bu konuyu bir kez daha dene
                import time
                bekle = min(float((r.get("parameters") or {}).get("retry_after") or 5) + 1, 60)
                log(f"Telegram 429 ({konu_adi}); {bekle:.0f} sn beklenip yeniden denenecek")
                time.sleep(bekle)
                r = _api(tok, "createForumTopic", chat_id=chat_id, name=konu_adi)
            if not r.get("ok"):
                _kaydet(d); return eksik(f"konu açılamadı ({konu_adi}): {r.get('error_code')} {str(r.get('description'))[:60]}")
            f["konu"][ad] = r["result"]["message_thread_id"]; _kaydet(d)
        if not sb.get(ad):
            r = _api(tok, "sendMessage", chat_id=chat_id, message_thread_id=f["konu"][ad], text=metin, disable_notification="true")
            if r.get("ok"):
                p = _api(tok, "pinChatMessage", chat_id=chat_id, message_id=r["result"]["message_id"], disable_notification="true")
                if p.get("ok"):
                    sb[ad] = r["result"]["message_id"]
                    if kapali:
                        _api(tok, "closeForumTopic", chat_id=chat_id, message_thread_id=f["konu"][ad])   # yalnız yöneticiler (bot dahil) yazar
                else:
                    log(f"konuda sabitlenemedi ({ad}): {p.get('error_code')} {str(p.get('description'))[:60]}")
            else:
                log(f"konuya uyarı gönderilemedi ({ad}): {r.get('error_code')} {str(r.get('description'))[:60]}")
            _kaydet(d)
    if not sb.get("GRUP"):
        r = _api(tok, "sendMessage", chat_id=chat_id, text=metin, disable_notification="true")
        if r.get("ok") and _api(tok, "pinChatMessage", chat_id=chat_id, message_id=r["result"]["message_id"], disable_notification="true").get("ok"):
            sb["GRUP"] = r["result"]["message_id"]
        _kaydet(d)
    d = _yukle(); d.pop("forum_durum", None); d.pop("aday", None); _kaydet(d)
    ok = all(sb.get(a) for a, _n, _k in KONULAR)
    if ok:
        log(f"forum hazır: sohbet {chat_id}; konular " + ", ".join(f"{a}={t}" for a, t in f["konu"].items()))
    return ok
