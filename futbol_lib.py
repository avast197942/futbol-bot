"""Futbol İY analiz botu - ortak kütüphane (yalnızca standart kütüphane; Windows'ta uv run --python 3.11 --no-project).
Tüm rakamlar kodla hesaplanır; LLM yalnızca kısa yorum yazar (free_llm.py, Grok kotası 0).

Veri kaynakları (hepsi ücretsiz, anahtarsız):
  fd       football-data.co.uk mmz4281/<sezon>/<kod>.csv   (yarı sonu HTHG/HTAG; büyük Avrupa ligleri, tam geçmiş)
  espn     site.api.espn.com scoreboard?dates=<yıl>        (gol dakikalarından yarı sonu skoru türetilir; doğrulama korumalı)
  fotmob   www.fotmob.com/api/data/...                    (yalnızca 'derin' komutu: eksik geçmiş için maç başı HT, kademeli)
  ls       prod-cdn-public-api.livescore.com gün listesi   (fikstür + yaklaşık son 1 yıl sonuç + HT; tüm ligler)
Bir (lig, sezon) için tek kaynak seçilir (fd > espn > fotmob > ls); kaynaklar aynı sezon içinde karıştırılmaz.
"""
import csv, gzip, io, json, math, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.environ.get("FUTBOL_HOME") or HERE
sys.path.insert(0, HERE)
CACHE = os.path.join(HOME, "cache")
RAPOR = os.path.join(HOME, "rapor")
LOGD = os.path.join(HOME, "logs")
for _d in (CACHE, RAPOR, LOGD):
    os.makedirs(_d, exist_ok=True)
try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Istanbul")
except Exception:
    TZ = timezone(timedelta(hours=3))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) futbol-iy/1.0"
NOT = "Bu bir istatistik çalışmasıdır; kesinlik veya garanti içermez, bahis tavsiyesi değildir."
GUN_AD = {0: "Pazartesi", 1: "Salı", 2: "Çarşamba", 3: "Perşembe", 4: "Cuma", 5: "Cumartesi", 6: "Pazar"}
MIN_N = 8          # ev/deplasman ayrı en az HT'si bilinen maç
K_SHRINK = 20.0    # lig ortalamasına çekme ağırlığı (maç sayısı eşdeğeri; geriye dönük testle seçildi)
CALIB = 0.7        # son kalibrasyon: p = lig_ort + CALIB*(ham - lig_ort) (Kasım-Şubat verisiyle uyduruldu, Mart-Mayıs'ta sınandı)
NSEAS = 5                           # güncel sezon + önceki 5 sezon
W_SEZ = {0: 1.0, 1: 0.85, 2: 0.7, 3: 0.55, 4: 0.45, 5: 0.35}   # güncel ve önceki sezonların ağırlığı


def now():
    return datetime.now(TZ)


