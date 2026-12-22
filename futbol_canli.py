"""⚽ Canlı maç tarayıcı (ücretsiz; Grok kotası 0; yalnızca standart kütüphane + futbol_lib yardımcıları).
Cumartesi ve Pazar 15:00 TSİ'den sonra (gece 02:00'ye kadar) birkaç dakikada bir canlı maçları tarar ve eşiği geçenleri
FUTBOL ANALİZ kanalına AÇIKLAMASIZ tek satır olarak gönderir:
  (a) İlk yarı sürerken 0-0 olan maçlarda İY 0.5 ÜST adayı  (dk 18-32)
  (b) İlk yarısı 0-0 biten maçlarda 2. yarı 0.5 ÜST adayı  (devre arası veya dk 46-55, skor hâlâ 0-0)
Kaynaklar (PC'den erişim 21.11.2026'da sınandı):
  - Maçkolik canlı veri  vd.mackolik.com/livedata  : ~1000 maç; durum, dakika, skor, İY skoru (geniş kapsam)
  - Maçkolik maç istatistiği  arsiv.mackolik.com/AjaxHandlers/MatchHandler.aspx?command=rbStats : şut, isabetli şut, korner, topa sahip olma
  - iddaa canlı bülten  sportsbookv2.iddaa.com/sportsbook/events?st=1&type=1 + /sportsbook/event/<id> : canlı skor/dakika/korner ve CANLI ORANLAR (Alt/Üst)
  - iddaa maç önü bülten (type=0): maç önü İY 0.5 ve MS 2.5 Alt/Üst oranları (oran değişimi için anlık görüntü state'e yazılır)
Model (şeffaf): oranlardan marjı ayıklanmış olasılık -> Poisson gol beklentisi (λ). Canlı Alt/Üst oranı varsa kalan gol beklentisi
doğrudan canlı orandan; yoksa maç önü orandan (yoksa lig ortalaması 2,7) dakika payıyla. İstatistik temposu (isabetli şut, şut, korner)
λ'yı en çok ±%40 (canlı oran varken yarısı) düzeltir. Canlı oranın maç önüne göre gol beklentisini düşürmesi/yükseltmesi güveni etkiler.
Bu eşikler geçmiş canlı veriyle SINANMAMIŞTIR; gönderilen her uyarı state'e yazılır, sonuçla ölçülecektir. Bahis tavsiyesi değildir.
Kullanım:
  futbol_canli.py tara [--dry-run] [--no-telegram] [--zorla] [--hepsi]     tek tarama (--zorla: saat/gün sınırı yok; --hepsi: tüm adayları yazdır)
  futbol_canli.py dongu [--dry-run] [--no-telegram]                       15:00-02:00 hafta sonu döngüsü (3 dk); tek kopya (kilit)
  futbol_canli.py karne [--gun 2026-11-21] [--telegram] [--dry-run]        gönderilen uyarıların sonucu (tuttu/tutmadı); --telegram: canlı konulara karne
"""
import json, math, os, re, socket, sys, time, difflib, urllib.parse, urllib.request
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def env_yukle():
    """Zamanlanmış görevde kullanıcı ortam değişkeni yoksa kayıt defterinden okur (değerler asla yazdırılmaz)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            for n in ("FUTBOL_TELEGRAM_BOT_TOKEN", "FUTBOL_TELEGRAM_CHAT_ID", "LITELLM_MASTER_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
                if not os.environ.get(n):
                    try:
                        os.environ[n] = str(winreg.QueryValueEx(k, n)[0])
                    except OSError:
                        pass
    except Exception:
        pass


env_yukle()
import futbol_lib as F

LOGN = "futbol_canli"
STATE_D = os.path.join(F.HOME, "state")
PRE_P = os.path.join(STATE_D, "canli_mac_onu.json")
COMP_P = os.path.join(STATE_D, "iddaa_ligler.json")
TG_CHAT_DEFAULT = ""  # yalnızca FUTBOL_TELEGRAM_CHAT_ID ortam değişkeni kullanılır
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
MK_LIVE = "https://vd.mackolik.com/livedata?group=0"
MK_DATE = "https://vd.mackolik.com/livedata?date={}"
MK_STATS = "https://arsiv.mackolik.com/AjaxHandlers/MatchHandler.aspx?command=rbStats&id={}"
ID_LIVE = "https://sportsbookv2.iddaa.com/sportsbook/events?st=1&type=1&version=0"
ID_PRE = "https://sportsbookv2.iddaa.com/sportsbook/events?st=1&type=0&version=0"
ID_EVENT = "https://sportsbookv2.iddaa.com/sportsbook/event/{}"
ID_COMP = "https://sportsbookv2.iddaa.com/sportsbook/competitions"
KILIT_PORT = 47241
ARALIK_SN = 180
LIG_ORT = 2.7            # maç başı ortalama gol (oran yoksa)
PAY1 = 0.44              # gollerin ilk yarı payı (genel futbol istatistiği)
# eşikler (kalibre edilmedi; ilk haftalarda sonuçla ölçülecek)
# Ortalama bir maçta (λ≈2,7) dk 18'de 0-0 iken İY gol olasılığı ~%52, devre arası 0-0'da 2. yarı gol olasılığı ~%75'tir;
# eşikler bunun ÜSTÜNDE tutuldu ki yalnızca ortalamadan belirgin gollü görünen maçlar gönderilsin.
IY_DK = (18, 32)
IY_YUKSEK, IY_DUSUK, IY_ORANSIZ = 0.63, 0.55, 0.60
Y2_DK_MAX = 55
Y2_YUKSEK, Y2_DUSUK, Y2_ORANSIZ = 0.84, 0.78, 0.80
# Canlı İ.Y 1.5 ve MS 2.5 Alt/Üst konuları (17.12.2026; eşikler kalibre edilmedi, karne ile ölçülecek)
AU_IY15_DK = (10, 40)     # İY 1.5: ilk yarı bu dakikalar arasında
AU_MS25_DK = (15, 80)     # MS 2.5: dk 15'ten 80'e kadar (devre arası dahil)
AU_UST_YUKSEK, AU_UST_DUSUK = 0.68, 0.60    # ÜST uyarısı için gereken olasılık
AU_ALT_YUKSEK, AU_ALT_DUSUK = 0.80, 0.72    # ALT uyarısı (kalan sürede gol gelmemesi) için gereken olasılık
MAX_SATIR = 10           # bir taramada en çok kaç uyarı
MAX_DETAY = 80           # bir taramada en çok kaç maçın istatistik/oran ayrıntısı çekilir
HARIC = re.compile(r"\((K|U\d\d|E)\)|\bU-?(1[5-9]|2[0-3])\b|kad[ıi]n|women|wom\.|\bII\b|\bB\b$|reserve|rezerv|gen[çc]ler|youth|junior|"
                   r"haz[ıi]rl[ıi]k|friendl|basketbol|basketball|bnxt|euroleague|nba\b|voleybol|hentbol|futsal|plaj|esoccer|e-futbol|simul", re.I)


def log(m):
    F.log(F.redact(m), LOGN)


def http(url, timeout=25, ref=None, js=True):
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    if ref:
        h["Referer"] = ref
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout).read()
    return json.loads(raw.decode("utf-8")) if js else raw.decode("utf-8", "ignore")


def now():
    return F.now()


def aktif_mi(t):
    """Cumartesi/Pazar 15:00 - 02:00 (gece yarısını geçen kısım dahil)."""
    wd, h = t.weekday(), t.hour
    if wd in (5, 6) and h >= 15:
        return True
    if wd in (6, 0) and h < 2:
        return True
    return False


# ------------------------------------------------------------------ yardımcılar
def nk(s):
    s = F.fold(s or "").lower()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    stop = {"fc", "fk", "sk", "cf", "ac", "sc", "afc", "cd", "club", "de", "as", "us", "ss", "jk", "if", "bk", "kv", "sv", "united", "city"}
    t = [w for w in s.split() if w not in stop]
    return " ".join(t) if t else s.strip()


def benzer(a, b):
    a, b = nk(a), nk(b)
    if not a or not b:
        return 0.0
    if a == b or a in b or b in a:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def p_over(o_alt, o_ust):
    try:
        a, u = float(o_alt), float(o_ust)
    except Exception:
        return None
    if a <= 1.01 or u <= 1.01:
        return None
    return (1 / u) / (1 / u + 1 / a)


def pois_ge(lam, k):
    """P(N >= k), N ~ Poisson(lam)."""
    if k <= 0:
        return 1.0
    s, term = 0.0, math.exp(-lam)
    for i in range(k):
        s += term
        term *= lam / (i + 1)
    return max(0.0, 1.0 - s)


def lam_coz(p, k):
    """P(N>=k)=p olacak λ (ikiye bölme)."""
    if p is None or not (0.01 < p < 0.99):
        return None
    lo, hi = 0.001, 12.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if pois_ge(mid, k) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def paylar(t, devre):
    """Dakika t'den sonra kalan gol payı: (ilk yarı payı, ikinci yarı payı) - toplam maç λ'sının kesri. Uzatma dakikaları dahil."""
    if devre == 1:
        w1 = max(0.0, 47 - t) / 47 * PAY1
        w2 = 1 - PAY1
    elif devre == "IY":
        w1, w2 = 0.0, 1 - PAY1
    else:
        w1 = 0.0
        w2 = max(0.0, 94 - max(t, 46)) / 48 * (1 - PAY1)
    return w1, w2


# ------------------------------------------------------------------ iddaa
def iddaa_ligler():
    d = F.jload(COMP_P, {}) or {}
    if d.get("_ts", 0) > time.time() - 86400 and d.get("m"):
        return d["m"]
    try:
        r = http(ID_COMP, ref="https://www.iddaa.com/")
        m = {str(c["i"]): c.get("n") for c in r.get("data", [])}
        F.jsave(COMP_P, {"_ts": time.time(), "m": m})
        return m
    except Exception as e:
        log("iddaa lig listesi alınamadı: " + type(e).__name__)
        return d.get("m", {})


def pre_oranlar(ev):
    o = {}
    for m in ev.get("m", []):
        st, sov = m.get("st"), str(m.get("sov") or "")
        od = {x.get("n"): x.get("odd") for x in m.get("o", [])}
        if st == 60 and sov == "0.5":
            o["iy05"] = p_over(od.get("Alt"), od.get("Üst")); o["iy05_ust"] = od.get("Üst")
        elif st == 101 and sov in ("1.5", "2.5", "3.5"):
            o["ms" + sov.replace(".", "")] = p_over(od.get("Alt"), od.get("Üst"))
            if sov == "2.5":
                o["ms25_ust"] = od.get("Üst")
    return o


def mac_onu_guncelle(zorla=False):
    """iddaa maç önü bülteninden İY 0.5 / MS Alt-Üst olasılıklarını anlık görüntü olarak saklar (20 dk'da bir)."""
    st = F.jload(PRE_P, {}) or {}
    if not zorla and st.get("_ts", 0) > time.time() - 1200:
        return st
    try:
        r = http(ID_PRE, timeout=60, ref="https://www.iddaa.com/")
    except Exception as e:
        log("iddaa maç önü bülteni alınamadı: " + type(e).__name__)
        return st
    evs = st.get("ev", {})
    sinir = time.time() - 2 * 86400
    evs = {k: v for k, v in evs.items() if v.get("d", 0) > sinir}
    n = 0
    for ev in r.get("data", {}).get("events", []):
        if ev.get("sid") != 1:
            continue
        o = pre_oranlar(ev)
        if not o:
            continue
        k = nk(ev.get("hn")) + "|" + nk(ev.get("an"))
        evs[k] = {"d": ev.get("d"), "hn": ev.get("hn"), "an": ev.get("an"), "ci": ev.get("ci"), "o": o, "ts": int(time.time())}
        n += 1
    st = {"_ts": time.time(), "ev": evs}
    F.jsave(PRE_P, st)
    log(f"maç önü oran anlık görüntüsü: {n} maç güncellendi (toplam {len(evs)})")
    return st


def pre_bul(pre, hn, an, d=None):
    evs = pre.get("ev", {})
    k = nk(hn) + "|" + nk(an)
    if k in evs:
        return evs[k]
    best, bs = None, 0
    for v in evs.values():
        if d and v.get("d") and abs(v["d"] - d) > 3 * 3600:
            continue
        s = min(benzer(hn, v["hn"]), benzer(an, v["an"]))
        if s > bs:
            best, bs = v, s
    return best if bs >= 0.72 else None


def canli_oran(eid):
    """iddaa canlı maç ayrıntısı -> [(çizgi, p_üst)] tam maç toplam gol Alt/Üst (st=14) + İY toplam gol çizgileri varsa."""
    try:
        d = http(ID_EVENT.format(eid), ref="https://www.iddaa.com/").get("data") or {}
    except Exception:
        return None
    out = []
    for m in d.get("m", []):
        if m.get("st") != 14 or m.get("s") not in (None, 1):
            continue
        od = {x.get("n"): x.get("odd") for x in m.get("o", [])}
        p = p_over(od.get("Alt"), od.get("Üst"))
        if p is None:
            continue
        try:
            out.append((float(m.get("sov")), p, od.get("Üst")))
        except Exception:
            pass
    return out


# ------------------------------------------------------------------ maçkolik
def mk_istatistik(mid):
    try:
        h = http(MK_STATS.format(mid), js=False, ref="https://arsiv.mackolik.com/")
    except Exception:
        return None
    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))
    out = {}
    for ad, k in (("Toplam Şut", "sut"), ("İsabetli Şut", "isabet"), ("Köşe Vuruşu", "korner"), ("Topla Oynama", "topa")):
        m = re.search(r"%?(\d+)\s+" + ad + r"\s+%?(\d+)", txt)
        if m:
            out[k] = (int(m.group(1)), int(m.group(2)))
    return out or None


def dk_coz(s):
    m = re.match(r"\s*(\d+)", str(s or ""))
    return int(m.group(1)) if m else None


# ------------------------------------------------------------------ maç listesi
def canli_maclar():
    """İki kaynağı birleştirir -> liste[dict]."""
    maclar = []
    try:
        mk = http(MK_LIVE, ref="https://arsiv.mackolik.com/")
    except Exception as e:
        log("Maçkolik canlı veri alınamadı: " + type(e).__name__); mk = {"m": []}
    try:
        idd = http(ID_LIVE, ref="https://www.iddaa.com/").get("data") or {}
    except Exception as e:
        log("iddaa canlı bülten alınamadı: " + type(e).__name__); idd = {}
    ligler = iddaa_ligler()
    ievs = {str(e["i"]): e for e in idd.get("events", []) if e.get("sid") == 1}
    isc = idd.get("sc") or {}
    idd_live = []
    for i, s in isc.items():
        e = ievs.get(str(i))
        if not e or s.get("sid", 1) != 1:
            continue
        per = {2: 1, 4: "IY", 3: 2}.get(s.get("s"))
        if per is None:
            continue
        idd_live.append({"iid": int(i), "hn": e["hn"], "an": e["an"], "d": e.get("d"), "per": per, "dk": s.get("min"),
                         "g": (s["ht"].get("r", 0), s["at"].get("r", 0)), "iy": (s["ht"].get("ht", 0), s["at"].get("ht", 0)),
                         "korner": (s["ht"].get("co", 0), s["at"].get("co", 0)), "kirmizi": (s["ht"].get("rc", 0), s["at"].get("rc", 0)),
                         "lig": ligler.get(str(e.get("ci")), ""), "ci": e.get("ci")})
    kullanildi = set()
    for r in mk.get("m", []):
        try:
            durum = r[5]
            if durum not in (1, 2, 3):
                continue
            lig = f"{r[36][1]} {r[36][3]}".strip()
            if HARIC.search(r[2] + " " + r[4] + " " + lig):
                continue
            gh, ga = int(r[12] or 0), int(r[13] or 0)
            if gh + ga > 12:
                continue  # futbol dışı
            per = {1: 1, 2: "IY", 3: 2}[durum]
            dk = 45 if per == "IY" else dk_coz(r[6])
            iy = r[7]
            m = {"mkid": r[0], "hn": r[2], "an": r[4], "lig": lig, "per": per, "dk": dk, "g": (gh, ga),
                 "iy": tuple(int(x) for x in iy.split("-")) if re.fullmatch(r"\d+-\d+", iy or "") else ((gh, ga) if per == "IY" else None),
                 "saat": r[16], "tarih": r[35]}
            # iddaa eşleşmesi
            best, bs = None, 0
            for il in idd_live:
                if il["iid"] in kullanildi:
                    continue
                s = min(benzer(m["hn"], il["hn"]), benzer(m["an"], il["an"]))
                if s > bs:
                    best, bs = il, s
            if best and bs >= 0.6 and best["g"] == m["g"]:
                kullanildi.add(best["iid"])
                m.update({"iid": best["iid"], "d": best["d"], "korner_i": best["korner"], "kirmizi": best["kirmizi"], "ihn": best["hn"], "ian": best["an"]})
                if best["dk"]:
                    m["dk"] = best["dk"] if per != "IY" else 45
            maclar.append(m)
        except Exception:
            continue
    for il in idd_live:
        if il["iid"] in kullanildi or HARIC.search(il["hn"] + " " + il["an"] + " " + (il["lig"] or "")):
            continue
        maclar.append({"iid": il["iid"], "hn": il["hn"], "an": il["an"], "ihn": il["hn"], "ian": il["an"], "lig": il["lig"], "per": il["per"],
                       "dk": il["dk"] if il["per"] != "IY" else 45, "g": il["g"], "iy": il["iy"] if il["per"] != 1 else None,
                       "korner_i": il["korner"], "kirmizi": il["kirmizi"], "d": il["d"]})
    return maclar