def log(msg, name="futbol"):
    line = f"[{now():%Y-%m-%d %H:%M:%S} TSİ] {msg}"
    try:
        print(line, flush=True)
    except Exception:
        print(line.encode("ascii", "replace").decode(), flush=True)
    try:
        with open(os.path.join(LOGD, name + ".log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def redact(s):
    s = str(s)
    for k in ("FUTBOL_TELEGRAM_BOT_TOKEN", "MAIN_TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "LITELLM_MASTER_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        v = os.environ.get(k, "")
        if len(v) > 8:
            s = s.replace(v, "<redacted>")
    return re.sub(r"bot\d{6,12}:[A-Za-z0-9_-]{20,}", "bot<redacted>", s)


# ----------------------------------------------------------------------------- http
# --- DNS tabanlı erişim engeli (ör. Türkiye/BTK) için yalnızca bu bota gömülü çözüm ------------------------------
# Sistem DNS'i değiştirilmez; VPN yok. Yalnızca aşağıdaki küçük liste için, engel OTOMATİK algılanırsa
# (sistem DNS'i 195.175.254.x / özel IP döndürüyor ya da bağlantı/TLS başarısız) adres DNS-over-HTTPS ile
# (Cloudflare, yedek Google) çözülür; bağlantı o IP'ye kurulur, SNI/Host ve sertifika doğrulaması asıl alan adıyla yapılır.
# Diğer sitelere (ESPN vb.) dokunulmaz. SNI/DPI filtresi varsa bu çözüm işe yaramaz; log'a açıkça yazılır.
import http.client, ipaddress, socket, ssl, threading

BLOCKABLE = {"football-data.co.uk", "www.football-data.co.uk", "prod-cdn-public-api.livescore.com",
             "livescore.com", "www.livescore.com", "www.fotmob.com", "fotmob.com"}
DOH_TTL_H = 6
BLOCK_CONNECT_TIMEOUT = 12      # engelli olabilecek sunucular için kısa bağlantı zaman aşımı (sn)
DOH_ENDPOINTS = ["https://1.1.1.1/dns-query?name={h}&type=A", "https://dns.google/resolve?name={h}&type=A",
                 "https://8.8.8.8/resolve?name={h}&type=A", "https://cloudflare-dns.com/dns-query?name={h}&type=A"]
_DOH = {}                       # host -> {"ips": [...], "ts": epoch, "mode": "doh"|"sys"}
_DOH_LOCK = threading.Lock()
_DOH_WARNED = set()


def _bad_ip(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return True
    return (ip.startswith("195.175.254.") or a.is_private or a.is_loopback or a.is_link_local or a.is_unspecified
            or a.is_multicast or a.is_reserved)


def _doh_path():
    return os.path.join(CACHE, "doh.json")


def _doh_state(host):
    with _DOH_LOCK:
        st = _DOH.get(host)
        if st is None:
            d = jload(_doh_path(), {}) or {}
            st = d.get(host)
            if st:
                _DOH[host] = st
        if st and time.time() - st.get("ts", 0) < DOH_TTL_H * 3600:
            return st
    return None


def _doh_set(host, mode, ips=()):
    with _DOH_LOCK:
        _DOH[host] = {"mode": mode, "ips": list(ips), "ts": time.time()}
        try:
            d = jload(_doh_path(), {}) or {}
            d[host] = _DOH[host]
            jsave(_doh_path(), d)
        except Exception:
            pass


def _warn_once(key, msg):
    if key not in _DOH_WARNED:
        _DOH_WARNED.add(key)
        log(msg)


def _sys_resolve(host):
    try:
        return sorted({x[4][0] for x in socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)})
    except Exception:
        return []


def _doh_resolve(host):
    last = None
    for ep in DOH_ENDPOINTS:
        try:
            req = urllib.request.Request(ep.format(h=host), headers={"accept": "application/dns-json", "User-Agent": UA})
            with urllib.request.urlopen(req, timeout=8) as r:
                j = json.loads(r.read().decode("utf-8"))
            ips = [x["data"] for x in j.get("Answer", []) if x.get("type") == 1 and not _bad_ip(x.get("data", ""))]
            if ips:
                return ips
        except Exception as e:
            last = e
    raise OSError(f"DoH çözümü başarısız ({host}): {type(last).__name__ if last else 'yanıt yok'}")


class _PinnedHTTPS(http.client.HTTPSConnection):
    """IP'ye bağlanır; SNI, Host ve sertifika doğrulaması asıl alan adıyla yapılır."""
    def __init__(self, host, ip, timeout):
        super().__init__(host, 443, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip

    def connect(self):
        sock = socket.create_connection((self._ip, 443), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _pinned_get(url, ips, timeout, hops=4):
    u = urllib.parse.urlsplit(url)
    host = u.hostname
    path = (u.path or "/") + ("?" + u.query if u.query else "")
    last = None
    for ip in ips:
        conn = _PinnedHTTPS(host, ip, min(timeout, BLOCK_CONNECT_TIMEOUT))
        try:
            conn.request("GET", path, headers={"User-Agent": UA, "Accept-Encoding": "gzip", "Accept": "*/*"})
            r = conn.getresponse()
            conn.sock.settimeout(timeout)
            body = r.read()
            code, hdrs = r.status, r
            if code in (301, 302, 303, 307, 308) and hops > 0 and r.getheader("Location"):
                loc = urllib.parse.urljoin(url, r.getheader("Location"))
                conn.close()
                h2 = urllib.parse.urlsplit(loc).hostname
                if h2 in BLOCKABLE:
                    return _blockable_get(loc, timeout, hops - 1)
                return _plain_get(loc, timeout)
            if code >= 400:
                raise urllib.error.HTTPError(url, code, r.reason, r.msg, None)
            if r.getheader("Content-Encoding") == "gzip" or body[:2] == b"\x1f\x8b":
                body = gzip.decompress(body)
            return body
        except urllib.error.HTTPError:
            raise
        except ssl.SSLError as e:
            last = e
            _warn_once("ssl:" + host, f"erişim: {host} için TLS sertifikası doğrulanamadı ({type(e).__name__}); SNI/DPI filtresi olabilir — DoH bu durumda işe yaramaz")
        except Exception as e:
            last = e
        finally:
            try:
                conn.close()
            except Exception:
                pass
    raise last or OSError("bağlantı kurulamadı")


def _plain_get(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        b = r.read()
        if r.headers.get("Content-Encoding") == "gzip" or b[:2] == b"\x1f\x8b":
            b = gzip.decompress(b)
    return b


def _blockable_get(url, timeout, hops=4):
    """Engellenebilen sunucu: önce (engel yoksa) normal yol; engel algılanırsa DoH + IP'ye sabitlenmiş bağlantı."""
    host = urllib.parse.urlsplit(url).hostname
    st = _doh_state(host)
    if st and st["mode"] == "doh":
        ips = st["ips"]
    else:
        sysips = _sys_resolve(host)
        if sysips and not any(_bad_ip(i) for i in sysips):
            try:
                b = _plain_get(url, min(timeout, BLOCK_CONNECT_TIMEOUT + 8))
                _doh_set(host, "sys", sysips)
                return b
            except urllib.error.HTTPError:
                raise
            except Exception as e:
                _warn_once("blk:" + host, f"erişim: {host} sistem DNS'iyle açılmadı ({type(e).__name__}); DNS-over-HTTPS deneniyor (sistem DNS'i değişmez)")
        else:
            _warn_once("blk:" + host, f"erişim: {host} sistem DNS'inde engelli/yanıltıcı adres ({','.join(sysips) or 'çözülemedi'}); DNS-over-HTTPS kullanılıyor (sistem DNS'i değişmez)")
        ips = _doh_resolve(host)
    try:
        b = _pinned_get(url, ips, timeout, hops)
        _doh_set(host, "doh", ips)
        _warn_once("ok:" + host, f"erişim: {host} DoH ile {ips[0]} adresinden alındı")
        return b
    except urllib.error.HTTPError:
        raise
    except Exception:
        with _DOH_LOCK:                      # sabit IP işe yaramadı: bir sonraki çağrıda yeniden çöz
            _DOH.pop(host, None)
        raise


def http(url, timeout=40, retries=2, raw=False):
    last = None
    blk = urllib.parse.urlsplit(url).hostname in BLOCKABLE
    if blk:
        retries = min(retries, 1)
        timeout = min(timeout, 30)
    for i in range(retries + 1):
        try:
            b = _blockable_get(url, timeout) if blk else _plain_get(url, timeout)
            return b if raw else json.loads(b.decode("utf-8"))
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 404, 410):
                break
            time.sleep(1.0 * (i + 1))
        except Exception as e:
            last = e; time.sleep(0.5 if blk else 1.0 * (i + 1))
    raise last


def fresh(path, ttl_h):
    try:
        return (time.time() - os.path.getmtime(path)) < ttl_h * 3600
    except OSError:
        return False


def jload(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def jsave(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


# ----------------------------------------------------------------------------- lig kaydı
# key, ad, ülke, livescore ülke adı, livescore sahne adı(ları), fd kodu, espn slug, fotmob id, takvim-yılı sezonu mu, grup
REG = []


def _L(key, ad, ulke, cn, bases, fd=None, espn=None, fm=None, cal=False, grup="avrupa", excl=None, ek=False):
    REG.append(dict(key=key, ad=ad, ulke=ulke, cn=cn, bases=[b.lower() for b in bases], fd=fd, espn=espn, fm=fm,
                    cal=cal, grup=grup, excl=excl, ek=ek))


# --- istenen ülkeler
_L("FRA1", "Ligue 1", "Fransa", "France", ["Ligue 1"], "F1", "fra.1", 53, grup="istenen")
_L("FRA2", "Ligue 2", "Fransa", "France", ["Ligue 2"], "F2", "fra.2", 110, grup="istenen")
_L("FRA3", "Ligue 3 (eski National)", "Fransa", "France", ["Ligue 3"], None, None, 8970, grup="istenen")
_L("FRA4", "National 1 (A/B/C grupları)", "Fransa", "France", ["National 1"], grup="istenen", ek=True)
_L("BEL1", "Pro League", "Belçika", "Belgium", ["Belgian Pro League", "Belgium Pro League"], "B1", "bel.1", 40, grup="istenen")
_L("BEL2", "Challenger Pro League", "Belçika", "Belgium", ["Challenger Pro League"], None, None, 264, grup="istenen")
_L("ESP1", "La Liga", "İspanya", "Spain", ["LaLiga"], "SP1", "esp.1", 87, grup="istenen")
_L("ESP2", "La Liga 2 (Segunda)", "İspanya", "Spain", ["LaLiga 2"], "SP2", "esp.2", 140, grup="istenen")
_L("ESP3", "Primera RFEF", "İspanya", "Spain", ["Primera Division RFEF"], None, None, 8968, grup="istenen")
_L("JPN1", "J1 League", "Japonya", "Japan", ["J1 League"], None, "jpn.1", 223, cal=True, grup="istenen")
_L("JPN2", "J2 League", "Japonya", "Japan", ["J2 League"], None, None, 8974, cal=True, grup="istenen")
_L("JPN3", "J3 League", "Japonya", "Japan", ["J3 League"], None, None, 9136, cal=True, grup="istenen")
_L("KOR1", "K League 1", "Güney Kore", "Republic of Korea", ["K-League 1", "K League 1"], None, None, 9080, cal=True, grup="istenen")
_L("KOR2", "K League 2", "Güney Kore", "Republic of Korea", ["K League 2", "K-League 2"], None, None, 9116, cal=True, grup="istenen")
_L("GER1", "Bundesliga", "Almanya", "Germany", ["Bundesliga"], "D1", "ger.1", 54, grup="istenen")
_L("GER2", "2. Bundesliga", "Almanya", "Germany", ["2. Bundesliga"], "D2", "ger.2", 146, grup="istenen")
_L("GER3", "3. Lig", "Almanya", "Germany", ["3. Liga"], None, None, 208, grup="istenen")
_L("UKR1", "Premier Liha", "Ukrayna", "Ukraine", ["Premier League"], None, None, 441, grup="istenen")
_L("UKR2", "Persha Liha", "Ukrayna", "Ukraine", ["Persha Liga"], grup="istenen")
_L("BRA1", "Série A", "Brezilya", "Brazil", ["Serie A"], None, "bra.1", 268, cal=True, grup="istenen")
_L("BRA2", "Série B", "Brezilya", "Brazil", ["Serie B"], None, "bra.2", 8814, cal=True, grup="istenen")
_L("ARG1", "Liga Profesional", "Arjantin", "Argentina", ["Primera Division", "Liga Profesional"], None, "arg.1", 112, cal=True, grup="istenen")
_L("ARG2", "Primera Nacional", "Arjantin", "Argentina", ["Primera Nacional"], None, "arg.2", 8965, cal=True, grup="istenen")
# --- diğer Avrupa (1. ve 2. kademe; İngiltere/İskoçya alt kademeleri de)
_L("ENG1", "Premier League", "İngiltere", "England", ["Premier League"], "E0", "eng.1", 47)
_L("ENG2", "Championship", "İngiltere", "England", ["Championship"], "E1", "eng.2", 48)
_L("ENG3", "League One", "İngiltere", "England", ["League One"], "E2", "eng.3", 108)
_L("ENG4", "League Two", "İngiltere", "England", ["League Two"], "E3", "eng.4", 109)
_L("ENG5", "National League", "İngiltere", "England", ["National League"], "EC", "eng.5", 117, excl=r": (north|south)")
_L("SCO1", "Premiership", "İskoçya", "Scotland", ["Premiership"], "SC0", "sco.1", 64)
_L("SCO2", "Championship", "İskoçya", "Scotland", ["Championship"], "SC1", "sco.2", 123)
_L("SCO3", "League One", "İskoçya", "Scotland", ["League 1"], "SC2", "sco.3", 124)
_L("SCO4", "League Two", "İskoçya", "Scotland", ["League 2"], "SC3", "sco.4", 125)
_L("ITA1", "Serie A", "İtalya", "Italy", ["Serie A"], "I1", "ita.1", 55)
_L("ITA2", "Serie B", "İtalya", "Italy", ["Serie B"], "I2", "ita.2", 86)
_L("NED1", "Eredivisie", "Hollanda", "Netherlands", ["Eredivisie"], "N1", "ned.1", 57)
_L("NED2", "Eerste Divisie", "Hollanda", "Netherlands", ["Eerste Divisie"], None, "ned.2", 111)
_L("POR1", "Primeira Liga", "Portekiz", "Portugal", ["Primeira Liga"], "P1", "por.1", 61)
_L("POR2", "Liga Portugal 2", "Portekiz", "Portugal", ["Liga Portugal 2"], None, None, 185)
_L("TUR1", "Süper Lig", "Türkiye", "Turkiye", ["Süper Lig", "Super Lig"], "T1", "tur.1", 71)
_L("TUR2", "1. Lig", "Türkiye", "Turkiye", ["1st Lig", "1. Lig"], None, None, 165)
_L("GRE1", "Super League", "Yunanistan", "Greece", ["Super League"], "G1", "gre.1", 135)   # FB-16: FotMob 135 = Super League 1 (GRE)
_L("GRE2", "Super League 2", "Yunanistan", "Greece", ["Super League 2"])
_L("AUT1", "Bundesliga", "Avusturya", "Austria", ["Bundesliga"], None, "aut.1", 38)
_L("AUT2", "2. Liga", "Avusturya", "Austria", ["2. Liga"], None, None, 119)
_L("SUI1", "Super League", "İsviçre", "Switzerland", ["Super League"], None, "sui.1", None)
_L("SUI2", "Challenge League", "İsviçre", "Switzerland", ["Challenge League"], None, None, 163)
_L("DEN1", "Superliga", "Danimarka", "Denmark", ["Superliga"], None, "den.1", None)
_L("DEN2", "1. Division", "Danimarka", "Denmark", ["1st Division"], None, None, 85)
_L("NOR1", "Eliteserien", "Norveç", "Norway", ["Eliteserien"], None, "nor.1", 59, cal=True)
_L("NOR2", "1. Division (OBOS)", "Norveç", "Norway", ["1. Division"], None, None, 203, cal=True)
_L("SWE1", "Allsvenskan", "İsveç", "Sweden", ["Allsvenskan"], None, "swe.1", 67, cal=True)
_L("SWE2", "Superettan", "İsveç", "Sweden", ["Superettan"], cal=True)
_L("POL1", "Ekstraklasa", "Polonya", "Poland", ["Ekstraklasa"], None, None, 196)
_L("POL2", "I Liga", "Polonya", "Poland", ["I Liga"], None, None, 197)
_L("AUS1", "A-League", "Avustralya", "Australia", ["A-League"], None, "aus.1", 113)   # KA-19: hafta sonu sabah maçları (TSİ)
_L("CZE1", "1. Liga", "Çekya", "Czech Republic", ["1st League"], None, None, 122)
_L("CZE2", "2. Liga (FNL)", "Çekya", "Czech Republic", ["2nd League"], None, None, 253)
_L("ROU1", "Liga 1", "Romanya", "Romania", ["Liga 1"], None, "rou.1", 189)
_L("ROU2", "Liga II", "Romanya", "Romania", ["Liga II"], None, None, 9113)
_L("HUN1", "NB I", "Macaristan", "Hungary", ["NB I"], None, None, 212)
_L("HUN2", "NB II", "Macaristan", "Hungary", ["NB II"], None, None, 9117)
_L("CRO1", "HNL", "Hırvatistan", "Croatia", ["HNL"], None, None, 252)
_L("CRO2", "Prva NL", "Hırvatistan", "Croatia", ["Prva NL"])
_L("SRB1", "Super Liga", "Sırbistan", "Serbia", ["Super Liga"])
_L("SRB2", "Prva Liga", "Sırbistan", "Serbia", ["Prva Liga"])
_L("BUL1", "Parva Liga", "Bulgaristan", "Bulgaria", ["Parva Liga"], None, None, 270)
_L("BUL2", "Vtora Liga", "Bulgaristan", "Bulgaria", ["Vtora Liga"], None, None, 9096)
_L("CYP1", "1. Division", "Kıbrıs", "Cyprus", ["1st Division"], None, "cyp.1", 136)
_L("CYP2", "2. Division", "Kıbrıs", "Cyprus", ["2nd Division"], None, None, 9100)
_L("ISR1", "Ligat ha'Al", "İsrail", "Israel", ["Premier League"], None, None, 127)
_L("ISR2", "Liga Leumit", "İsrail", "Israel", ["Liga Leumit"], None, None, 128)
_L("RUS1", "Premier Liga", "Rusya", "Russia", ["Premier League"], None, "rus.1", 63)
_L("FIN1", "Veikkausliiga", "Finlandiya", "Finland", ["Veikkausliiga"], None, None, 51, cal=True)
_L("FIN2", "Ykkösliiga", "Finlandiya", "Finland", ["Ykkosliiga"], None, None, 251, cal=True)
_L("IRL1", "Premier Division", "İrlanda", "Ireland", ["League of Ireland Premier Division", "Premier Division"], None, None, 126, cal=True)
_L("IRL2", "First Division", "İrlanda", "Ireland", ["1st Division"], None, None, 218, cal=True)
_L("ISL1", "Besta deildin", "İzlanda", "Iceland", ["Besta deildin"], None, None, 215, cal=True)
_L("ISL2", "1. Deild", "İzlanda", "Iceland", ["1. Deild"], None, None, 216, cal=True)
_L("SVK1", "Super Liga", "Slovakya", "Slovakia", ["Super Liga"], None, None, None)
_L("SVK2", "2. Liga", "Slovakya", "Slovakia", ["2. Liga"], None, None, 8973)
_L("SVN1", "Prva Liga", "Slovenya", "Slovenia", ["Prva Liga"], None, None, 173)
_L("SVN2", "2. SNL", "Slovenya", "Slovenia", ["2. SNL"])
_L("BIH1", "Premier Liga", "Bosna-Hersek", "Bosnia and Herzegovina", ["Premier League"])
_L("BIH2", "1. Liga (FBiH/RS)", "Bosna-Hersek", "Bosnia and Herzegovina", ["1st League"])
_L("ALB1", "Kategoria Superiore", "Arnavutluk", "Albania", ["Kategoria Superiore"], None, None, 260)
_L("MKD1", "1. Liga", "Kuzey Makedonya", "North Macedonia", ["1st League"], None, None, 249)
_L("MNE1", "1. CFL", "Karadağ", "Montenegro", ["1. CFL"], None, None, 232)
_L("GEO1", "Erovnuli Liga", "Gürcistan", "Georgia", ["Erovnuli Liga"], None, None, 439, cal=True)
_L("GEO2", "Erovnuli Liga 2", "Gürcistan", "Georgia", ["Erovnuli Liga 2"], cal=True)
_L("ARM1", "Premier League", "Ermenistan", "Armenia", ["Premier League"], None, None, 118)
_L("AZE1", "Premier League", "Azerbaycan", "Azerbaijan", ["Premier League"], None, None, 262)
_L("KAZ1", "Premier League", "Kazakistan", "Kazakhstan", ["Premier League"], None, None, 225, cal=True)
_L("BLR1", "Premier League", "Belarus", "Belarus", ["Premier League"], None, None, 263, cal=True)
_L("EST1", "Meistriliiga", "Estonya", "Estonia", ["Meistriliiga"], cal=True)
_L("EST2", "Esiliiga", "Estonya", "Estonia", ["Esiliiga"], cal=True)
_L("LVA1", "Virsliga", "Letonya", "Latvia", ["Virsliga"], None, None, 226, cal=True)
_L("LTU1", "A Lyga", "Litvanya", "Lithuania", ["A Lyga"], None, None, 228, cal=True)
_L("LUX1", "National Division", "Lüksemburg", "Luxembourg", ["National Division"], None, None, 229)
_L("MLT1", "Premier League", "Malta", "Malta", ["Malta Premier"])
_L("NIR1", "Premiership", "Kuzey İrlanda", "Northern Ireland", ["Premiership"], None, None, 129)
_L("NIR2", "Championship", "Kuzey İrlanda", "Northern Ireland", ["Championship"])
_L("WAL1", "Cymru Premier", "Galler", "Wales", ["JD Cymru Premier", "Cymru Premier"], None, None, 116)
_L("FRO1", "Premier League", "Faroe Adaları", "Faroe Islands", ["Premier League"], cal=True)
_L("KOS1", "Superleague", "Kosova", "Kosovo", ["Superleague"])
_L("MDA1", "Super Liga", "Moldova", "Moldova", ["Super Liga"], None, None, 231)
_L("SMR1", "Campionato Sammarinese", "San Marino", "San Marino", ["Campionato Sammarinese"])
_L("GIB1", "National League", "Cebelitarık", "Gibraltar", ["National League"])
_L("AND1", "1. Division", "Andorra", "Andorra", ["1st Division"])
# --- UEFA Şampiyonlar Ligi (hafta içi dahil her gün; ayrı 'ucl' komutu; hafta sonu raporuna girmez; kaynak: yalnızca ESPN)
_L("UCL", "Şampiyonlar Ligi", "UEFA", "__yok__", [], None, "uefa.champions", None, grup="ucl")
REGK = {r["key"]: r for r in REG}
ULKE_CN = {}
for _r in REG:
    ULKE_CN.setdefault(_r["cn"], []).append(_r)


def norm_stage(sn):
    sn = re.sub(r"\s*\d\d/\d\d\s*$", "", sn or "")
    sn = re.sub(r"\s*20\d\d\s*$", "", sn)
    sn = re.sub(r"\s*:\s*", ": ", sn).strip().lower()
    return sn


_STAGE_CACHE = {}


def lig_of(cn, sn):
    """Livescore (ülke, sahne) -> lig anahtarı veya None."""
    k = (cn, sn)
    if k in _STAGE_CACHE:
        return _STAGE_CACHE[k]
    res = None
    ns = norm_stage(sn)
    for r in ULKE_CN.get(cn, ()):
        for b in r["bases"]:
            if ns == b or ns.startswith(b + ":"):
                if r["excl"] and re.search(r["excl"], ns):
                    continue
                res = r["key"]; break
        if res:
            break
    _STAGE_CACHE[k] = res
    return res


# ----------------------------------------------------------------------------- tarih / sezon
def season_of(d, cal):
    """d: date. Sezon etiketi: takvim yılı liglerinde yıl, diğerlerinde Ağustos'ta başlayan sezonun başlangıç yılı."""
    return d.year if cal else (d.year if d.month >= 7 else d.year - 1)


def season_lbl(s, cal):
    return str(s) if cal else f"{s}/{str(s + 1)[2:]}"


def parse_d(s):
    return date(int(s[:4]), int(s[5:7]), int(s[8:10]))


# ----------------------------------------------------------------------------- kaynak: football-data
def fd_season_code(s):
    return f"{s % 100:02d}{(s + 1) % 100:02d}"


_FD_FAIL = [0]


def fd_rows(code, season):
    ss = fd_season_code(season)
    path = os.path.join(CACHE, "fd", f"{ss}_{code}.csv")
    cur = season_of(now().date(), False)
    ttl = 6 if season >= cur else 24 * 30
    if not fresh(path, ttl) and _FD_FAIL[0] < 3:
        try:
            b = http(f"https://football-data.co.uk/mmz4281/{ss}/{code}.csv", raw=True, timeout=60)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "wb").write(b)
        except Exception as e:
            if not isinstance(e, urllib.error.HTTPError):
                _FD_FAIL[0] += 1            # sunucuya ulaşılamıyor: aynı çalışmada tekrar tekrar denenmez (eldeki önbellek kullanılır)
                if _FD_FAIL[0] == 3:
                    log("fd: football-data.co.uk 3 kez ulaşılamadı; bu çalışmada yeniden denenmeyecek, önbellekteki dosyalar kullanılacak")
            if not os.path.exists(path):
                log(f"fd {ss}/{code}: indirilemedi ({type(e).__name__})")
                return []
    try:
        txt = open(path, "rb").read().decode("utf-8-sig", errors="replace")
    except Exception:
        return []
    out = []
    for r in csv.DictReader(io.StringIO(txt)):
        ds = (r.get("Date") or "").strip()
        if not ds or not r.get("HomeTeam"):
            continue
        try:
            dd, mm, yy = ds.split("/")
            d = date(int(yy) + (2000 if len(yy) == 2 else 0), int(mm), int(dd))
            fh, fa = int(r["FTHG"]), int(r["FTAG"])
        except Exception:
            continue
        hh = ha = None
        try:
            if (r.get("HTHG") or "").strip() != "" and (r.get("HTAG") or "").strip() != "":
                hh, ha = int(r["HTHG"]), int(r["HTAG"])
                if hh > fh or ha > fa:
                    hh = ha = None
        except Exception:
            hh = ha = None
        out.append((d.isoformat(), r["HomeTeam"].strip(), r["AwayTeam"].strip(), hh, ha, fh, fa))
    return out


# ----------------------------------------------------------------------------- kaynak: ESPN
def _espn_minute(disp):
    m = re.match(r"\s*(\d+)'?\s*(\+\s*(\d+))?", disp or "")
    if not m:
        return None, False
    return int(m.group(1)), bool(m.group(2))


def espn_year(slug, year):
    path = os.path.join(CACHE, "espn", f"{slug}_{year}.json")
    ttl = 6 if year >= now().year else 24 * 30
    if fresh(path, ttl):
        return jload(path, [])
    try:
        d = http(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard?dates={year}&limit=1000", timeout=60)
    except Exception as e:
        old = jload(path, None)
        if old is None:
            log(f"espn {slug} {year}: alınamadı ({type(e).__name__})")
            return []
        return old
    out = []
    for ev in d.get("events", []):
        try:
            c = ev["competitions"][0]
            if c["status"]["type"]["name"] != "STATUS_FULL_TIME":
                continue
            h = next(x for x in c["competitors"] if x["homeAway"] == "home")
            a = next(x for x in c["competitors"] if x["homeAway"] == "away")
            fh, fa = int(h["score"]), int(a["score"])
            g = {h["team"]["id"]: [0, 0], a["team"]["id"]: [0, 0]}
            for t in c.get("details") or []:
                if not t.get("scoringPlay") or t.get("shootout"):
                    continue
                tid = (t.get("team") or {}).get("id")
                if tid not in g:
                    continue
                mnt, plus = _espn_minute((t.get("clock") or {}).get("displayValue"))
                if mnt is None:
                    g[tid][0] += 0; g[tid][1] += 1000; continue   # dakika yok -> doğrulama bozulur
                first = (mnt <= 45) if not plus else (mnt <= 45)
                g[tid][0 if first else 1] += 1
            hs = g[h["team"]["id"]]; as_ = g[a["team"]["id"]]
            hh = ha = None
            if hs[0] + hs[1] == fh and as_[0] + as_[1] == fa:   # gol toplamı skorla tutuyorsa HT güvenilir
                hh, ha = hs[0], as_[0]
            out.append((ev["date"][:10], h["team"]["displayName"], a["team"]["displayName"], hh, ha, fh, fa))
        except Exception:
            continue
    jsave(path, out)
    return out


def espn_rows(slug, season, cal):
    years = [season] if cal else [season, season + 1]
    rows = []
    for y in years:
        rows += espn_year(slug, y)
    return [r for r in rows if season_of(parse_d(r[0]), cal) == season]


# ----------------------------------------------------------------------------- kaynak: Livescore
LS_URL = "https://prod-cdn-public-api.livescore.com/v1/api/app/date/soccer/{d}/3?locale=en&countryCode=TR"
LS_START = date(2025, 10, 20)   # Livescore bu tarihten öncesini vermiyor (ölçüldü)


def ls_day(d, force=False):
    """TSİ gününe ait tüm futbol maçları (sade kayıtlar). Geçmiş günler önbelleğe alınır."""
    ds = d.strftime("%Y%m%d")
    path = os.path.join(CACHE, "ls", ds + ".json")
    today = now().date()
    final = d <= today - timedelta(days=3)
    if not force and os.path.exists(path) and (final or fresh(path, 4)):
        return jload(path, [])
    try:
        j = http(LS_URL.format(d=ds), timeout=45)
    except Exception as e:
        if os.path.exists(path):
            return jload(path, [])
        log(f"livescore {ds}: alınamadı ({type(e).__name__})")
        return None
    ev = []
    for s in j.get("Stages", []):
        for e in s.get("Events", []):
            try:
                ev.append({"eid": e.get("Eid"), "sd": e.get("Esd"), "ps": e.get("Eps"), "h": e["T1"][0]["Nm"], "a": e["T2"][0]["Nm"],
                           "tr1": e.get("Tr1"), "tr2": e.get("Tr2"), "th1": e.get("Trh1"), "th2": e.get("Trh2"),
                           "sid": s.get("Sid"), "sn": s.get("Snm"), "cn": s.get("Cnm")})
            except Exception:
                continue
    jsave(path, ev)
    return ev


def ls_crawl(days_back=None, progress=True):
    """Önbelleğe eksik günleri çeker (ilk çalışma birkaç dakika sürer, sonra artımlı)."""
    import concurrent.futures as cf
    today = now().date()
    start = max(LS_START, today - timedelta(days=days_back)) if days_back else LS_START
    days = [start + timedelta(days=k) for k in range((today - start).days + 1)]
    todo = [d for d in days if not (os.path.exists(os.path.join(CACHE, "ls", d.strftime("%Y%m%d") + ".json"))
                                      and (d <= today - timedelta(days=3) or fresh(os.path.join(CACHE, "ls", d.strftime("%Y%m%d") + ".json"), 4)))]
    if progress and todo:
        log(f"livescore: {len(todo)} gün indirilecek")
    if todo and ls_day(today, force=True) is None:
        log("livescore erişilemiyor: geçmiş indirilmiyor; yalnızca football-data/ESPN kaynakları kullanılacak (fikstür ESPN'den)")
        return 0, len(todo)
    fails = 0
    with cf.ThreadPoolExecutor(5) as ex:
        for r in ex.map(ls_day, todo):
            if r is None:
                fails += 1
    return len(todo), fails


def ls_rows_by_league():
    """Önbellekteki biten maçlar -> {lig: [(tarih,ev,dep,hh,ha,fh,fa)]}, ayrıca {lig: {takım adları}}."""
    rows = defaultdict(list)
    names = defaultdict(set)
    base = os.path.join(CACHE, "ls")
    if not os.path.isdir(base):
        return rows, names
    for fn in sorted(os.listdir(base)):
        if not fn.endswith(".json"):
            continue
        for e in jload(os.path.join(base, fn), []):
            k = lig_of(e["cn"], e["sn"])
            if not k:
                continue
            names[k].add(e["h"]); names[k].add(e["a"])
            if e.get("ps") != "FT":
                continue
            try:
                fh, fa = int(e["tr1"]), int(e["tr2"])
            except Exception:
                continue
            hh = ha = None
            try:
                if e.get("th1") is not None and e.get("th2") is not None:
                    hh, ha = int(e["th1"]), int(e["th2"])
                    if hh > fh or ha > fa:
                        hh = ha = None
            except Exception:
                hh = ha = None
            ds = str(e["sd"])
            rows[k].append((f"{ds[:4]}-{ds[4:6]}-{ds[6:8]}", e["h"], e["a"], hh, ha, fh, fa))
    return rows, names


# ----------------------------------------------------------------------------- kaynak: FotMob (derin geçmiş, isteğe bağlı)
def fm_season_str(season, cal):
    return str(season) if cal else f"{season}/{season + 1}"


def fm_path(fid, season):
    return os.path.join(CACHE, "fotmob", f"{fid}_{season}.json")


def fm_rows(fid, season):
    d = jload(fm_path(fid, season), None)
    if not d:
        return []
    out = []
    for m in d.get("m", []):
        if m.get("fh") is None:
            continue
        out.append((m["d"], m["h"], m["a"], m.get("hh"), m.get("ha"), m["fh"], m["fa"]))
    return out


def fm_fixture_list(fid, season, cal):
    q = urllib.parse.quote(fm_season_str(season, cal), safe="")
    j = http(f"https://www.fotmob.com/api/data/leagues?id={fid}&season={q}&ccode3=TUR", timeout=45)
    res = []
    for m in j["fixtures"]["allMatches"]:
        st = m.get("status", {})
        if not st.get("finished") or st.get("cancelled"):
            continue
        sc = re.match(r"\s*(\d+)\s*-\s*(\d+)", st.get("scoreStr") or "")
        if not sc:
            continue
        res.append({"id": str(m["id"]), "d": st["utcTime"][:10], "h": m["home"]["name"], "a": m["away"]["name"],
                    "fh": int(sc.group(1)), "fa": int(sc.group(2))})
    return res


def fm_ht(mid):
    j = http(f"https://www.fotmob.com/api/data/matchDetails?matchId={mid}", timeout=45)
    for e in j["content"]["matchFacts"]["events"]["events"]:
        if e.get("type") == "Half" and e.get("halfStrShort") == "HT":
            return int(e["homeScore"]), int(e["awayScore"])
    return None


def fm_backfill(keys=None, max_calls=2500, budget_s=1500, seasons_back=NSEAS, pause=0.25):
    """Eksik geçmiş sezonlar için FotMob'tan maç başına HT çeker; önbelleğe yazar, kaldığı yerden devam eder."""
    t0 = time.time(); calls = 0
    cur = lambda r: season_of(now().date(), r["cal"])
    for r in REG:
        if keys and r["key"] not in keys:
            continue
        if not r["fm"] or r["fd"] or r["espn"]:
            continue
        for back in range(1, seasons_back + 1):
            s = cur(r) - back
            p = fm_path(r["fm"], s)
            d = jload(p, None)
            try:
                if d is None:
                    d = {"m": fm_fixture_list(r["fm"], s, r["cal"]), "done": False}; calls += 1
                    for m in d["m"]:
                        m.setdefault("hh", None); m.setdefault("ha", None); m["tried"] = False
                    jsave(p, d)
            except Exception as e:
                log(f"fotmob {r['key']} {s}: fikstür alınamadı ({type(e).__name__})"); continue
            pend = [m for m in d["m"] if not m.get("tried")]
            import concurrent.futures as cf
            for i in range(0, len(pend), 24):
                if calls >= max_calls or time.time() - t0 > budget_s:
                    jsave(p, d); log(f"fotmob: bütçe doldu ({calls} çağrı); sonra devam edilir"); return calls
                chunk = pend[:0] + pend[i:i + 24]
                stop = False

                def work(m):
                    try:
                        time.sleep(pause)
                        return m, fm_ht(m["id"]), None
                    except urllib.error.HTTPError as e:
                        return m, None, e.code
                    except Exception:
                        return m, None, -1
                with cf.ThreadPoolExecutor(4) as ex:
                    for m, ht, err in ex.map(work, chunk):
                        calls += 1
                        if err in (403, 429):
                            stop = True
                        elif err == -1:
                            pass            # geçici hata: bir sonraki çalışmada tekrar denenir
                        else:
                            if ht:
                                m["hh"], m["ha"] = ht
                            m["tried"] = True
                jsave(p, d)
                if stop:
                    log("fotmob: HTTP 403/429, durduruluyor (sonra devam edilir)"); return calls
            d["done"] = True; jsave(p, d)
            log(f"fotmob {r['key']} {season_lbl(s, r['cal'])}: {len(d['m'])} maç, HT bilinen {sum(1 for m in d['m'] if m.get('hh') is not None)}")
    return calls


# ----------------------------------------------------------------------------- takım adı eşleme
_STOP = {"fc", "cf", "sc", "ac", "afc", "fk", "sk", "sv", "ssc", "ss", "us", "ud", "cd", "rc", "rcd", "ca", "sd", "jk", "nk", "hnk", "gnk",
         "bk", "if", "cp", "ssd", "asd", "fsv", "tsv", "vfl", "vfb", "club", "de", "the", "calcio", "1", "04", "05", "96", "98", "1899", "1900", "1907", "1909"}
ALIAS = {
    "paris sg": "paris saint germain", "psg": "paris saint germain", "m gladbach": "monchengladbach", "gladbach": "monchengladbach",
    "borussia monchengladbach": "monchengladbach", "man city": "manchester city", "man united": "manchester united", "man utd": "manchester united",
    "nott m forest": "nottingham forest", "nottm forest": "nottingham forest", "spurs": "tottenham hotspur", "tottenham": "tottenham hotspur",
    "wolves": "wolverhampton wanderers", "wolverhampton": "wolverhampton wanderers", "newcastle": "newcastle united", "west ham": "west ham united",
    "leeds": "leeds united", "leicester": "leicester city", "norwich": "norwich city", "ath madrid": "atletico madrid", "ath bilbao": "athletic club",
    "athletic bilbao": "athletic club", "sociedad": "real sociedad", "betis": "real betis", "vallecano": "rayo vallecano", "espanol": "espanyol",
    "celta": "celta vigo", "alaves": "deportivo alaves", "inter": "internazionale", "inter milan": "internazionale", "verona": "hellas verona",
    "ein frankfurt": "eintracht frankfurt", "frankfurt": "eintracht frankfurt", "leverkusen": "bayer leverkusen", "bayern munich": "bayern munchen",
    "bayern": "bayern munchen", "dortmund": "borussia dortmund", "stuttgart": "vfb stuttgart", "mainz": "mainz 05", "fortuna dusseldorf": "dusseldorf",
    "st pauli": "st pauli", "greuther furth": "furth", "holstein kiel": "kiel", "nurnberg": "nurnberg", "hannover": "hannover 96", "koln": "koln",
    "cologne": "koln", "hertha": "hertha berlin", "hertha bsc": "hertha berlin", "kaiserslautern": "kaiserslautern", "karlsruhe": "karlsruher",
    "sp lisbon": "sporting cp", "sporting lisbon": "sporting cp", "sporting": "sporting cp", "porto": "porto", "guimaraes": "vitoria guimaraes",
    "vitoria sc": "vitoria guimaraes", "setubal": "vitoria setubal", "ajax": "ajax", "psv eindhoven": "psv", "az alkmaar": "az", "sparta rotterdam": "sparta rotterdam",
    "go ahead eagles": "go ahead eagles", "fenerbahce": "fenerbahce", "galatasaray": "galatasaray", "besiktas": "besiktas", "buyuksehyr": "basaksehir",
    "istanbul basaksehir": "basaksehir", "genclerbirligi": "genclerbirligi", "goztep": "goztep", "kasimpasa": "kasimpasa", "rizespor": "rizespor",
    "caykur rizespor": "rizespor", "olympiakos": "olympiacos", "olympiacos piraeus": "olympiacos", "paok": "paok", "aek athens": "aek athens", "panathinaikos": "panathinaikos",
    "st gilloise": "union saint gilloise", "union st gilloise": "union saint gilloise", "royale union saint gilloise": "union saint gilloise",
    "standard": "standard liege", "oud heverlee leuven": "leuven", "oh leuven": "leuven", "cercle brugge": "cercle brugge", "club brugge": "club brugge",
    "kv mechelen": "mechelen", "kv kortrijk": "kortrijk", "st truiden": "sint truiden", "sint truidense": "sint truiden", "westerlo": "westerlo",
    "marseille": "olympique marseille", "lyon": "olympique lyonnais", "olympique lyon": "olympique lyonnais", "st etienne": "saint etienne", "saint etienne": "saint etienne",
    "brest": "stade brestois", "stade brestois 29": "stade brestois", "lille": "lille", "nice": "nice", "rennes": "stade rennais", "reims": "stade de reims", "stade reims": "stade de reims",
    "clermont": "clermont foot", "paris": "paris", "le havre": "le havre", "lens": "rc lens", "strasbourg": "strasbourg", "troyes": "troyes", "ajaccio": "ajaccio", "bastia": "bastia",
    "cadiz": "cadiz", "almeria": "almeria", "las palmas": "las palmas", "leganes": "leganes", "villarreal": "villarreal", "valladolid": "real valladolid", "oviedo": "real oviedo",
    "sp gijon": "sporting gijon", "gijon": "sporting gijon", "zaragoza": "real zaragoza", "santander": "racing santander", "cordoba": "cordoba", "mirandes": "mirandes",
    "castellon": "castellon", "huesca": "huesca", "eibar": "eibar", "malaga": "malaga", "granada": "granada", "burgos": "burgos", "albacete": "albacete", "tenerife": "tenerife",
    "cultural leonesa": "cultural leonesa", "ceuta": "ceuta", "andorra": "andorra", "deportivo": "deportivo la coruna", "la coruna": "deportivo la coruna", "ferrol": "racing ferrol",
}


def fold(s):
    s = (s or "").replace("ß", "ss").replace("ı", "i").replace("İ", "i").replace("ø", "o").replace("Ø", "o").replace("æ", "ae").replace("đ", "d").replace("ł", "l")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def norm(n):
    s = re.sub(r"\([^)]*\)", " ", n or "")
    s = fold(s).lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    toks = [t for t in s.split() if t not in _STOP]
    s = " ".join(toks) if toks else s.strip()
    return ALIAS.get(s, s)


class Resolver:
    """Ham takım adı -> kanonik ad. Önce skor/tarih eşlemesinden öğrenilen sözlük, sonra benzerlik (lig adları, sonra ülke adları)."""

    def __init__(self, primary, secondary=(), learned=None):
        self.learned = learned or {}
        self.tiers = []
        for names in (primary, secondary):
            d = {}
            for c in names:
                d.setdefault(norm(c), c)
            self.tiers.append(d)
        self.memo = {}

    def _fuzzy(self, n, pool):
        if n in pool:
            return pool[n]
        best, bs = None, 0.0
        subs = []
        for cn_, c in pool.items():
            sc = SequenceMatcher(None, n, cn_).ratio()
            ta, tb = set(n.split()), set(cn_.split())
            if ta and tb and (ta <= tb or tb <= ta) and min(len(n), len(cn_)) >= 4:
                subs.append(c)
            if sc > bs:
                best, bs = c, sc
        if bs >= 0.84:
            return best
        if len(subs) == 1:
            return subs[0]
        return None

    def __call__(self, raw):
        if raw in self.learned:
            return self.learned[raw]
        if raw in self.memo:
            return self.memo[raw]
        n = norm(raw)
        res = None
        for pool in self.tiers:
            if pool:
                res = self._fuzzy(n, pool)
                if res:
                    break
        self.memo[raw] = res
        return res


def learn_names(src_rows, ref_rows):
    """Aynı lig: (tarih ±1 gün, MS skoru) ile kaynak adlarını referans adlarına oy birliğiyle eşler."""
    byscore = defaultdict(list)
    for r in ref_rows:
        byscore[(r[5], r[6])].append(r)
    votes = defaultdict(lambda: defaultdict(int))
    for r in src_rows:
        try:
            d0 = parse_d(r[0])
        except Exception:
            continue
        c = [x for x in byscore.get((r[5], r[6]), ()) if abs((parse_d(x[0]) - d0).days) <= 1]
        if len(c) == 1:
            votes[r[1]][c[0][1]] += 1
            votes[r[2]][c[0][2]] += 1
    out = {}
    for name, v in votes.items():
        best = max(v.items(), key=lambda kv: kv[1])
        if best[1] >= 1 and sum(v.values()) - best[1] <= best[1] // 2:
            out[name] = best[0]
    return out


# ----------------------------------------------------------------------------- geçmiş birleştirme
def _prefetch(use_sources, today, only=None):
    """fd ve ESPN dosyalarını paralel indirir (önbelleğe alır); sonraki okumalar anlıktır."""
    import concurrent.futures as cf
    jobs = []
    for r in REG:
        if only and r["key"] not in only:
            continue
        cur = season_of(today, r["cal"])
        for s in range(cur, cur - NSEAS - 1, -1):
            if "fd" in use_sources and r["fd"] and not r["cal"]:
                jobs.append((fd_rows, (r["fd"], s)))
            if "espn" in use_sources and r["espn"]:
                for y in ([s] if r["cal"] else [s, s + 1]):
                    jobs.append((espn_year, (r["espn"], y)))
    seen = set(); uniq = []
    for f, a in jobs:
        if (f.__name__, a) not in seen:
            seen.add((f.__name__, a)); uniq.append((f, a))
    with cf.ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda ja: ja[0](*ja[1]), uniq))


REF_SRC = {}


def build_history(use_sources=("fd", "espn", "fotmob", "ls"), progress=True, only=None):
    """Her lig için sezon bazlı en iyi kaynaktan satırlar. Dönüş: (hist, names, kaynak_raporu)
    hist[lig] = [(tarih, ev_kanonik, dep_kanonik, hh, ha, fh, fa, sezon, kaynak)]
    Kanonik ad: Livescore adı (Livescore'da olmayan ligde ESPN adı)."""
    lsr, lsn = ls_rows_by_league()
    today = now().date()
    _prefetch(use_sources, today, only)
    hist, rep, names = {}, {}, {}
    pool = defaultdict(set)
    for k, ns in lsn.items():
        pool[REGK[k]["ulke"]] |= ns
    for r in REG:
        k = r["key"]; cal = r["cal"]
        if only and k not in only:
            continue
        cur = season_of(today, cal)
        wanted = [cur - i for i in range(NSEAS + 1)]
        per = {}
        esp_all = []
        for s in wanted:
            cands = {}
            if "fd" in use_sources and r["fd"] and not cal:
                rows = fd_rows(r["fd"], s)
                if rows:
                    cands["fd"] = rows
            if "espn" in use_sources and r["espn"]:
                rows = espn_rows(r["espn"], s, cal)
                if rows:
                    cands["espn"] = rows; esp_all += rows
            if "fotmob" in use_sources and r["fm"]:
                rows = fm_rows(r["fm"], s)
                if rows:
                    cands["fotmob"] = rows
            lrows = [x for x in lsr.get(k, []) if season_of(parse_d(x[0]), cal) == s]
            if "ls" in use_sources and lrows:
                cands["ls"] = lrows
            per[s] = cands
        # referans: Livescore (varsa), yoksa ESPN
        if lsn.get(k):
            ref_rows, ref_src, ref_names = lsr.get(k, []), "ls", lsn[k]
        else:
            ref_rows, ref_src = esp_all, "espn"
            ref_names = {x[1] for x in esp_all} | {x[2] for x in esp_all}
        names[k] = set(ref_names)
        REF_SRC[k] = ref_src
        out, used = [], {}
        maps = {}
        for s, cands in per.items():
            if not cands:
                continue
            htn = {c: sum(1 for x in rows if x[3] is not None) for c, rows in cands.items()}
            mx = max(htn.values()) if htn else 0
            for c in ("fd", "espn", "fotmob", "ls"):
                if c in cands and htn[c] >= 0.85 * mx and (htn[c] > 0 or mx == 0):
                    used[s] = c
                    rows = cands[c]
                    if c == ref_src:
                        f = lambda n: n
                    else:
                        if c not in maps:
                            allc = [x for ss, cc in per.items() for x in cc.get(c, [])]
                            lm = learn_names(allc, ref_rows) if ref_rows else {}
                            rs = Resolver(ref_names, pool.get(r["ulke"], ()), lm)
                            maps[c] = rs
                        rs = maps[c]
                        f = lambda n, rs=rs: rs(n) or n
                    for x in rows:
                        out.append((x[0], f(x[1]), f(x[2]), x[3], x[4], x[5], x[6], s, c))
                    break
        out.sort(key=lambda x: (x[0], str(x[1]), str(x[2])))   # None (HT yok) içeren eşit kayıtlarda TypeError olmasın
        hist[k] = out
        rep[k] = {season_lbl(s, cal): (used.get(s), len(per[s].get(used.get(s), [])), sum(1 for x in per[s].get(used.get(s), []) if x[3] is not None))
                  for s in wanted if s in used}
    _S20_HIST["hist"] = hist        # son 20 maç için lig geçmişi (Livescore'ın eksik eski günlerini tamamlar)
    _S20.clear()
    return hist, names, rep


# ----------------------------------------------------------------------------- istatistik
def sonuc3(a, b):
    return "1" if a > b else ("2" if a < b else "X")


def team_index(hist):
    """(ülke, takım) -> [kayıt]; kayıt: dict(d, v, gf1,ga1, gf, ga, lig, sez)"""
    idx = defaultdict(list)
    for k, rows in hist.items():
        r = REGK[k]
        for d, h, a, hh, ha, fh, fa, s, src in rows:
            idx[(r["ulke"], h)].append(dict(d=d, v="H", gf1=hh, ga1=ha, gf=fh, ga=fa, lig=k, sez=s, cal=r["cal"]))
            idx[(r["ulke"], a)].append(dict(d=d, v="A", gf1=ha, ga1=hh, gf=fa, ga=fh, lig=k, sez=s, cal=r["cal"]))
    return idx


def sez_w(rec, today=None):
    today = today or now().date()
    cur = season_of(today, rec["cal"])
    return W_SEZ.get(cur - rec["sez"], 0.0)


def lig_priors(hist, today=None):
    """Her lig için ağırlıklı ev/deplasman HT gol ortalaması, İY0.5Ü oranı, HT ve MS sonuç dağılımı, İY/MS kombinasyonları."""
    today = today or now().date()
    pri = {}
    for k, rows in hist.items():
        cal = REGK[k]["cal"]; cur = season_of(today, cal)
        sw = sh = so = 0.0; hg = ag = 0.0; hd = defaultdict(float); fd_ = defaultdict(float); cb = defaultdict(float); fw = 0.0
        fhg = fag = 0.0; fto = defaultdict(float); fkg = 0.0
        lim = today.isoformat()
        for d, h, a, hh, ha, fh, fa, s, src in rows:
            w = W_SEZ.get(cur - s, 0.0)
            if w <= 0 or d >= lim:
                continue
            fw += w; fd_[sonuc3(fh, fa)] += w
            fhg += w * fh; fag += w * fa; fkg += w * (1 if (fh > 0 and fa > 0) else 0)
            for k_ in (1, 2, 3, 4):
                if fh + fa >= k_:
                    fto[k_] += w
            if hh is None:
                continue
            sw += w; hg += w * hh; ag += w * ha; so += w * (1 if hh + ha >= 1 else 0)
            hd[sonuc3(hh, ha)] += w; cb[sonuc3(hh, ha) + "/" + sonuc3(fh, fa)] += w
        if sw > 0:
            pri[k] = dict(n=sw, o05=so / sw, hg=hg / sw, ag=ag / sw,
                          ht={x: hd[x] / sw for x in "1X2"}, ft={x: fd_[x] / fw for x in "1X2"} if fw else None,
                          cb={c: cb[c] / sw for c in cb},
                          fhg=fhg / fw if fw else None, fag=fag / fw if fw else None, fto={k_: fto[k_] / fw for k_ in (1, 2, 3, 4)} if fw else None, kg=fkg / fw if fw else None)
    return pri


def tstat(idx, ulke, team, venue=None, today=None):
    """Takım için ağırlıklı ve ham sayılar (HT bilinen maçlar)."""
    today = today or now().date()
    recs = idx.get((ulke, team), [])
    o = dict(n=0, nw=0.0, sw=0.0, gf1=0.0, ga1=0.0, nft=0, nftw=0.0, fres={"W": 0.0, "D": 0.0, "L": 0.0}, hres={"W": 0.0, "D": 0.0, "L": 0.0},
             cb=defaultdict(float), raw_o05=0, raw_n=0, gff=0.0, gaf=0.0, fto={1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}, kg=0.0)
    lim = today.isoformat()
    for r in recs:
        if venue and r["v"] != venue:
            continue
        if r["d"] >= lim:
            continue
        w = sez_w(r, today)
        if w <= 0:
            continue
        o["nft"] += 1; o["nftw"] += w
        o["fres"]["W" if r["gf"] > r["ga"] else ("L" if r["gf"] < r["ga"] else "D")] += w
        o["gff"] += w * r["gf"]; o["gaf"] += w * r["ga"]          # KA-19: MS gol (atılan/yenilen) ve toplam gol >= k
        for k_ in (1, 2, 3, 4):
            if r["gf"] + r["ga"] >= k_:
                o["fto"][k_] += w
        if r["gf"] > 0 and r["ga"] > 0:                      # KA-20: karşılıklı gol
            o["kg"] += w
        if r["gf1"] is None:
            continue
        o["n"] += 1; o["nw"] += w
        hit = 1 if (r["gf1"] + r["ga1"]) >= 1 else 0
        o["sw"] += w * hit; o["raw_o05"] += hit; o["raw_n"] += 1
        o["gf1"] += w * r["gf1"]; o["ga1"] += w * r["ga1"]
        o["hres"]["W" if r["gf1"] > r["ga1"] else ("L" if r["gf1"] < r["ga1"] else "D")] += w
        cb = ("W" if r["gf1"] > r["ga1"] else ("L" if r["gf1"] < r["ga1"] else "D")) + "/" + ("W" if r["gf"] > r["ga"] else ("L" if r["gf"] < r["ga"] else "D"))
        o["cb"][cb] += w
    return o


def shrink(x_w, n_w, prior, k=K_SHRINK):
    return (x_w + k * prior) / (n_w + k)


def guven(nmin):
    return "Yüksek" if nmin >= 20 else ("Orta" if nmin >= 12 else "Düşük")


# ----------------------------------------------------------------------------- kalibrasyon ve güven etiketi
# state\kalibrasyon.json (futbol_kal.py 'kalibrasyon --yenile' üretir): geriye dönük testteki (as-of) model olasılığı -> gerçekleşen oran eşlemesi
# (kova ortalamaları üzerinde izotonik/PAV, parçalı doğrusal). Dosya yoksa olasılıklar değişmez.
KAL_FILE = os.path.join(HOME, "state", "kalibrasyon.json")
_KAL = {"d": None, "kapali": False}


def kal_yukle(force=False):
    if _KAL["d"] is None or force:
        _KAL["d"] = jload(KAL_FILE, {}) or {}
    return _KAL["d"]


def kal_kapat(kapali=True):
    """Geriye dönük test için ham model olasılıklarını almak (kalibrasyonu devre dışı bırakır)."""
    _KAL["kapali"] = kapali


def kal_uygula(kind, p):
    """kind: 'o05' | 'iy1' | 'iyX' | 'iy2' | 'ms1' | 'msX' | 'ms2'. Eşleme yoksa p aynen döner. Düzeltme en fazla ±0,08."""
    if _KAL["kapali"]:
        return p
    kn = (kal_yukle().get("maps") or {}).get(kind)
    if not kn or len(kn) < 2:
        return p
    xs = [k[0] for k in kn]
    if p <= xs[0]:
        q = kn[0][1] + (p - xs[0])
    elif p >= xs[-1]:
        q = kn[-1][1] + (p - xs[-1])
    else:
        i = max(j for j in range(len(xs)) if xs[j] <= p)
        i = min(i, len(xs) - 2)
        x0, x1 = xs[i], xs[i + 1]
        q = kn[i][1] + ((p - x0) / (x1 - x0) if x1 > x0 else 0.0) * (kn[i + 1][1] - kn[i][1])
    q += 0.001 * (p - 0.7)          # kesin artan: sıralama (eşit olasılıkta) bozulmaz
    q = min(max(q, p - 0.08), p + 0.08)
    return min(max(q, 0.01), 0.99)


def kal_dagilim(kind, d):
    """İY / MS 1-X-2 dağılımını sınıf bazında kalibre eder ve toplamı 1'e normalize eder."""
    if not d or _KAL["kapali"] or not (kal_yukle().get("maps") or {}).get(kind + "1"):
        return d
    q = {s: kal_uygula(kind + s, d[s]) for s in "1X2"}
    z = sum(q.values()) or 1.0
    return {s: v / z for s, v in q.items()}


def guven2(p, nmin, mm=0, yon=None):
    """Yeni güven etiketi: kalibre edilmiş olasılığın yön için gücü (ÜST: p, ALT: 1-p) + veri miktarı.
    Yüksek: güç >= eşik_yüksek, ev/dep ayrı HT'li maç >= 20 ve son 20 maçta takım başına >= 10 HT'li maç.
    Orta: güç >= eşik_orta ve HT'li maç >= 12.  Aksi halde Düşük (zayıf sinyal ya da az veri)."""
    e = kal_yukle().get("esik") or {}
    hi, mid = e.get("yuksek", 0.745), e.get("orta", 0.695)
    yon = yon or ("ÜST" if p >= 0.5 else "ALT")
    g = p if yon == "ÜST" else 1 - p
    if g >= hi and nmin >= e.get("yuksek_nmin", 20) and mm >= e.get("s20_min", 10):
        return "Yüksek"
    if g >= mid and nmin >= e.get("orta_nmin", 12):
        return "Orta"
    return "Düşük"


# ----------------------------------------------------------------------------- son 20 maç (tüm turnuvalar)
# Kaynak: Livescore gün listesi önbelleği (cache\ls; lig + ulusal kupa + Avrupa kupaları, ~13 ay geriye). Dostluk, kadın, genç/yedek maçları sayılmaz.
S20_N = 20          # takım başına son maç sayısı
S20_W = 0.10        # son 20 maç oranının İY 0,5 Üst olasılığındaki ağırlığı (5 sezonluk model 0,90; geriye dönük testte son 20 maç ek bilgi katmadı, bu yüzden düşük tutuldu)
S20_K = 10.0        # son 20 maç oranının lig ortalamasına çekilmesi (maç sayısı eşdeğeri)
S20_MIN = 5         # ağırlığa girmek için takım başına en az HT'li maç
_S20_EXCL = re.compile(r"women|\bu\d\d\b|youth|friendl|reserve", re.I)
_S20 = {}
_S20_HIST = {}


def s20_index(force=False):
    """Takım adı -> kronolojik kayıtlar (tarih, saha, iy_at, iy_ye, cn, sahne, eid). İY skoru bilinmeyen maç iy_at=None ile saklanır."""
    if _S20.get("idx") is not None and not force:
        return _S20
    base = os.path.join(CACHE, "ls")
    idx = defaultdict(list); seen = set()
    if os.path.isdir(base):
        for fn in sorted(os.listdir(base)):
            if not fn.endswith(".json"):
                continue
            for e in jload(os.path.join(base, fn), []):
                try:
                    if e.get("ps") not in ("FT", "AET", "AP") or e["eid"] in seen:
                        continue
                    if _S20_EXCL.search((e.get("cn") or "") + " " + (e.get("sn") or "")):
                        continue
                    seen.add(e["eid"])
                    fh, fa = int(e["tr1"]), int(e["tr2"])
                    hh = ha = None
                    if e.get("th1") is not None and e.get("th2") is not None:
                        hh, ha = int(e["th1"]), int(e["th2"])
                        if hh < 0 or ha < 0 or (e["ps"] == "FT" and (hh > fh or ha > fa)):
                            hh = ha = None
                    ds = str(e["sd"]); d = f"{ds[:4]}-{ds[4:6]}-{ds[6:8]}"
                    idx[e["h"]].append((d, "H", hh, ha, e["cn"], e["sn"], e["eid"]))
                    idx[e["a"]].append((d, "A", ha, hh, e["cn"], e["sn"], e["eid"]))
                except Exception:
                    continue
    # Livescore gün listesi eski aylarda küçük liglerde eksik (yalnızca büyük ligler/kupalar tam): ligdeki eksik maçlar lig geçmişinden (fd/ESPN/FotMob/LS) tamamlanır
    hist = _S20_HIST.get("hist") or {}
    eklenen = 0
    if hist:
        pairs = defaultdict(set)
        for nm, recs in idx.items():
            for r in recs:
                if r[1] == "H":
                    pairs[nm].add(r[0])
        for k, rows in hist.items():
            if k == "UCL":
                continue
            cnk = REGK[k]["cn"]
            for d, h, a, hh, ha, fh, fa, sez, src in rows:
                ds = pairs.get(h)
                if ds is not None and (d in ds or (parse_d(d) - timedelta(days=1)).isoformat() in ds or (parse_d(d) + timedelta(days=1)).isoformat() in ds):
                    continue
                if (hh is not None) and (hh < 0 or ha < 0 or hh > fh or ha > fa):
                    hh = ha = None
                eid = f"h:{k}:{d}:{h}:{a}"
                idx[h].append((d, "H", hh, ha, cnk, "hist " + k, eid))
                idx[a].append((d, "A", ha, hh, cnk, "hist " + k, eid))
                pairs[h].add(d); eklenen += 1
    _S20["hist_eklenen"] = eklenen
    dom = {r["cn"] for r in REG}
    amb = set()
    for nm, recs in idx.items():                     # aynı adlı iki farklı takım (ör. Arsenal İngiltere/Arjantin): aynı gün iki maç + birden çok ülke
        if len({r[4] for r in recs if r[4] in dom}) > 1:
            dd = defaultdict(int)
            for r in recs:
                dd[r[0]] += 1
            if any(v > 1 for v in dd.values()):
                amb.add(nm)
    for recs in idx.values():
        recs.sort(key=lambda r: (r[0], str(r[6])))
    normmap = defaultdict(list)
    for nm in idx:
        normmap[norm(nm)].append(nm)
    _S20.update(idx=idx, amb=amb, dom=dom, normmap=normmap, resolver=None, memo={})
    return _S20


def s20_resolve(name):
    """Fikstür takım adı -> Livescore adı (ESPN adları için norm/benzerlik); bulunamazsa None."""
    S = s20_index(); idx = S["idx"]
    if name in idx:
        return name
    if name in S["memo"]:
        return S["memo"][name]
    n = norm(name); res = None
    c = S["normmap"].get(n)
    if c:
        res = max(c, key=lambda x: len(idx[x]))
    else:
        if S["resolver"] is None:
            S["resolver"] = Resolver(list(idx.keys()))
        r = S["resolver"](name)
        if r:
            res = max(S["normmap"].get(norm(r), [r]), key=lambda x: len(idx.get(x, ())))
    S["memo"][name] = res
    return res


def s20_stats(name, tarih, cn_hint=None, n=S20_N):
    """Takımın `tarih` gününden ÖNCE oynadığı son n maç (tüm turnuvalar): bulunan maç, İY skoru bilinen maç, İY 0,5 Üst sayısı/oranı, İY gol ort."""
    S = s20_index()
    ad = s20_resolve(name)
    if not ad:
        return dict(ad=None, n=0, m=0, o05=0, p=None, gf1=None, ga1=None)
    recs = S["idx"][ad]
    if ad in S["amb"]:
        cnt = defaultdict(int)
        for r in recs:
            if r[4] in S["dom"]:
                cnt[r[4]] += 1
        home = cn_hint if cn_hint in cnt else (max(cnt, key=cnt.get) if cnt else None)
        recs = [r for r in recs if r[4] == home or r[4] not in S["dom"]]
    recs = [r for r in recs if r[0] < tarih][-n:]
    k = [r for r in recs if r[2] is not None]
    m = len(k); o = sum(1 for r in k if r[2] + r[3] >= 1)
    return dict(ad=ad, n=len(recs), m=m, o05=o, p=(o / m if m else None),
                gf1=(sum(r[2] for r in k) / m if m else None), ga1=(sum(r[3] for r in k) / m if m else None),
                ilk=(recs[0][0] if recs else None), son=(recs[-1][0] if recs else None))


def s20_match(fx, today=None):
    """Bir fikstür için iki takımın son 20 maç özeti + birleşik ortalama (iki oranın aritmetik ortalaması)."""
    t = fx.get("tarih") or (today or now().date()).isoformat()
    hint = REGK[fx["lig"]]["cn"] if fx.get("lig") in REGK else None
    a = s20_stats(fx["ev"], t, hint); b = s20_stats(fx["dep"], t, hint)
    ort = ((a["p"] + b["p"]) / 2) if (a["p"] is not None and b["p"] is not None) else None
    return dict(ev=a, dep=b, ort=ort)



MSU_HAT = ("0.5", "1.5", "2.5", "3.5")


def ms_ust_hesap(H, A, p):
    """KA-19: MS (90 dk) toplam gol k.5 Üst olasılıkları. İY 0,5 modeliyle aynı yapı: ev sahibinin evdeki + deplasmanın deplasmandaki
    geçmişi (5 sezon ağırlıklı), lig ortalamasına çekilir (k=K_SHRINK); ½·(takım oranları ort.) + ½·Poisson(λ_ev+λ_dep); p = lig + CALIB·(ham − lig).
    Bu çizgiler için ayrı geriye dönük kalibrasyon YAPILMADI (İY 0,5'teki CALIB kullanıldı); sonuçlar günlük kontrolde ölçülür."""
    if not p or not p.get("fto") or p.get("fhg") is None or (H["nftw"] <= 0 and A["nftw"] <= 0):
        return None
    lh = (shrink(H["gff"], H["nftw"], p["fhg"]) + shrink(A["gaf"], A["nftw"], p["fhg"])) / 2
    la = (shrink(A["gff"], A["nftw"], p["fag"]) + shrink(H["gaf"], H["nftw"], p["fag"])) / 2
    lam = lh + la
    out, onceki = {}, 1.0
    for k, ad in zip((1, 2, 3, 4), MSU_HAT):
        pois = 1 - sum(math.exp(-lam) * lam ** i / math.factorial(i) for i in range(k))
        rate = (shrink(H["fto"][k], H["nftw"], p["fto"][k]) + shrink(A["fto"][k], A["nftw"], p["fto"][k])) / 2
        ham = 0.5 * rate + 0.5 * pois
        pf = min(onceki, max(0.0, min(1.0, p["fto"][k] + CALIB * (ham - p["fto"][k]))))
        out[ad] = round(pf, 4); onceki = pf
    return {"p": out, "lam": round(lam, 3), "lam_ev": round(lh, 3), "lam_dep": round(la, 3), "n": min(H["nft"], A["nft"]),
            "lig": {ad: round(p["fto"][k], 4) for k, ad in zip((1, 2, 3, 4), MSU_HAT)}}


def ms_ust_oneri(mu):
    """Öneri: %65 ve üstü olan en yüksek çizgi (1.5/2.5/3.5) ÜST; hiçbiri yoksa 2.5 ALT (ALT olasılığı ≥ %60 ise) ya da 1.5 ÜST. -> (etiket, olasılık)"""
    if not mu:
        return None, None
    pp = mu["p"]
    for ad in ("3.5", "2.5", "1.5"):
        if pp.get(ad, 0) >= 0.65:
            return f"{ad} ÜST", pp[ad]
    if 1 - pp.get("2.5", 1) >= 0.60:
        return "2.5 ALT", 1 - pp["2.5"]
    return "1.5 ÜST", pp.get("1.5")


def kg_hesap(H, A, p):
    """KA-20: KG (karşılıklı gol) VAR olasılığı. MS gol modeliyle aynı yapı: ev sahibinin evdeki + deplasmanın deplasmandaki KG oranı
    (5 sezon ağırlıklı, lige çekilmiş) ve Poisson (1-e^-λev)(1-e^-λdep); ½·oran + ½·Poisson; p = lig + CALIB·(ham − lig).
    Ayrı geriye dönük kalibrasyon YAPILMADI; günlük sonuç kontrolünde (g_kg) ölçülür."""
    if not p or p.get("kg") is None or p.get("fhg") is None or (H["nftw"] <= 0 and A["nftw"] <= 0):
        return None
    lh = (shrink(H["gff"], H["nftw"], p["fhg"]) + shrink(A["gaf"], A["nftw"], p["fhg"])) / 2
    la = (shrink(A["gff"], A["nftw"], p["fag"]) + shrink(H["gaf"], H["nftw"], p["fag"])) / 2
    pois = (1 - math.exp(-lh)) * (1 - math.exp(-la))
    rate = (shrink(H["kg"], H["nftw"], p["kg"]) + shrink(A["kg"], A["nftw"], p["kg"])) / 2
    ham = 0.5 * rate + 0.5 * pois
    pf = max(0.01, min(0.99, p["kg"] + CALIB * (ham - p["kg"])))
    return {"p": round(pf, 4), "lig": round(p["kg"], 4), "n": min(H["nft"], A["nft"])}


def kg_oneri(kg):
    """-> (etiket 'KG VAR'|'KG YOK', olasılık)"""
    if not kg:
        return None, None
    return ("KG VAR", kg["p"]) if kg["p"] >= 0.5 else ("KG YOK", 1 - kg["p"])


def analyze_match(idx, pri, fx, today=None):
    """fx: dict(lig, ev, dep, ...). İY 0.5 üst olasılığı + İY/MS sonuç dağılımları. Tüm rakamlar kodla."""
    r = REGK[fx["lig"]]; u = r["ulke"]
    p = pri.get(fx["lig"])
    out = dict(fx)
    H = tstat(idx, u, fx["ev"], "H", today); A = tstat(idx, u, fx["dep"], "A", today)
    Hall = tstat(idx, u, fx["ev"], None, today); Aall = tstat(idx, u, fx["dep"], None, today)
    out.update(n_ev=H["raw_n"], n_dep=A["raw_n"], ev_o05=H["raw_o05"], dep_o05=A["raw_o05"],
               ev_n_all=Hall["raw_n"], dep_n_all=Aall["raw_n"])
    try:
        out["s20"] = s20_match(fx, today)           # son 20 maç (tüm turnuvalar)
    except Exception as e:
        log(f"son20 hesaplanamadı ({fx.get('ev')} - {fx.get('dep')}): {type(e).__name__}")
        out["s20"] = None
    if not p:
        out.update(yetersiz=True, neden="lig geçmişi yok"); return out
    # --- İY 0.5 üst
    pH = shrink(H["sw"], H["nw"], p["o05"]); pA = shrink(A["sw"], A["nw"], p["o05"])
    prate = (pH + pA) / 2
    atH = shrink(H["gf1"], H["nw"], p["hg"]); dfH = shrink(H["ga1"], H["nw"], p["ag"])
    atA = shrink(A["gf1"], A["nw"], p["ag"]); dfA = shrink(A["ga1"], A["nw"], p["hg"])
    lh = (atH + dfA) / 2; la = (atA + dfH) / 2
    ppois = 1 - math.exp(-(lh + la))
    pham = 0.5 * prate + 0.5 * ppois
    pf = p["o05"] + CALIB * (pham - p["o05"])
    # --- son 20 maç ağırlığı: 5 sezonluk sonuç korunur, son 20 maç oranı (lige çekilmiş) S20_W ağırlıkla karıştırılır
    out["p_5sez"] = pf
    s20 = out.get("s20")
    if s20 and s20["ev"]["m"] >= S20_MIN and s20["dep"]["m"] >= S20_MIN:
        sr = (shrink(s20["ev"]["o05"], s20["ev"]["m"], p["o05"], S20_K) + shrink(s20["dep"]["o05"], s20["dep"]["m"], p["o05"], S20_K)) / 2
        out["p_son20"] = sr; out["s20_agirlik"] = S20_W
        pf = (1 - S20_W) * pf + S20_W * sr
    else:
        out["p_son20"] = None; out["s20_agirlik"] = 0.0
    nmin = min(H["raw_n"], A["raw_n"])
    mm = min(s20["ev"]["m"], s20["dep"]["m"]) if s20 else 0
    pc = kal_uygula("o05", pf)                       # kalibre edilmiş İY 0,5 Üst olasılığı (ham model: p_model)
    out.update(p=pc, p_model=pf, p_ham=pham, p_oran=prate, p_poisson=ppois, lam_ev=lh, lam_dep=la, lig_o05=p["o05"],
               guven=guven2(pc, nmin, mm), guven_eski=guven(nmin), nmin=nmin, s20_min_m=mm,
               yetersiz=(H["raw_n"] < MIN_N or A["raw_n"] < MIN_N))
    if out["yetersiz"]:
        out["neden"] = f"ev sahibi evinde {H['raw_n']}, deplasman takımı deplasmanda {A['raw_n']} HT'li maç (en az {MIN_N} gerekli)"
    # --- KA-19: MS toplam gol 0.5/1.5/2.5/3.5 Üst
    try:
        out["ms_ust"] = ms_ust_hesap(H, A, p)
    except Exception as e:
        log(f"MS gol üst hesaplanamadı ({fx.get('ev')} - {fx.get('dep')}): {type(e).__name__}")
        out["ms_ust"] = None
    try:
        out["kg"] = kg_hesap(H, A, p)                    # KA-20: KG var/yok
    except Exception as e:
        log(f"KG hesaplanamadı ({fx.get('ev')} - {fx.get('dep')}): {type(e).__name__}")
        out["kg"] = None
    # --- İY ve MS dağılımı (ayrı ayrı)
    def dist(Hs, As, key_h, key_a, prior):
        # ev sahibinin evde W/D/L oranı + deplasmanın deplasmanda L/D/W oranı, lige çekilmiş
        res = {}
        for sym, hk, ak in (("1", "W", "L"), ("X", "D", "D"), ("2", "L", "W")):
            ph = shrink(Hs[key_h][hk], Hs["nw_" + key_h], prior[sym])
            pa = shrink(As[key_a][ak], As["nw_" + key_a], prior[sym])
            res[sym] = (ph + pa) / 2
        s = sum(res.values()) or 1
        return {a: b / s for a, b in res.items()}
    Hd = dict(hres=H["hres"], nw_hres=H["nw"], fres=H["fres"], nw_fres=H["nftw"])
    Ad = dict(hres=A["hres"], nw_hres=A["nw"], fres=A["fres"], nw_fres=A["nftw"])
    out["iy"] = kal_dagilim("iy", dist(Hd, Ad, "hres", "hres", p["ht"])) if p.get("ht") else None
    out["ms"] = kal_dagilim("ms", dist(Hd, Ad, "fres", "fres", p["ft"])) if p.get("ft") else None
    out["iy_ham"] = dist(Hd, Ad, "hres", "hres", p["ht"]) if p.get("ht") else None
    out["ms_ham"] = dist(Hd, Ad, "fres", "fres", p["ft"]) if p.get("ft") else None
    # --- İY/MS kombinasyonları
    combos = {}
    for c in ("W/W", "W/D", "W/L", "D/W", "D/D", "D/L", "L/W", "L/D", "L/L"):
        a = {"W": "1", "D": "X", "L": "2"}
        key = a[c[0]] + "/" + a[c[2]]
        pr = p["cb"].get(key, 0.0)
        ph = shrink(H["cb"].get(c, 0.0), H["nw"], pr)
        # deplasman takımı için perspektif: kendi W/D/L -> ev sahibi perspektifine çevir
        flip = {"W": "L", "D": "D", "L": "W"}
        ca = flip[c[0]] + "/" + flip[c[2]]
        pa = shrink(A["cb"].get(ca, 0.0), A["nw"], pr)
        combos[key] = (ph + pa) / 2
    s = sum(combos.values()) or 1
    out["combo"] = sorted(((k_, v / s) for k_, v in combos.items()), key=lambda x: -x[1])[:3]
    return out


# ----------------------------------------------------------------------------- fikstür
def hafta_sonu(today=None, ref=None):
    """Cuma-Cumartesi-Pazar tarihleri (TSİ). Pzt-Prş: yaklaşan Cuma; Cuma/Cmt/Paz: bu hafta sonu."""
    d = ref or (today or now().date())
    wd = d.weekday()
    fri = d - timedelta(days=wd - 4) if wd >= 4 else d + timedelta(days=4 - wd)
    return [fri, fri + timedelta(days=1), fri + timedelta(days=2)]


def espn_day(slug, d):
    path = os.path.join(CACHE, "espn_fx", f"{slug}_{d:%Y%m%d}.json")
    if fresh(path, 1):
        return jload(path, [])
    try:
        j = http(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard?dates={d:%Y%m%d}&limit=300", timeout=40)
    except Exception:
        return jload(path, [])
    out = []
    for ev in j.get("events", []):
        try:
            c = ev["competitions"][0]
            h = next(x for x in c["competitors"] if x["homeAway"] == "home")["team"]["displayName"]
            a = next(x for x in c["competitors"] if x["homeAway"] == "away")["team"]["displayName"]
            st = {"STATUS_SCHEDULED": "NS", "STATUS_FULL_TIME": "FT"}.get(c["status"]["type"]["name"], c["status"]["type"]["name"])
            out.append({"id": ev["id"], "utc": ev["date"], "h": h, "a": a, "st": st})
        except Exception:
            continue
    jsave(path, out)
    return out


def fixtures(days, espn_keys=()):
    """Livescore gün listesinden kayıtlı liglerin maçları (+ Livescore'da olmayan ligler için ESPN). Dönüş: (maçlar, hatalar)"""
    out = []; err = []
    for d in days:
        ev = ls_day(d, force=True)
        if ev is None:
            err.append(d.isoformat()); continue
        for e in ev:
            k = lig_of(e["cn"], e["sn"])
            if not k:
                continue
            sd = str(e["sd"])
            out.append(dict(tarih=f"{sd[:4]}-{sd[4:6]}-{sd[6:8]}", saat=f"{sd[8:10]}:{sd[10:12]}", lig=k, ev=e["h"], dep=e["a"],
                            durum=e.get("ps") or "", sahne=e["sn"], kaynak="ls"))
    want = {d.isoformat() for d in days}
    for k in espn_keys:
        slug = REGK[k]["espn"]
        seen = set()
        for dd in [days[0] - timedelta(days=1)] + list(days) + [days[-1] + timedelta(days=1)]:
            for e in espn_day(slug, dd):
                if e["id"] in seen:
                    continue
                seen.add(e["id"])
                t = datetime.fromisoformat(e["utc"].replace("Z", "+00:00")).astimezone(TZ)
                if t.date().isoformat() in want:
                    out.append(dict(tarih=t.date().isoformat(), saat=f"{t:%H:%M}", lig=k, ev=e["h"], dep=e["a"],
                                    durum=e["st"], sahne=REGK[k]["ad"], kaynak="espn"))
    out.sort(key=lambda x: (x["tarih"], x["saat"], x["lig"]))
    return out, err