def aday_turu(m):
    g = m["g"]
    if os.environ.get("FUTBOL_CANLI_TEST") == "1":   # yalnızca deneme: skor/dakika şartı yok
        return "iy05" if m["per"] == 1 else "y2"
    if g != (0, 0) or m.get("dk") is None:
        return None
    if m["per"] == 1 and IY_DK[0] <= m["dk"] <= IY_DK[1]:
        return "iy05"
    if m["per"] == "IY":
        return "y2"
    if m["per"] == 2 and m.get("iy") in ((0, 0), None) and m["dk"] <= Y2_DK_MAX:
        return "y2"
    return None


# ------------------------------------------------------------------ değerlendirme
def tempo_carpani(ist, korner_i, dk, oranli):
    """İstatistik temposu -> λ çarpanı. Taban: maç başına ~24 şut, ~8,5 isabetli şut, ~10 korner (iki takım toplam)."""
    if not dk or dk < 5:
        return 1.0, None
    oranlar, w = [], []
    ist = ist or {}
    for k, taban, ag in (("isabet", 8.5, 0.5), ("sut", 24.0, 0.3), ("korner", 10.0, 0.2)):
        v = ist.get(k)
        if v is None and k == "korner" and korner_i:
            v = korner_i
        if v is None:
            continue
        gozlenen = v[0] + v[1]
        bek = taban / 90 * dk
        oranlar.append((gozlenen + taban / 90 * 10) / (bek + taban / 90 * 10)); w.append(ag)
    if not oranlar:
        return 1.0, None
    idx = sum(o * a for o, a in zip(oranlar, w)) / sum(w)
    c = max(0.7, min(1.4, 1 + 0.35 * (idx - 1)))
    if oranli:
        c = 1 + 0.5 * (c - 1)
    return c, idx


def degerlendir(m, tur, pre):
    dk = m["dk"] or 45
    devre = 1 if tur == "iy05" else ("IY" if m["per"] == "IY" else 2)
    w1, w2 = paylar(dk, devre)
    # maç önü λ
    pe = pre_bul(pre, m.get("ihn") or m["hn"], m.get("ian") or m["an"], m.get("d")) if pre else None
    lam_pre, kaynak = None, []
    if pe:
        o = pe.get("o", {})
        adaylar = []
        if o.get("ms25"):
            l = lam_coz(o["ms25"], 3)
            if l: adaylar.append(l)
        if o.get("iy05"):
            l1 = -math.log(max(1e-6, 1 - o["iy05"]))
            adaylar.append(l1 / PAY1)
        if adaylar:
            lam_pre = sum(adaylar) / len(adaylar); kaynak.append("maç önü oran")
    # canlı oran
    lam_live_rem = None
    if m.get("iid"):
        cl = canli_oran(m["iid"])
        if cl:
            g = sum(m["g"])
            sec = min(cl, key=lambda x: abs(x[1] - 0.5))
            k = int(math.floor(sec[0])) + 1 - g
            lam_live_rem = lam_coz(sec[1], k) if k > 0 else None
            if lam_live_rem:
                kaynak.append("canlı oran")
    ist = mk_istatistik(m["mkid"]) if m.get("mkid") else None
    if ist:
        kaynak.append("istatistik")
    oranli = lam_live_rem is not None
    carpan, tempo = tempo_carpani(ist, m.get("korner_i"), dk if devre != "IY" else 45, oranli)
    if lam_live_rem is not None:
        lam_rem = lam_live_rem
    else:
        lam_tot = lam_pre or LIG_ORT
        if tur == "y2":
            lam_tot *= 0.92   # İY 0-0 bitmesi düşük tempoya işaret (oran yoksa küçük düşüş)
        lam_rem = lam_tot * (w1 + w2)
    lam_rem *= carpan
    pay = w1 / (w1 + w2) if tur == "iy05" else 1.0
    if tur == "y2" and devre == 2:
        pay = 1.0
    lam_hedef = lam_rem * pay
    p = 1 - math.exp(-lam_hedef)
    # oran değişimi: canlı kalan beklenti / maç önü beklentinin kalan payı
    degisim = None
    if lam_live_rem is not None and lam_pre:
        bek = lam_pre * (w1 + w2) * (0.92 if tur == "y2" else 1.0)
        degisim = lam_live_rem / bek if bek > 0 else None
    oran_var = oranli or lam_pre is not None
    if tur == "iy05":
        yuksek, dusuk, oransiz = IY_YUKSEK, IY_DUSUK, IY_ORANSIZ
    else:
        yuksek, dusuk, oransiz = Y2_YUKSEK, Y2_DUSUK, Y2_ORANSIZ
    guven = None
    if oran_var:
        if p >= yuksek and (degisim is None or degisim >= 0.95) and (ist or oranli):
            guven = "Yüksek"
        elif p >= dusuk:
            guven = "Düşük"
    elif ist and p >= oransiz:
        guven = "Düşük"
    if m.get("kirmizi") and sum(m["kirmizi"]) and guven == "Yüksek":
        guven = "Düşük"
    return {"p": round(p, 3), "guven": guven, "lam_hedef": round(lam_hedef, 3), "lam_pre": lam_pre and round(lam_pre, 2),
            "lam_live_rem": lam_live_rem and round(lam_live_rem, 2), "degisim": degisim and round(degisim, 2), "tempo": tempo and round(tempo, 2),
            "carpan": round(carpan, 2), "ist": ist, "kaynak": kaynak}


def satir(m, tur, d):
    lig = f" ({m['lig']})" if m.get("lig") else ""
    if tur == "iy05":
        return f"⚽ {m['hn']} - {m['an']}{lig} dk {m['dk']} 0-0 | İY 0.5 ÜST | {d['guven']} güven"
    dk = "İY 0-0" if m["per"] == "IY" else f"İY 0-0, dk {m['dk']} 0-0"
    return f"⚽ {m['hn']} - {m['an']}{lig} {dk} | 2. YARI 0.5 ÜST | {d['guven']} güven"


# ------------------------------------------------------------------ canlı İ.Y 1.5 / MS 2.5 Alt/Üst (FB-8)
def beklenti_hesapla(m, pre):
    """degerlendir() ile AYNI kaynaklar ve formüllerle maç sonuna kadar kalan gol beklentisi (λ) ve ilk yarı payı.
    Mevcut degerlendir() değiştirilmedi; bu işlev yalnızca yeni İY 1.5 / MS 2.5 analizleri içindir."""
    dk = m["dk"] or 45
    devre = 1 if m["per"] == 1 else ("IY" if m["per"] == "IY" else 2)
    w1, w2 = paylar(dk, devre)
    pe = pre_bul(pre, m.get("ihn") or m["hn"], m.get("ian") or m["an"], m.get("d")) if pre else None
    lam_pre, kaynak = None, []
    if pe:
        o = pe.get("o", {})
        adaylar = []
        if o.get("ms25"):
            l = lam_coz(o["ms25"], 3)
            if l: adaylar.append(l)
        if o.get("iy05"):
            l1 = -math.log(max(1e-6, 1 - o["iy05"]))
            adaylar.append(l1 / PAY1)
        if adaylar:
            lam_pre = sum(adaylar) / len(adaylar); kaynak.append("maç önü oran")
    lam_live_rem = None
    if m.get("iid"):
        cl = canli_oran(m["iid"])
        if cl:
            g = sum(m["g"])
            sec = min(cl, key=lambda x: abs(x[1] - 0.5))
            k = int(math.floor(sec[0])) + 1 - g
            lam_live_rem = lam_coz(sec[1], k) if k > 0 else None
            if lam_live_rem:
                kaynak.append("canlı oran")
    ist = mk_istatistik(m["mkid"]) if m.get("mkid") else None
    if ist:
        kaynak.append("istatistik")
    oranli = lam_live_rem is not None
    carpan, tempo = tempo_carpani(ist, m.get("korner_i"), dk if devre != "IY" else 45, oranli)
    lam_rem = lam_live_rem if lam_live_rem is not None else (lam_pre or LIG_ORT) * (w1 + w2)
    lam_rem *= carpan
    degisim = None
    if lam_live_rem is not None and lam_pre:
        bek = lam_pre * (w1 + w2)
        degisim = lam_live_rem / bek if bek > 0 else None
    pay1 = w1 / (w1 + w2) if (w1 + w2) > 0 else 0.0
    return {"lam_rem": lam_rem, "pay1": pay1, "lam_pre": lam_pre, "lam_live_rem": lam_live_rem, "degisim": degisim,
            "tempo": tempo, "ist": ist, "oranli": oranli, "kaynak": kaynak, "devre": devre}


def _au_guven(m, b, p, yon):
    """Yeni alt/üst uyarıları için güven: mevcut canlı eşik mantığına benzer (oran/istatistik desteği, kırmızı kart)."""
    oran_var = b["oranli"] or b["lam_pre"] is not None
    yuksek, dusuk = (AU_UST_YUKSEK, AU_UST_DUSUK) if yon == "ÜST" else (AU_ALT_YUKSEK, AU_ALT_DUSUK)
    guven = None
    if oran_var:
        destek = b["ist"] or b["oranli"]
        deg = b["degisim"]
        uyum = deg is None or (deg >= 0.95 if yon == "ÜST" else deg <= 1.05)
        if p >= yuksek and uyum and destek:
            guven = "Yüksek"
        elif p >= dusuk:
            guven = "Düşük"
    elif b["ist"] and p >= yuksek:
        guven = "Düşük"
    if m.get("kirmizi") and sum(m["kirmizi"]) and guven == "Yüksek":
        guven = "Düşük"
    return guven


def altust_adaylari(m):
    """Maç hangi yeni canlı pazarlar için aday? -> ['iy15', 'ms25'] alt kümesi. Skoru sınıra ulaşmış pazar aday değildir."""
    out = []
    dk = m.get("dk")
    if dk is None or not m.get("g"):
        return out
    if m["per"] == 1 and AU_IY15_DK[0] <= dk <= AU_IY15_DK[1] and sum(m["g"]) < 2:
        out.append("iy15")
    if m["per"] in (1, "IY", 2) and sum(m["g"]) < 3 and (m["per"] == "IY" or AU_MS25_DK[0] <= dk <= AU_MS25_DK[1]):
        out.append("ms25")
    return out


def altust_degerlendir(m, pazar, b):
    """b = beklenti_hesapla(m). Poisson: kalan gol ~ Poisson(λ). -> uyarı dict ya da None (eşik altı / veri yok)."""
    g = sum(m["g"])
    if pazar == "iy15":
        if b["devre"] != 1:
            return None
        lam = b["lam_rem"] * b["pay1"]          # ilk yarı sonuna kadar kalan gol beklentisi
        gerek = 2 - g                          # İY toplam 2 gole ulaşmak için gereken gol
    else:
        lam = b["lam_rem"]                     # maç sonuna kadar kalan gol beklentisi
        gerek = 3 - g                          # toplam 3 gole ulaşmak için gereken gol
    if gerek <= 0 or lam < 0:
        return None
    p_ust = pois_ge(lam, gerek)
    p_alt = 1 - p_ust
    # ÜST: gol temposu yüksek; ALT: ancak skor şu an sınırın bir altındaysa ve süre azaldıysa anlamlı (gerek gol gelmemeli)
    secenekler = []
    gu = _au_guven(m, b, p_ust, "ÜST")
    if gu:
        secenekler.append(("ÜST", p_ust, gu))
    if g == (1 if pazar == "iy15" else 2) or (pazar == "iy15" and (m["dk"] or 0) >= 25) or (pazar == "ms25" and (m["per"] != 1 or (m["dk"] or 0) >= 35)):
        ga = _au_guven(m, b, p_alt, "ALT")
        if ga:
            secenekler.append(("ALT", p_alt, ga))
    if not secenekler:
        return None
    yon, p, guven = max(secenekler, key=lambda x: (x[2] == "Yüksek", x[1]))
    return {"pazar": pazar, "yon": yon, "p": round(p, 3), "guven": guven, "lam": round(lam, 3), "kaynak": b["kaynak"],
            "degisim": b["degisim"] and round(b["degisim"], 2), "tempo": b["tempo"] and round(b["tempo"], 2),
            "lam_pre": b["lam_pre"] and round(b["lam_pre"], 2), "lam_live_rem": b["lam_live_rem"] and round(b["lam_live_rem"], 2)}


def altust_satir(m, d):
    lig = f" ({m['lig']})" if m.get("lig") else ""
    g = m["g"]
    dk = "devre arası" if m["per"] == "IY" else f"dk {m['dk']}"
    ad = "İY 1.5" if d["pazar"] == "iy15" else "MS 2.5"
    return f"⚽ {m['hn']} - {m['an']}{lig} {dk} {g[0]}-{g[1]} | {ad} {d['yon']} | %{round(d['p'] * 100)} | {d['guven']} güven"


AU_HEDEF = {"iy15": "IY15", "ms25": "MS25"}


# ------------------------------------------------------------------ telegram
def tg_gonder(metin, dry, hedef="CANLI"):
    import futbol_hedef as H   # yönlendirme: canlı takip edilen maçlar -> CANLI kanalı (yoksa eski kanal); IY15/MS25 -> yeni canlı konular
    if hedef != "CANLI" and not H.konu(hedef):
        log(f"{hedef} konusu forumda yok; gönderilmedi"); return False
    chat = H.chat(hedef) or TG_CHAT_DEFAULT
    if dry:
        print(f"----- TELEGRAM KURU (kanal {chat}; GÖNDERİLMEDİ) -----\n{metin}\n-----", flush=True)
        return True
    tok = os.environ.get("FUTBOL_TELEGRAM_BOT_TOKEN", "").strip()
    if not tok or not chat:
        log("FUTBOL_TELEGRAM_BOT_TOKEN veya FUTBOL_TELEGRAM_CHAT_ID yok; gönderilmedi"); return False
    body = urllib.parse.urlencode(H.ekle_konu({"chat_id": chat, "text": metin[:4000], "disable_web_page_preview": "true"}, hedef, chat)).encode()
    r = H.tg_istek(f"https://api.telegram.org/bot{tok}/sendMessage", body, timeout=30, chat=chat, hiz=True, log=log)
    if r.get("ok"):
        H.mesaj_kaydet(hedef, chat, r["result"].get("message_id"))
        return True
    log(f"telegram hatası {r.get('error_code')} {str(r.get('description') or '')[:100]}")
    return False


# ------------------------------------------------------------------ tarama
def state_yolu(t):
    gun = (t - timedelta(hours=4)).strftime("%Y-%m-%d")   # gece 00-04 arası önceki güne yazılır
    return os.path.join(STATE_D, f"canli_{gun}.json")


def tara(dry=False, no_tg=False, zorla=False, hepsi=False):
    t = now()
    if not zorla and not aktif_mi(t):
        # aktif değilken yalnızca maç önü oranlarını önceden topla (hafta sonu 12:00-15:00)
        if t.weekday() in (5, 6) and t.hour >= 11:
            mac_onu_guncelle()
        return 0
    pre = mac_onu_guncelle()
    sp = state_yolu(t)
    st = F.jload(sp, {"gonderilen": {}, "uyarilar": []}) or {"gonderilen": {}, "uyarilar": []}
    maclar = canli_maclar()
    adaylar = []
    for m in maclar:
        tur = aday_turu(m)
        if not tur:
            continue
        anahtar = f"{tur}|{nk(m['hn'])}|{nk(m['an'])}"
        if anahtar in st["gonderilen"]:
            continue
        adaylar.append((m, tur, anahtar))
    # yeni canlı pazarlar: İY 1.5 (IY15 konusu) ve MS 2.5 (MS25 konusu). Anahtar pazara göredir; bir maç her pazarda en çok bir kez uyarılır.
    au_aday = []
    for m in maclar:
        for pz in altust_adaylari(m):
            anahtar = f"{pz}|{nk(m['hn'])}|{nk(m['an'])}"
            if anahtar not in st["gonderilen"]:
                au_aday.append((m, pz, anahtar))
    au_aday.sort(key=lambda x: (0 if x[1] == "iy15" else 1, 0 if x[0].get("iid") else 1))
    # oranlı (iddaa) maçlar önce
    # İ.Y 0.5 adayları önce ayrıntılı incelenir (ayrıntı bütçesi dolarsa İ.Y 0.5 geri kalmasın)
    adaylar.sort(key=lambda x: (0 if x[1] == "iy05" else 1, 0 if x[0].get("iid") else 1, -(x[0]["dk"] or 0)))
    gidecek, n_detay = [], 0
    for m, tur, anahtar in adaylar[:MAX_DETAY]:
        try:
            d = degerlendir(m, tur, pre)
        except Exception as e:
            log("değerlendirme hatası " + type(e).__name__ + " " + str(e)[:100]); continue
        n_detay += 1
        if hepsi:
            print(f"  [{tur}] {m['hn']} - {m['an']} ({m.get('lig')}) per={m['per']} dk={m['dk']} p={d['p']} güven={d['guven']} "
                  f"kaynak={','.join(d['kaynak'])} λpre={d['lam_pre']} λcanlıKalan={d['lam_live_rem']} değişim={d['degisim']} tempo={d['tempo']}", flush=True)
        if d["guven"]:
            gidecek.append((m, tur, anahtar, d))
        time.sleep(0.15)
    au_gidecek, bellek = [], {}
    for m, pz, anahtar in au_aday:
        if n_detay >= MAX_DETAY + 40:
            break
        mk_ = id(m)
        try:
            if mk_ not in bellek:
                bellek[mk_] = beklenti_hesapla(m, pre); n_detay += 1
                time.sleep(0.15)
            d = altust_degerlendir(m, pz, bellek[mk_])
        except Exception as e:
            log("alt/üst değerlendirme hatası " + type(e).__name__ + " " + str(e)[:100]); continue
        if hepsi:
            print(f"  [{pz}] {m['hn']} - {m['an']} per={m['per']} dk={m['dk']} skor={m['g']} -> "
                  + (f"{d['yon']} p={d['p']} güven={d['guven']} λ={d['lam']}" if d else "eşik altı"), flush=True)
        if d:
            au_gidecek.append((m, pz, anahtar, d))
    log(f"tarama: {len(maclar)} canlı maç, {len(adaylar)} aday (0-0), {n_detay} ayrıntılı, {len(gidecek)} eşik üstü, "
        f"{len(au_aday)} İY1.5/MS2.5 aday, {len(au_gidecek)} alt/üst eşik üstü")
    if not gidecek and not au_gidecek:
        return 0
    # Öncelik İ.Y 0.5: İY 0.5 ÜST uyarıları ayrı ve İLK mesaj olarak gider; 2. yarı uyarıları sonra (hız sınırı temposuyla)
    oncelik = lambda x: (0 if x[3]["guven"] == "Yüksek" else 1, -x[3]["p"])
    iy05 = sorted([x for x in gidecek if x[1] == "iy05"], key=oncelik)
    diger = sorted([x for x in gidecek if x[1] != "iy05"], key=oncelik)
    iy05 = iy05[:MAX_SATIR]
    diger = diger[:max(0, MAX_SATIR - len(iy05))]
    au_ok = []
    gidecek = []
    for grup in (iy05,):
        if not grup:
            continue
        ok = True
        if not no_tg or dry:
            ok = tg_gonder("\n".join(satir(m, tur, d) for m, tur, a, d in grup), dry=dry or no_tg)
        if ok:
            gidecek += grup
    # İ.Y 0.5 ilk mesajdan SONRA: İY 1.5 (IY15), MS 2.5 (MS25), en son mevcut 2. yarı uyarıları; hepsi ortak hız sınırıyla
    oncelik_au = lambda x: (0 if x[3]["guven"] == "Yüksek" else 1, -x[3]["p"])
    for pz in ("iy15", "ms25"):
        grup = sorted([x for x in au_gidecek if x[1] == pz], key=oncelik_au)[:MAX_SATIR]
        if not grup:
            continue
        ok = True
        if not no_tg or dry:
            ok = tg_gonder("\n".join(altust_satir(m, d) for m, p_, a, d in grup), dry=dry or no_tg, hedef=AU_HEDEF[pz])
        if ok:
            au_ok += grup
    for grup in (diger,):
        if not grup:
            continue
        ok = True
        if not no_tg or dry:
            ok = tg_gonder("\n".join(satir(m, tur, d) for m, tur, a, d in grup), dry=dry or no_tg)
        if ok:
            gidecek += grup
    if au_ok and not dry and not no_tg:
        for m, pz, anahtar, d in au_ok:
            st["gonderilen"][anahtar] = t.isoformat(timespec="seconds")
            st["uyarilar"].append({"ts": t.isoformat(timespec="seconds"), "tur": f"{pz}{d['yon'].lower()}", "hn": m["hn"], "an": m["an"],
                                   "lig": m.get("lig"), "mkid": m.get("mkid"), "iid": m.get("iid"), "dk": m["dk"], "per": m["per"],
                                   "skor": list(m["g"]), "p": d["p"], "guven": d["guven"], "kaynak": d["kaynak"],
                                   "degisim": d["degisim"], "tempo": d["tempo"]})
        F.jsave(sp, st)
        log(f"Telegram: {len(au_ok)} İY1.5/MS2.5 uyarısı gönderildi")
    if gidecek and not dry and not no_tg:
        for m, tur, anahtar, d in gidecek:
            st["gonderilen"][anahtar] = t.isoformat(timespec="seconds")
            st["uyarilar"].append({"ts": t.isoformat(timespec="seconds"), "tur": tur, "hn": m["hn"], "an": m["an"], "lig": m.get("lig"),
                                   "mkid": m.get("mkid"), "iid": m.get("iid"), "dk": m["dk"], "per": m["per"], "p": d["p"], "guven": d["guven"],
                                   "kaynak": d["kaynak"], "degisim": d["degisim"], "tempo": d["tempo"]})
        F.jsave(sp, st)
        log(f"Telegram: {len(gidecek)} uyarı gönderildi")
    return 0


def karne(gun=None, telegram=False, dry=False, no_tg=False):
    """Gönderilen uyarıların sonucu: Maçkolik canlı veride (aynı gün) bitmiş maç, yoksa Livescore gün listesi ile İY / MS skoru.
    telegram=True: CANLI, IY15, MS25 konularına kendi karnesi ve SONUC konusuna özet (gönderilmiş gün tekrar gönderilmez)."""
    t = now()
    gun = gun or (t - timedelta(hours=4)).strftime("%Y-%m-%d")
    st = F.jload(os.path.join(STATE_D, f"canli_{gun}.json"), {}) or {}
    u = st.get("uyarilar", [])
    if not u:
        print(f"{gun}: uyarı yok"); return 0
    rows = karne_degerlendir(gun)
    say = {}
    for x, _o, sonuc, _sk in rows:
        sonuc = "veri yok" if sonuc == "SONUÇ YOK" else sonuc
        k = (x["tur"], x["guven"]); say.setdefault(k, [0, 0, 0])
        say[k][0 if sonuc == "TUTTU" else 1 if sonuc == "TUTMADI" else 2] += 1
        print(f"{x['ts'][11:16]} {x['tur']:5} {x['guven']:6} p={x['p']:.2f} {x['hn']} - {x['an']} -> {sonuc}")
    for k, v in sorted(say.items()):
        print(f"{k[0]} {k[1]}: tuttu {v[0]}, tutmadı {v[1]}, sonuç yok {v[2]}")
    if telegram:
        canli_karne_gonder([gun], dry=dry, no_tg=no_tg)
    return 0

# ------------------------------------------------------------------ canlı sonuç karnesi (FB-13)
# Gönderilmiş canlı uyarıların (CANLI: İ.Y 0.5 / 2. yarı, IY15, MS25) gerçek sonuçla değerlendirilmesi ve Telegram karnesi.
# Yalnızca SONUÇ değerlendirmesi ve raporlama; uyarı üretimi, olasılıklar ve eşikler değişmez.
KARNE_ODALAR = ("CANLI", "IY15", "MS25")
KARNE_BASLIK = {"CANLI": "🔴 Canlı Tahmin", "IY15": "⚡ İ.Y 1.5 Alt/Üst", "MS25": "🔥 2.5 Alt/Üst"}
KARNE_ISARET = "karne_telegram"      # state/canli_<gün>.json içinde: {"odalar": {"CANLI": ts, ..., "SONUC": ts}}
KARNE_GERI_GUN = 4                   # sabah kontrolünde geriye bakılan gün sayısı


def uyari_odasi(tur):
    t = str(tur or "").lower()
    if t.startswith("iy15"):
        return "IY15"
    if t.startswith("ms25"):
        return "MS25"
    if t in ("iy05", "y2"):
        return "CANLI"
    return None


def _tur_ad(tur):
    t = str(tur or "").lower()
    return {"iy05": "İY 0.5 Üst", "y2": "2. yarı 0.5 Üst", "iy15üst": "İY 1.5 Üst", "iy15alt": "İY 1.5 Alt",
            "ms25üst": "MS 2.5 Üst", "ms25alt": "MS 2.5 Alt", "iy15ust": "İY 1.5 Üst", "ms25ust": "MS 2.5 Üst"}.get(t, t)


def uyari_sonucu(x, sk):
    """x: uyarı kaydı; sk: (İY ev, İY dep, MS ev, MS dep) ya da None. -> 'TUTTU' | 'TUTMADI' | 'SONUÇ YOK'.
    Kurallar mevcut karne ile aynı: İY 0.5 Üst = İY gol >= 1; 2. yarı = 2. yarıda gol >= 1; İY 1.5 Üst/Alt = İY gol >= 2 / < 2;
    MS 2.5 Üst/Alt = MS gol >= 3 / < 3."""
    if not sk:
        return "SONUÇ YOK"
    ih, ia, mh, ma = sk
    tur_ = str(x.get("tur") or "").lower().replace("ust", "üst")
    if tur_ == "iy05":
        if ih is None or ia is None:
            return "SONUÇ YOK"
        return "TUTTU" if ih + ia >= 1 else "TUTMADI"
    if tur_ in ("iy15üst", "iy15alt"):
        if ih is None or ia is None:
            return "SONUÇ YOK"
        return "TUTTU" if (ih + ia >= 2) == (tur_ == "iy15üst") else "TUTMADI"
    if mh is None or ma is None:
        return "SONUÇ YOK"
    if tur_ in ("ms25üst", "ms25alt"):
        return "TUTTU" if (mh + ma >= 3) == (tur_ == "ms25üst") else "TUTMADI"
    if ih is None or ia is None:
        return "SONUÇ YOK"
    return "TUTTU" if (mh + ma) - (ih + ia) >= 1 else "TUTMADI"


def _mk_bitmis(gun=None):
    """Maçkolik veri (aynı gün veya tarihli dd/mm/yyyy): mkid -> maç satırı.
    Livescore Türkiye'de DPI ile kesilebildiğinden geçmiş gün karnesi önce Maçkolik tarihli kaynaktan beslenir."""
    out = {}
    urls = []
    if gun:
        try:
            d0 = datetime.strptime(gun, "%Y-%m-%d").date()
            urls.append(MK_DATE.format(d0.strftime("%d/%m/%Y")))
            urls.append(MK_DATE.format((d0 + timedelta(days=1)).strftime("%d/%m/%Y")))
            if d0 == now().date():
                urls.append(MK_LIVE)
        except Exception:
            urls.append(MK_LIVE)
    else:
        urls.append(MK_LIVE)
    for u in urls:
        try:
            for r in http(u, ref="https://arsiv.mackolik.com/").get("m", []):
                if r and (r[0] not in out or (len(r) > 5 and r[5] == 4)):
                    out[r[0]] = r
        except Exception:
            pass
    return out


def _mk_skor_satir(r):
    if not (r and len(r) > 13 and r[5] == 4 and re.fullmatch(r"\d+-\d+", r[7] or "")):
        return None
    try:
        ih, ia = map(int, r[7].split("-"))
        return ih, ia, int(r[12] or 0), int(r[13] or 0)
    except Exception:
        return None


def _mk_skor(x, mk):
    r = mk.get(x.get("mkid")) if x.get("mkid") is not None else None
    sk = _mk_skor_satir(r)
    if sk is not None:
        return sk
    # mkid yoksa veya eşleşmediyse takım adıyla bitmiş Maçkolik satırlarından eşleştir
    adlar_h = [h for h in (x.get("hn"), x.get("ihn")) if h]
    adlar_a = [a for a in (x.get("an"), x.get("ian")) if a]
    if not adlar_h or not adlar_a:
        return None
    en, en_s = None, 0.0
    for row in mk.values():
        if not (row and len(row) > 13 and row[5] == 4 and row[2] and row[4]):
            continue
        sh = max(benzer(h, row[2]) for h in adlar_h)
        sa = max(benzer(a, row[4]) for a in adlar_a)
        s = min(sh, sa)
        if s >= 0.78 and s > en_s:
            en, en_s = row, s
    return _mk_skor_satir(en) if en else None


def _ls_parse(e):
    """Livescore gün kaydı -> (İY, MS) ; futbol_sonuc.Sonuclar.parse ile aynı alan yorumu (tr = MS, trh = İY)."""
    ps = e.get("ps") or ""
    if ps not in ("FT", "AET", "AP"):
        return None
    try:
        fh, fa = int(e["tr1"]), int(e["tr2"])
    except Exception:
        fh = fa = None
    hh = ha = None
    try:
        if e.get("th1") is not None and e.get("th2") is not None:
            hh, ha = int(e["th1"]), int(e["th2"])
            if hh < 0 or ha < 0 or (ps == "FT" and fh is not None and (hh > fh or ha > fa)):
                hh = ha = None
    except Exception:
        hh = ha = None
    if ps != "FT":
        fh = fa = None          # uzatma/penaltı: 90 dk MS doğrulanamaz
    return (hh, ha, fh, fa)


class _LsGunler:
    def __init__(self):
        self.c = {}

    def gun(self, d):
        if d not in self.c:
            try:
                self.c[d] = F.ls_day(d, force=(d >= F.now().date() - timedelta(days=3))) or []
            except Exception:
                self.c[d] = []
        return self.c[d]


def _ls_skor(x, gun, ls):
    """Maçkolik canlı veride yoksa (ör. ertesi sabah) Livescore gün listesinden takım adıyla eşleştirir."""
    try:
        d0 = datetime.strptime(gun, "%Y-%m-%d").date()
    except Exception:
        return None
    adlar_h = [x.get("hn"), x.get("ihn")]
    adlar_a = [x.get("an"), x.get("ian")]
    en, en_s = None, 0.0
    for off in (0, -1, 1):
        for e in ls.gun(d0 + timedelta(days=off)):
            try:
                sh = max(benzer(h, e["h"]) for h in adlar_h if h)
                sa = max(benzer(a, e["a"]) for a in adlar_a if a)
            except Exception:
                continue
            s = min(sh, sa)
            if s >= 0.75 and s > en_s:
                en, en_s = e, s
        if en and off == 0:
            break
    return _ls_parse(en) if en else None


def karne_degerlendir(gun, mk=None, ls=None):
    """Günün canlı uyarılarını değerlendirir -> [(uyarı, oda, sonuç, skor|None)]."""
    st = F.jload(os.path.join(STATE_D, f"canli_{gun}.json"), {}) or {}
    u = [x for x in st.get("uyarilar", []) if uyari_odasi(x.get("tur"))]
    if not u:
        return []
    mk = _mk_bitmis(gun) if mk is None else mk
    ls = ls or _LsGunler()
    out = []
    for x in u:
        sk = _mk_skor(x, mk)
        if sk is None:
            sk = _ls_skor(x, gun, ls)
        out.append((x, uyari_odasi(x.get("tur")), uyari_sonucu(x, sk), sk))
    return out


def _yuzde(t, n):
    return f"%{t / n * 100:.0f}" if n else "veri yok"


def _skor_s(oda, sk):
    if not sk:
        return "sonuç bulunamadı"
    ih, ia, mh, ma = sk
    iy = f"İY {ih}-{ia}" if ih is not None and ia is not None else "İY ?"
    ms = f"MS {mh}-{ma}" if mh is not None and ma is not None else "MS ?"
    return iy if oda == "IY15" else (ms if oda == "MS25" else f"{iy}, {ms}")


def _gun_tr(gun):
    try:
        return datetime.strptime(gun, "%Y-%m-%d").strftime("%d.%m.%Y")
    except Exception:
        return gun


def karne_oda_mesaji(gun, oda, rows):
    """Bir canlı odanın kendi karnesi (kısa Türkçe liste) ya da o odada uyarı yoksa None."""
    rs = [r for r in rows if r[1] == oda]
    if not rs:
        return None
    tut = [r for r in rs if r[2] == "TUTTU"]; tutmaz = [r for r in rs if r[2] == "TUTMADI"]; yok = [r for r in rs if r[2] == "SONUÇ YOK"]
    isabet = (f"📈 İsabet: {len(tut)}/{len(tut) + len(tutmaz)} ({_yuzde(len(tut), len(tut) + len(tutmaz))})"
              + (f", {len(yok)} sonuç yok" if yok else ""))
    not_s = F.NOT if hasattr(F, "NOT") else "Bahis tavsiyesi değildir."
    ust = [f"{KARNE_BASLIK[oda]} — canlı sonuç karnesi", f"{_gun_tr(gun)} canlı uyarıları", isabet, ""]
    govde = []
    for bas, lst, im in (("Tuttu", tut, "✅"), ("Tutmadı", tutmaz, "❌"), ("Sonuç yok", yok, "⚪")):
        if not lst:
            continue
        govde.append(f"{im} {bas} ({len(lst)}):")
        for x, _o, _s, sk in sorted(lst, key=lambda r: str(r[0].get("ts", ""))):
            saat = str(x.get("ts", ""))[11:16]
            govde.append(f"  {saat} {x.get('hn')} - {x.get('an')} — {_tur_ad(x.get('tur'))} ({_skor_s(oda, sk)})".strip())
    alt = ["", not_s]
    tam = "\n".join(ust + govde + alt)
    if len(tam) <= 4000:
        return tam
    # Çok fazla canlı uyarıda özet (isabet) ve dipnot korunur; yalnızca maç listesi temizce kısaltılır
    butce = 4000 - len("\n".join(ust)) - len("\n".join(alt)) - 40
    sec, top_uz = [], 0
    for s in govde:
        if top_uz + len(s) + 1 > butce:
            break
        sec.append(s); top_uz += len(s) + 1
    kalan = len(govde) - len(sec)
    if kalan > 0:
        sec.append(f"… (+{kalan} satır daha)")
    return "\n".join(ust + sec + alt)


def karne_ozet_mesaji(gunler_rows):
    """SONUC odası için tüm canlı odaların tek mesajlık özeti. gunler_rows: [(gun, rows)]."""
    L = ["📋 Canlı odalar — sonuç özeti"]
    var = False
    for gun, rows in gunler_rows:
        satirlar = []
        for oda in KARNE_ODALAR:
            rs = [r for r in rows if r[1] == oda]
            if not rs:
                continue
            t = sum(r[2] == "TUTTU" for r in rs); f_ = sum(r[2] == "TUTMADI" for r in rs); y = sum(r[2] == "SONUÇ YOK" for r in rs)
            satirlar.append(f"  {KARNE_BASLIK[oda]}: tuttu {t}, tutmadı {f_}, sonuç yok {y} · isabet {_yuzde(t, t + f_)}")
        if satirlar:
            var = True
            L.append(f"{_gun_tr(gun)}:")
            L += satirlar
    return "\n".join(L) if var else None


def _isaret(gun):
    st = F.jload(os.path.join(STATE_D, f"canli_{gun}.json"), {}) or {}
    return (st.get(KARNE_ISARET) or {}).get("odalar") or {}


def _isaretle(gun, odalar, t):
    sp = os.path.join(STATE_D, f"canli_{gun}.json")
    st = F.jload(sp, {}) or {}
    k = st.setdefault(KARNE_ISARET, {}).setdefault("odalar", {})
    for o in odalar:
        k[o] = t.isoformat(timespec="seconds")
    F.jsave(sp, st)


def canli_karne_gonder(gunler, dry=False, no_tg=False, yeniden=False, mk=None, ls=None, gonder=None):
    """Canlı karneyi CANLI, IY15, MS25 ve özet olarak SONUC konusuna gönderir; gönderilen oda gün bazında işaretlenir (tekrar yok).
    Hiç sonuçlanmış (tuttu/tutmadı) uyarı yoksa hiçbir şey gönderilmez. -> gönderilen (gün, oda) listesi."""
    import futbol_hedef as H
    gonder = gonder or (lambda metin, hedef: tg_gonder(metin, dry=dry or no_tg, hedef=hedef))
    if isinstance(gunler, str):
        gunler = [gunler]
    t = now()
    giden, ozet_gunler, ozet_bekleyen = [], [], []
    ls = ls or _LsGunler()
    for gun in gunler:
        rows = karne_degerlendir(gun, mk=mk, ls=ls)
        if not rows or not any(r[2] in ("TUTTU", "TUTMADI") for r in rows):
            log(f"[Canlı karne] {gun}: sonuçlanmış canlı uyarı yok; gönderilmedi")
            continue
        yapildi = {} if yeniden else _isaret(gun)
        for oda in KARNE_ODALAR:
            if oda in yapildi:
                continue
            m = karne_oda_mesaji(gun, oda, rows)
            if not m:
                continue
            if oda != "CANLI" and H.forum() and H.konu(oda) is None:
                log(f"[Canlı karne] {oda} konusu forumda yok; atlandı")
                continue
            try:
                if gonder(m, oda):
                    giden.append((gun, oda))
                    if not dry and not no_tg:
                        _isaretle(gun, [oda], t)
            except Exception as e:
                log(f"[Canlı karne] {oda} gönderilemedi: {type(e).__name__}")
        if "SONUC" not in yapildi:
            ozet_bekleyen.append(gun)
        ozet_gunler.append((gun, rows))
    if ozet_bekleyen and (H.konu("SONUC") is not None):
        oz = karne_ozet_mesaji([(g, r) for g, r in ozet_gunler if g in ozet_bekleyen])
        if oz:
            try:
                if gonder(oz, "SONUC"):
                    if not dry and not no_tg:
                        for g in ozet_bekleyen:
                            _isaretle(g, ["SONUC"], t)
                    giden += [(g, "SONUC") for g in ozet_bekleyen]
            except Exception as e:
                log(f"[Canlı karne] SONUC özeti gönderilemedi: {type(e).__name__}")
    if giden:
        log("[Canlı karne] gönderildi: " + ", ".join(f"{g}/{o}" for g, o in giden))
    return giden


def sabah_canli_karne(dry=False, no_tg=False):
    """Sabah sonuç çalışmasında: son KARNE_GERI_GUN günün penceresi bitmiş, henüz gönderilmemiş canlı günlerini gönderir."""
    t = now()
    gunler = []
    for k in range(KARNE_GERI_GUN, 0, -1):
        d = (t - timedelta(days=k)).date()
        # pencere d günü 15:00'te başlar, ertesi gün 02:00'de biter; bitişten sonra değerlendirilir
        bitis = datetime.combine(d + timedelta(days=1), datetime.min.time()).replace(hour=2, tzinfo=t.tzinfo)
        if t < bitis:
            continue
        gun = d.isoformat()
        if os.path.exists(os.path.join(STATE_D, f"canli_{gun}.json")):
            gunler.append(gun)
    if not gunler:
        return []
    return canli_karne_gonder(gunler, dry=dry, no_tg=no_tg)


def kilit():
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", KILIT_PORT))
    except OSError:
        return None
    return s


def dongu(dry=False, no_tg=False):
    k = kilit()
    if k is None:
        return 5
    log("canlı tarama döngüsü başladı")
    bitis = now() + timedelta(hours=16)
    while now() < bitis:
        t = now()
        if t.weekday() == 0 and t.hour >= 2:
            break
        if t.weekday() not in (5, 6, 0):
            break
        try:
            tara(dry=dry, no_tg=no_tg)
        except Exception as e:
            log("tarama hatası " + type(e).__name__ + " " + str(e)[:150])
        # gece 02:00'den sonra çık
        t = now()
        if t.hour >= 2 and t.hour < 11 and t.weekday() in (6, 0):
            break
        time.sleep(ARALIK_SN)
    log("canlı tarama döngüsü bitti")
    if not no_tg:
        try:    # pencere bitişinde canlı sonuç karnesi (yalnızca tüm uyarılar sonuçlandıysa; eksik varsa sabah sonuç çalışması gönderir)
            gun = (now() - timedelta(hours=4)).strftime("%Y-%m-%d")
            rows = karne_degerlendir(gun)
            if rows and all(r[2] in ("TUTTU", "TUTMADI") for r in rows):
                canli_karne_gonder([gun], dry=dry, no_tg=no_tg)
            elif rows:
                log("[Canlı karne] bazı uyarıların sonucu henüz yok; karne sabah sonuç çalışmasında gönderilecek")
        except Exception as e:
            log("[Canlı karne] gönderilemedi: " + type(e).__name__)
    return 0


def main(a):
    dry = "--dry-run" in a
    no_tg = "--no-telegram" in a
    cmd = a[0] if a else "tara"
    if cmd == "tara":
        return tara(dry=dry, no_tg=no_tg, zorla="--zorla" in a, hepsi="--hepsi" in a)
    if cmd == "dongu":
        return dongu(dry=dry, no_tg=no_tg)
    if cmd == "karne":
        return karne(a[a.index("--gun") + 1] if "--gun" in a else None, telegram="--telegram" in a, dry=dry, no_tg=no_tg)
    if cmd == "onu":
        st = mac_onu_guncelle(zorla=True); print(len(st.get("ev", {})), "maç önü kayıt"); return 0
    print(__doc__); return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:
        log(f"beklenmeyen hata: {type(e).__name__}: {F.redact(str(e))[:150]}")
        try:
            import futbol_hedef as H
            H.hata_bildir("futbol_canli " + (sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "dongu"), e, log_dosyasi="futbol_canli.log")
        except Exception:
            pass
        sys.exit(1)
