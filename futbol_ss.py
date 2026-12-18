"""⚽ Futbol SS Analiz Botu (25.11.2026) - ekran görüntüsü / maç sorusu için derin analiz işçisi. Ücretsiz kaynaklar; Grok kotası 0.

Mimari (çakışmasız): Telegram'ı YALNIZCA futbol_tgbot.py dinler (getUpdates tek süreç). Fotoğraf ve maç soruları
state\\ss_kuyruk\\ klasörüne iş dosyası olarak yazılır; bu işçi ('Futbol SS Analiz Botu' görevi) kuyruğu işler ve cevabı aynı bot
kimliğiyle sendMessage ile gönderir (sendMessage dinlemeyle çakışmaz). Yetki kontrolü dinleyicide yapılır.

Tahmin SIRASI (her maç için):
 (a) iki takımın son 5 sezonluk İY performansı (Maçkolik takım fikstürü, tüm resmi maçlar; ev sahibi evde / deplasman deplasmanda ayrı).
     5 sezon yoksa bulunan kadarı kullanılır ve mesajda yazılır.
 (b) aralarındaki son 20 maç (Maçkolik 'Aralarındaki Bütün Maçlar'): İY gol var, KG, MS 2.5 üst.
 (c) form ağırlığı: güncel sezon 1.0, önceki sezonlar 0.8/0.6/0.45/0.3; son 6 maç ×2.
 (d) kadro/sakatlık (FotMob, kayıtlı liglerde): golcü veya ilk kaleci eksikse güven bir kademe düşer (+ küçük İY düzeltmesi).
 (e) motivasyon notu: puan durumu (küme düşme / zirve yarışı), derbi listesi, 3 gün içinde başka maç (rotasyon riski).
 (f) oranlar YALNIZCA destek: iddaa maç önü (yoksa görüntüdeki oran) -> ima edilen olasılık; bizimki ≥5 puan yüksekse 'değerli'.
 (g) veri yetersiz ya da çelişkiliyse 'Veri yetersiz, pas'.
Karne: her tahmin state\\ss_karne.json'a yazılır; maç bittikten sonra (Maçkolik sonuç) tuttu/tutmadı işlenir, lig bazında isabet tutulur.
Kullanım: futbol_ss.py                 (kuyruk işçisi; tek kopya, kilit 47243)
          futbol_ss.py --test-foto resim.png [--not metin] [--tarih YYYY-MM-DD]   (Telegram'a göndermez)
          futbol_ss.py --test-mac <maçkolik_id> [--tarih YYYY-MM-DD] [--soru "KG var mı"]   (maç önü analizi; --tarih öncesi veriyle)
          futbol_ss.py --test-metin "Atalanta Inter"   |   karne [--yazdir]   |   karne-isle
"""
import difflib, json, math, os, re, socket, subprocess, sys, time, urllib.request, html as _html
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import futbol_canli as C          # env_yukle() burada çalışır
import futbol_tgbot as T
F = C.F
import futbol_korner as KR      # KA-21: korner beklentisi
try:
    import futbol_kadro as KD
except Exception:                 # kadro modülü yoksa analiz yine çalışır
    KD = None

LOGN = "futbol_ss"
KUYRUK = os.path.join(C.STATE_D, "ss_kuyruk")
HATALI = os.path.join(KUYRUK, "hatali")
KARNE = os.path.join(C.STATE_D, "ss_karne.json")
NABIZ = os.path.join(C.STATE_D, "futbol_ss_nabiz.txt")
GECMIS = os.path.join(C.STATE_D, "futbol_ss_gecmis.jsonl")
RAPOR = os.path.join(F.HOME, "rapor", "ss_karne.md")
CK = os.path.join(F.CACHE, "mackolik")
KILIT_PORT = 47243
AD = "⚽ Futbol SS Analiz Botu"
NOT = "İstatistiksel tahmindir, kesinlik yoktur; bahis tavsiyesi değildir."
REF = "https://arsiv.mackolik.com/"
MK_GUN = "https://vd.mackolik.com/livedata?date={}"
MK_H2H = "https://arsiv.mackolik.com/Comparison/AllMatches.aspx?id={}"
MK_TAKIM = "https://arsiv.mackolik.com/AjaxHandlers/TeamHandler.aspx?command=teamtabs&id={}&seasonName={}&type=1&viewType=0"
MK_STATS = "https://arsiv.mackolik.com/AjaxHandlers/MatchHandler.aspx?command=rbStats&id={}"
MK_PUAN = "https://arsiv.mackolik.com/AjaxHandlers/StandingHandler.aspx?command=matchStanding&id={}&sv=1"
SEZ_W = (1.0, 0.8, 0.6, 0.45, 0.3)
FORM_N, FORM_X = 6, 2.0
# lig bağımsız genel önseller (çekim noktası; Avrupa/dünya ligleri ortalamasına yakın, yuvarlak)
ON = dict(iy=0.70, kg=0.50, u15=0.75, u25=0.50, u35=0.27, u05=0.92, gf1_h=0.65, gf1_a=0.52, gf_h=1.45, gf_a=1.15)
K_TAKIM, K_H2H = 8.0, 6.0
DEGER_FARK = 0.05
MIN_HT = 10            # takım başına en az HT'li maç (yoksa pas)
DERBI = [("galatasaray", "fenerbahce"), ("galatasaray", "besiktas"), ("fenerbahce", "besiktas"), ("trabzonspor", "fenerbahce"),
         ("inter", "milan"), ("roma", "lazio"), ("juventus", "torino"), ("genoa", "sampdoria"), ("napoli", "roma"),
         ("real madrid", "atletico madrid"), ("barcelona", "espanyol"), ("barcelona", "real madrid"), ("sevilla", "betis"), ("athletic", "real sociedad"),
         ("arsenal", "tottenham"), ("liverpool", "everton"), ("manchester united", "manchester city"), ("liverpool", "manchester united"),
         ("chelsea", "arsenal"), ("celtic", "rangers"), ("benfica", "sporting"), ("benfica", "porto"), ("porto", "sporting"),
         ("ajax", "feyenoord"), ("ajax", "psv"), ("psg", "marsilya"), ("lyon", "saint etienne"), ("borussia dortmund", "schalke"),
         ("bayern", "borussia dortmund"), ("hamburg", "werder bremen"), ("boca juniors", "river plate"), ("flamengo", "fluminense"),
         ("corinthians", "palmeiras"), ("olympiakos", "panathinaikos"), ("club brugge", "anderlecht"), ("dinamo zagreb", "hajduk split"),
         ("crvena zvezda", "partizan"), ("rapid wien", "austria wien"), ("young boys", "basel"), ("legia", "lech")]
TR_EN = {"marsilya": "Marseille", "bayern munih": "Bayern Munich", "sporting lizbon": "Sporting CP", "kopenhag": "Copenhagen",
         "kizilyildiz": "Crvena Zvezda", "lizbon": "Lisbon", "bruj": "Club Brugge", "atletico madrid": "Atletico Madrid",
         "manchester utd": "Manchester United", "monako": "Monaco", "lion": "Lyon", "nice": "Nice", "brest": "Brest"}
SS_ISTEM = """Bu bir futbol ekran görüntüsü (iddaa bülteni, canlı skor sitesi, bahis uygulaması veya TV). Görünen bilgileri OKU, tahmin etme.
ÖNEMLİ: Görüntüde başka maçlar da görünebilir (alt/yan şerit, önerilen maçlar, bülten listesi). Yalnızca ANA maçı yaz: ekranın ortasındaki, en büyük, seçili ya da vurgulanan; skor/dakika/istatistik/oran detayı gösterilen maç. Yan şeritteki ve listedeki diğer maçları YAZMA.
Kullanıcı notunda takım adı geçiyorsa o takımların maçı ana maçtır. maclar dizisinde yalnızca 1 eleman olsun ve "ana": true yazılsın. Yalnızca şu JSON'u döndür (görünmeyen alan null):
{"maclar": [{"ana": true, "ev": "ev sahibi", "dep": "deplasman", "lig": "lig/ülke", "tarih": "GG.AA ya da null", "saat": "SS:DD ya da null",
  "dakika": sayı|null, "devre": "1Y"|"IY"|"2Y"|"MS"|"baslamadi"|null, "skor_ev": sayı|null, "skor_dep": sayı|null, "iy_ev": sayı|null, "iy_dep": sayı|null,
  "istatistik": {"sut": [ev, dep], "isabetli_sut": [ev, dep], "korner": [ev, dep], "tehlikeli_atak": [ev, dep], "kirmizi": [ev, dep]},
  "oranlar": [{"pazar": "ör. İY 0.5 Alt/Üst, Alt/Üst 2.5, KG", "secenek": "Üst|Alt|Var|Yok|1|X|2", "oran": 1.85}]}],
 "emin": "yuksek"|"orta"|"dusuk"}
Sayıları rakamla yaz; görünmeyen istatistik anahtarlarını hiç yazma."""


def log(m):
    F.log(F.redact(m), LOGN)


def pct(p):
    return "-" if p is None else f"%{p * 100:.0f}"


# ------------------------------------------------------------------ Maçkolik erişim (önbellekli)
_SON = [0.0]


def mk_al(url, ad=None, ttl_h=None, js=False):
    p = os.path.join(CK, ad) if ad else None
    if p and ttl_h is not None and os.path.exists(p) and (ttl_h < 0 or time.time() - os.path.getmtime(p) < ttl_h * 3600):
        t = open(p, encoding="utf-8").read()
        return json.loads(t) if js else t
    son = None
    for deneme in range(3):
        try:
            gec = time.time() - _SON[0]
            if gec < 0.4:
                time.sleep(0.4 - gec)                 # Maçkolik'i yormamak için istekler arası kısa bekleme
            _SON[0] = time.time()
            t = C.http(url, timeout=30, ref=REF, js=False)
            if p:
                os.makedirs(CK, exist_ok=True)
                open(p, "w", encoding="utf-8").write(t)
            return json.loads(t) if js else t
        except Exception as e:
            son = e; time.sleep(2.5 * (deneme + 1))
    log(f"Maçkolik isteği başarısız ({type(son).__name__} {getattr(son, 'code', '')}): {url.split('?')[0].rsplit('/', 1)[-1]}")
    if p and os.path.exists(p):           # ağ hatası: eski önbellek
        t = open(p, encoding="utf-8").read()
        return json.loads(t) if js else t
    raise son


def gun_listesi(d):
    """Maçkolik günlük futbol listesi (yalnızca futbol satırları)."""
    bug = F.now().date()
    ttl = -1 if d < bug - timedelta(days=2) else (0.15 if d >= bug - timedelta(days=1) else 6)
    try:
        j = mk_al(MK_GUN.format(d.strftime("%d/%m/%Y")), f"gun_{d.isoformat()}.json", ttl, js=True)
    except Exception as e:
        log(f"Maçkolik gün listesi alınamadı {d}: {type(e).__name__}"); return []
    return [r for r in j.get("m", []) if len(r) > 36 and isinstance(r[36], list) and len(r[36]) > 11 and r[36][11] == 1]


def satir_dict(r):
    return dict(mkid=r[0], ev_id=r[1], ev=r[2], dep_id=r[3], dep=r[4], durum=r[5], dk=r[6], iy=r[7], g=(int(r[12] or 0), int(r[13] or 0)),
                saat=r[16], tarih=datetime.strptime(r[35], "%d/%m/%Y").date().isoformat(), ulke=r[36][1], lig=r[36][3], sezon=str(r[36][5] or ""),
                lig_kod=r[36][9])


# FB-9: SS eşleştirmesine özel hariç listesi. C.HARIC'ten farkı: profesyonel B / II / Jong takımları (Eerste Divisie, 3. Liga,
# Segunda vb.) ELENMEZ. Kadın, genç (U15-U23), hazırlık, futbol dışı sporlar yine elenir. Canlı/günlük filtre (C.HARIC) değişmedi.
SS_HARIC = re.compile(r"\((K|U\d\d|E)\)|\bU-?(1[5-9]|2[0-3])\b|kad[ıi]n|women|wom\.|gen[çc]ler|youth|junior|"
                      r"haz[ıi]rl[ıi]k|friendl|basketbol|basketball|bnxt|euroleague|nba\b|voleybol|hentbol|futsal|plaj|esoccer|e-futbol|simul",
                      re.I)
# Rezerv işareti uyuşmazsa (biri Jong/II/B, diğeri A takım) benzerlik bu katsayıyla düşer: A takım ile rezerv takım karışmasın.
REZ_CEZA = 0.35   # iki takımın ortalaması: (0.35 + 1.0) / 2 = 0.675 < 0.72 eşik


def ss_takim(ad):
    """Takım adı -> (çekirdek ad, rezerv_mi). 'Jong X', 'X II', 'X B' rezerv sayılır ve işaret atılır.
    İstisna: adı 'II' ile biten ama rezerv olmayan kulüpler (Willem II) rezerv sayılmaz."""
    n = C.nk(ad)
    t = n.split()
    rez = False
    if len(t) > 1 and t[0] == "jong":
        rez = True; t = t[1:]
    if len(t) > 1 and t[0] == "fc":
        t = t[1:]
    if len(t) > 1 and t[-1] in ("ii", "b") and " ".join(t) not in SS_II_KULUP:
        rez = True; t = t[:-1]
    if len(t) > 1 and t[-1] == "jong":          # nadir: 'PSV Jong'
        rez = True; t = t[:-1]
    return (" ".join(t) or n), rez


SS_II_KULUP = {"willem ii"}
SS_GENC = re.compile(r"\((U\d\d)\)|\bU-?(1[5-9]|2[0-3])\b|gen[çc]ler|youth|junior", re.I)


def _ss_genc_uyumsuz(sorgu, aday):
    """Sorgudaki takım genç takım (U19 vb.) ama aday A takımsa True: genç takım sorgusu A takımla eşleşmesin."""
    return bool(SS_GENC.search(sorgu or "")) and not SS_GENC.search(aday or "")


def ss_benzer(a, b):
    """SS için takım benzerliği: Jong X ~ X II ~ X B; rezerv işareti yalnız bir tarafta varsa ceza."""
    ca, ra = ss_takim(a)
    cb, rb = ss_takim(b)
    if not ca or not cb:
        return 0.0
    if ca == cb or ca in cb or cb in ca:
        s = 1.0
    else:
        s = difflib.SequenceMatcher(None, ca, cb).ratio()
        # 'Jong AZ' ~ 'AZ Alkmaar II': kısa çekirdek diğerinin ilk kelimesiyse güçlü eşleşme
        ta, tb = ca.split(), cb.split()
        if (len(ta) == 1 and tb and ta[0] == tb[0] and len(ta[0]) >= 2) or (len(tb) == 1 and ta and tb[0] == ta[0] and len(tb[0]) >= 2):
            s = max(s, 0.9)
    if ra != rb:
        s *= REZ_CEZA
    if _ss_genc_uyumsuz(a, b):
        s *= REZ_CEZA
    return s


def _ss_kapsar_eski(ad, tt):
    """Metin modunun önceki kuralı (değişmedi): adı >=4 harflik kelimeleri metinde geçiyor mu."""
    tk = [w for w in C.nk(ad).split() if len(w) >= 4 and w not in T.GENEL]
    return sum(1 for w in tk if w in tt or any(x.startswith(w) for x in tt)) / len(tk) if tk else 0.0


def _ss_metin_rez(metin):
    """Metindeki kelimeler ve her birinin rezerv işaretli olup olmadığı -> [(kelime, rez)].
    'jong' kendisinden sonraki kelimeyi, 'ii'/'b' kendisinden önceki kelimeyi rezerv yapar (Willem II hariç)."""
    t = C.nk(metin).split()
    out = []
    for i, w in enumerate(t):
        rez = (i > 0 and t[i - 1] == "jong") or \
              (i + 1 < len(t) and t[i + 1] in ("ii", "b") and " ".join(t[i:i + 2]) not in SS_II_KULUP)
        out.append((w, rez))
    return out


def ss_kapsar(ad, metin, tt=None):
    """Metin modu kapsama. Aday rezerv (Jong/II/B) değilse önceki kural aynen. Aday rezervse çekirdek adın kelimeleri
    (kısa 'psv', 'az' dahil) metinde aranır ve metinde o takım Jong/II/B işaretli olmalıdır."""
    if tt is None:
        tt = set(C.nk(metin).split())
    c, rez = ss_takim(ad)
    if not rez:
        return _ss_kapsar_eski(ad, tt)
    tk = [w for w in c.split() if len(w) >= 2 and w not in T.GENEL and w not in ("jong", "ii", "b")]
    if not tk:
        return 0.0
    mt = _ss_metin_rez(metin)
    gecen, rez_isaretli = 0, False
    for w in tk:
        hit = [r for x, r in mt if x == w or (len(w) >= 4 and x.startswith(w))]
        if hit:
            gecen += 1
            if any(hit):
                rez_isaretli = True
    if not gecen or not rez_isaretli:      # metinde Jong/II/B yoksa rezerv aday bu metnin maçı değildir
        return 0.0
    return gecen / len(tk)


def mac_ara(ev=None, dep=None, metin=None, tarih=None):
    """Dün…7 gün sonrası (+ görüntüdeki tarih) Maçkolik listelerinde maçı arar -> (satır dict, benzerlik) | (None, en iyi)."""
    bug = F.now().date()
    gunler = []
    if tarih:
        gunler.append(tarih)
    gunler += [bug + timedelta(days=k) for k in (0, 1, -1, 2, 3, 4, 5, 6, 7)]
    best, bs = None, 0.0
    tt = set(C.nk(metin).split()) if metin else None
    for i, d in enumerate(dict.fromkeys(gunler)):
        for r in gun_listesi(d):
            try:
                if SS_HARIC.search(r[2] + " " + r[4] + " " + f"{r[36][1]} {r[36][3]}"):
                    continue
                if metin:
                    if SS_GENC.search(metin):  # genç takım (U19 vb.) sorgusu: genç maçlar zaten hariç, A takıma düşmesin
                        continue
                    sh, sa = ss_kapsar(r[2], metin, tt), ss_kapsar(r[4], metin, tt)
                    if sh <= 0 or sa <= 0:
                        continue
                    s = 0.75 + 0.25 * (sh + sa) / 2
                else:
                    s = (ss_benzer(ev, r[2]) + ss_benzer(dep, r[4])) / 2
                    s = max(s, (ss_benzer(ev, r[4]) + ss_benzer(dep, r[2])) / 2 - 0.05)
                s -= 0.01 * i          # eşitlikte öncelikli gün
                if s > bs:
                    best, bs = r, s
            except Exception:
                continue
    return (satir_dict(best), bs) if best is not None and bs >= 0.72 else (None, bs)


# ------------------------------------------------------------------ ayrıştırma
def _tx(s):
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s or "")).replace("\xa0", " ")).strip()


def _skor(s):
    m = re.search(r"(\d+)\s*-\s*(\d+)", s or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def sezonlar(sezon, n=5):
    m = re.match(r"(\d{4})/(\d{4})", sezon or "")
    if m:
        y = int(m.group(1)); return [f"{y - i}/{y - i + 1}" for i in range(n)]
    m = re.match(r"(\d{4})", sezon or "")
    if m:
        y = int(m.group(1)); return [str(y - i) for i in range(n)]
    y = F.now().year if F.now().month >= 7 else F.now().year - 1
    return [f"{y - i}/{y - i + 1}" for i in range(n)]


def takim_fikstur(tid, sezon, guncel):
    """Bir takımın bir sezondaki maçları -> [dict(d, v('H'|'A'), gf, ga, gf1, ga1, rakip, kod)] (oynanmamışlar dahil: gf None)."""
    ad = f"tm_{tid}_{sezon.replace('/', '-')}.html"
    t = mk_al(MK_TAKIM.format(tid, sezon), ad, 8 if guncel else -1)
    out = []
    for blok in re.findall(r'<tr class="row alt[^>]*>.*?</tr>', t, re.S):
        try:
            v = re.search(r"side='(home|away)'", blok)
            tds = re.findall(r"<td[^>]*>(.*?)</td>", blok, re.S)
            d = re.match(r"\s*(\d{1,2})\.(\d{2})\.(\d{4})", _tx(tds[0]))
            if not v or not d:
                continue
            dd = date(int(d.group(3)), int(d.group(2)), int(d.group(1)))
            sk = re.search(r'/Mac/(\d+)/[^"]*"[^>]*>\s*(\d+)\s*-\s*(\d+)', blok)
            ht = None
            for x in tds:
                xt = _tx(x)
                mm = re.fullmatch(r"(?:IY\s*)?(\d+)\s*-\s*(\d+)", xt)
                if mm and "/Mac/" not in x:
                    ht = (int(mm.group(1)), int(mm.group(2))); break
            kod = None
            km = re.search(r"Puan-Durumu/[^>]*>([^<]+)<", blok)
            if km:
                kod = km.group(1).strip()
            rk = re.findall(r"Takim/(\d+)/", blok)
            rakip = next((int(x) for x in rk if int(x) != int(tid)), None)
            ev_mi = v.group(1) == "home"
            if sk:
                h, a = int(sk.group(2)), int(sk.group(3))
                gf, ga = (h, a) if ev_mi else (a, h)
                gf1 = ga1 = None
                if ht:
                    gf1, ga1 = (ht[0], ht[1]) if ev_mi else (ht[1], ht[0])
                out.append(dict(d=dd.isoformat(), v="H" if ev_mi else "A", gf=gf, ga=ga, gf1=gf1, ga1=ga1, rakip=rakip, kod=kod, mid=int(sk.group(1))))
            else:
                out.append(dict(d=dd.isoformat(), v="H" if ev_mi else "A", gf=None, ga=None, gf1=None, ga1=None, rakip=rakip, kod=kod, mid=None))
        except Exception:
            continue
    return out


def takim_gecmis(tid, sezon, once):
    """5 sezon (bulunan kadar) oynanmış maçlar, 'once' tarihinden önce. -> (maçlar, sezon sayısı, gelecek maçlar)"""
    tum, sez_n, gelecek = [], 0, []
    for i, s in enumerate(sezonlar(sezon)):
        try:
            ms = takim_fikstur(tid, s, i == 0)
        except Exception as e:
            log(f"takım {tid} {s} alınamadı: {type(e).__name__}"); ms = []
        oyn = [dict(m, si=i) for m in ms if m["gf"] is not None and m["d"] < once]
        if oyn:
            sez_n += 1
        tum += oyn
        if i == 0:
            gelecek = [m for m in ms if m["d"] >= once]
    seen, out = set(), []
    for m in sorted(tum, key=lambda x: x["d"]):
        k = (m["d"], m.get("mid"))
        if k not in seen:
            seen.add(k); out.append(m)
    return out, sez_n, gelecek


def h2h_maclar(mkid, ev_id, once):
    t = mk_al(MK_H2H.format(mkid), f"h2h_{mkid}.html", 12)
    out = []
    for blok in re.findall(r'<tr class="alt[12]">(.*?)</tr>', t, re.S):
        tds = re.findall(r"<td([^>]*)>(.*?)</td>", blok, re.S)
        try:
            d = re.match(r"(\d{1,2})\.(\d{2})\.(\d{4})", _tx(tds[2][1]))
            dd = date(int(d.group(3)), int(d.group(2)), int(d.group(1))).isoformat()
            if dd >= once:
                continue
            ids = [int(x) for x in re.findall(r"Takim/(\d+)/", blok)]
            sk = _skor(_tx(tds[7][1])); ht = _skor(_tx(tds[10][1]))
            if not sk or len(ids) < 2:
                continue
            ev_evde = ids[0] == int(ev_id)
            out.append(dict(d=dd, lig=re.sub(r'.*title="([^"]*)".*', r"\1", tds[1][0]) if "title" in tds[1][0] else _tx(tds[1][1]),
                            h=sk[0], a=sk[1], hh=ht[0] if ht else None, ha=ht[1] if ht else None, ev_evde=ev_evde))
        except Exception:
            continue
    out.sort(key=lambda x: x["d"], reverse=True)
    return out[:20]


def puan_durumu(mkid):
    try:
        t = mk_al(MK_PUAN.format(mkid), f"puan_{mkid}.html", 6)
    except Exception:
        return []
    rows = []
    for blok in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S):
        c = [_tx(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", blok, re.S)]
        c = [x for x in c if x != ""]
        if len(c) >= 7 and c[0].isdigit() and all(re.fullmatch(r"-?\d+", x) for x in c[2:7]):
            rows.append(dict(sira=int(c[0]), ad=c[1], o=int(c[2]), p=int(c[6])))
    # ilk tablo (lig) - tekrarlayan sıra 1 gelirse dur
    out = []
    for r in rows:
        if out and r["sira"] == 1:
            break
        out.append(r)
    return out


# ------------------------------------------------------------------ istatistik
def agirlik(ms):
    """Sezon ağırlığı × son 6 maç çarpanı."""
    n = len(ms)
    return [SEZ_W[m["si"]] * (FORM_X if i >= n - FORM_N else 1.0) for i, m in enumerate(ms)]


def ozet(ms, venue=None):
    """Ağırlıklı oranlar + ham sayılar."""
    o = dict(n=0, nht=0, w=0.0, wht=0.0, iy=0.0, kg=0.0, u15=0.0, u25=0.0, u35=0.0, gf=0.0, ga=0.0, gf1=0.0, ga1=0.0,
             u05=0.0, r_iy=0, r_kg=0, r_u25=0, sez=len({m["si"] for m in ms if not venue or m["v"] == venue}))
    W = agirlik(ms)
    for m, w in zip(ms, W):
        if venue and m["v"] != venue:
            continue
        top = m["gf"] + m["ga"]
        o["n"] += 1; o["w"] += w
        o["kg"] += w * (m["gf"] > 0 and m["ga"] > 0); o["u05"] += w * (top >= 1); o["u15"] += w * (top >= 2); o["u25"] += w * (top >= 3); o["u35"] += w * (top >= 4)
        o["gf"] += w * m["gf"]; o["ga"] += w * m["ga"]
        o["r_kg"] += (m["gf"] > 0 and m["ga"] > 0); o["r_u25"] += (top >= 3)
        if m["gf1"] is not None:
            o["nht"] += 1; o["wht"] += w
            o["iy"] += w * (m["gf1"] + m["ga1"] >= 1); o["gf1"] += w * m["gf1"]; o["ga1"] += w * m["ga1"]
            o["r_iy"] += (m["gf1"] + m["ga1"] >= 1)
    return o


def sh(x, n, prior, k=K_TAKIM):
    return (x + k * prior) / (n + k)


def karisik(ev_o, ev_t, key, nkey, prior):
    """Ev sahibi için 0.6·(ev maçları) + 0.4·(tüm maçlar), lige-bağımsız önsele çekilmiş."""
    a = sh(ev_o[key], ev_o[nkey], prior); b = sh(ev_t[key], ev_t[nkey], prior)
    return 0.6 * a + 0.4 * b


def form_txt(ms):
    son = [m for m in ms if m["gf1"] is not None][-FORM_N:]
    return f"{sum(1 for m in son if m['gf1'] + m['ga1'] >= 1)}/{len(son)}" if son else "-"


def guven_et(guc, nmin, h2h_uyum, kadro_eksik):
    sev = 2 if (guc >= 0.72 and nmin >= 40 and h2h_uyum) else 1 if (guc >= 0.62 and nmin >= 20) else 0
    if kadro_eksik:
        sev = max(0, sev - 1)
    return ("Düşük", "Orta", "Yüksek")[sev]


MK_LIG = {"AL1": "GER1", "AL2": "GER2", "BEL": "BEL1", "FR1": "FRA1", "FR2": "FRA2", "HOL": "NED1", "POR": "POR1", "TSL": "TUR1",
          "YUN": "GRE1", "İNP": "ENG1", "İNCL": "ENG2", "İN1": "ENG3", "İN2": "ENG4", "İBSL": "ENG5", "İKP": "SCO1", "İKCL": "SCO2",
          "İS1": "ESP1", "İS2": "ESP2", "İTA": "ITA1", "İTB": "ITA2"}      # KA-21: Maçkolik lig kodu -> futbol_lib (football-data) ligi


def lig_anahtar(m):
    if m.get("lig_kod") in MK_LIG:
        return MK_LIG[m["lig_kod"]]
    for r in F.REG:
        if r["ulke"] == m["ulke"] and (m["lig"].lower() in r["bases"] or m["lig"].lower() == r["ad"].lower()):
            return r["key"]
    return None


def korner_al(mid):
    """KA-21: bitmiş maçın Maçkolik istatistiğinden (ev, dep) korner; kalıcı önbellek."""
    try:
        h = mk_al(MK_STATS.format(mid), f"st_{mid}.html", -1)
    except Exception:
        return None
    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h or ""))
    mm = re.search(r"(\d+)\s+Köşe Vuruşu\s+(\d+)", txt)
    return (int(mm.group(1)), int(mm.group(2))) if mm else None


def korner_bul(m, Hm, Am, once):
    """KA-21: önce football-data (5 sezon, ev/dep ayrı, H2H, form), yoksa Maçkolik maç istatistiği."""
    key = lig_anahtar(m)
    def en(ad):
        return TR_EN.get(C.nk(ad), ad)
    k = {"yok": "bu lig için ücretsiz geçmiş korner verisi yok"}
    if key:
        try:
            k = KR.korner_hesap(key, en(m["ev"]), en(m["dep"]), once)
        except Exception as e:
            k = {"yok": f"hesap hatası ({type(e).__name__})"}
    if k.get("yok"):
        try:
            k2 = KR.korner_mk(m["ev"], m["dep"], Hm, Am, korner_al)
            if not k2.get("yok"):
                return k2
            k = {"yok": k["yok"] + "; " + k2["yok"]}
        except Exception as e:
            log(f"korner yedek hatası {type(e).__name__}")
    k["ev"] = m["ev"]; k["dep"] = m["dep"]
    return k


def kadro_bul(m, lam1_ev, lam1_dep, p_iy):
    """FotMob kadro (yalnızca kayıtlı liglerde). -> (metin, eksik_onemli(bool), düzeltme)"""
    if KD is None:
        return "kadro modülü yok", False, 0.0
    key = None
    for r in F.REG:
        if r["ulke"] == m["ulke"] and (m["lig"].lower() in r["bases"] or m["lig"].lower() == r["ad"].lower()):
            key = r["key"]; break
    if not key:
        return "kadro verisi yok (bu lig FotMob eşlemesinde değil)", False, 0.0
    def en(ad):
        return TR_EN.get(C.nk(ad), ad)
    fx = dict(lig=key, tarih=m["tarih"], ev=en(m["ev"]), dep=en(m["dep"]), lam_ev=lam1_ev, lam_dep=lam1_dep, p=p_iy)
    try:
        k = KD.mac_kadro(fx)
    except Exception as e:
        return f"kadro verisi yok (hata: {type(e).__name__})", False, 0.0
    r = {"kadro": k, "p": p_iy}
    eksik = any(x["onem"] == "onemli" and (x.get("kaleci") or (x.get("pay") or 0) >= 0.12) for x in k["ev"] + k["dep"]) if k["var"] else False
    txt = (KD.kadro_metin(r) or "").replace("Kadro: ", "")
    return txt, eksik, (k["duz"] if k["var"] else 0.0)


def motivasyon(m, gel_ev, gel_dep):
    notlar = []
    tab = puan_durumu(m["mkid"])
    if tab:
        n = len(tab)
        def bul(ad):
            b = max(tab, key=lambda r: C.benzer(ad, r["ad"]))
            return b if C.benzer(ad, b["ad"]) >= 0.8 else None
        lider = tab[0]["p"]; dusme = tab[-4]["p"] if n >= 8 else None
        for ad in (m["ev"], m["dep"]):
            r = bul(ad)
            if not r:
                continue
            s = f"{ad} {r['sira']}./{n} ({r['p']} p)"
            if r["sira"] <= 2 or lider - r["p"] <= 3:
                s += " zirve yarışı"
            elif dusme is not None and (r["sira"] > n - 3 or r["p"] - dusme <= 3):
                s += " düşme hattı"
            notlar.append(s)
    a, b = C.nk(m["ev"]), C.nk(m["dep"])
    for x, y in DERBI:
        if (x in a and y in b) or (x in b and y in a):
            notlar.append("derbi"); break
    d0 = date.fromisoformat(m["tarih"])
    for ad, gel in ((m["ev"], gel_ev), (m["dep"], gel_dep)):
        yak = [g for g in gel if g["d"] != m["tarih"] and abs((date.fromisoformat(g["d"]) - d0).days) <= 3]
        if yak:
            notlar.append(f"rotasyon riski: {ad} {yak[0]['d'][8:]}.{yak[0]['d'][5:7]}'de de oynuyor")
    return "; ".join(notlar) if notlar else "puan durumu/derbi/yoğun fikstür sinyali yok"


def oran_destek(m, ss_oran):
    """iddaa maç önü (KG dahil) ya da görüntüdeki oranlar -> {'iy05','ms25','kg': ima edilen olasılık, '_k': kaynak, '_t': oran metni}"""
    out = {}
    try:
        pre = C.mac_onu_guncelle()
        pe = C.pre_bul(pre, m["ev"], m["dep"])
        if pe:
            o = pe.get("o", {})
            for k in ("iy05", "ms25", "kg", "ms15", "ms35"):
                if o.get(k) is not None:
                    out[k] = o[k]
            t = []
            if o.get("iy05_ust"): t.append(f"İY 0.5Ü {o['iy05_ust']}")
            if o.get("ms25_ust"): t.append(f"2.5Ü {o['ms25_ust']}")
            if o.get("kg_var"): t.append(f"KG Var {o['kg_var']}")
            out["_k"] = "iddaa maç önü"; out["_t"] = ", ".join(t)
    except Exception as e:
        log("iddaa oran hatası " + type(e).__name__)
    if not out and ss_oran:
        cift = {}
        for x in ss_oran:
            try:
                pz = C.nk(str(x.get("pazar"))); sc = C.nk(str(x.get("secenek"))); od = float(str(x.get("oran")).replace(",", "."))
            except Exception:
                continue
            if "kg" in pz or "karsilikli" in pz:
                cift.setdefault("kg", {})["ust" if "var" in sc else "alt"] = od
            elif ("iy" in pz or "ilk" in pz) and "0 5" in pz:
                cift.setdefault("iy05", {})["ust" if "ust" in sc else "alt"] = od
            elif "2 5" in pz:
                cift.setdefault("ms25", {})["ust" if "ust" in sc else "alt"] = od
        for k, v in cift.items():
            if "ust" in v and "alt" in v:
                out[k] = C.p_over(v["alt"], v["ust"])
            elif "ust" in v and v["ust"] > 1:
                out[k] = min(0.97, 1 / v["ust"] / 1.06)
        if out:
            out["_k"] = "ekran görüntüsündeki oran"
            et = {"iy05": "İY 0.5Ü", "ms25": "2.5Ü", "kg": "KG Var"}
            out["_t"] = ", ".join(f"{et[k]} {v.get('ust')}" for k, v in cift.items() if v.get("ust"))
    return out


# ------------------------------------------------------------------ analiz
def ms_1x2(le, ld):
    """Poisson (bağımsız) MS 1/X/2 olasılıkları."""
    pe = [math.exp(-le) * le ** i / math.factorial(i) for i in range(11)]
    pd = [math.exp(-ld) * ld ** i / math.factorial(i) for i in range(11)]
    p1 = sum(pe[i] * pd[j] for i in range(11) for j in range(11) if i > j)
    px = sum(pe[i] * pd[i] for i in range(11))
    z = p1 + px + sum(pe[i] * pd[j] for i in range(11) for j in range(11) if i < j)
    return p1 / z, px / z, 1 - (p1 + px) / z


def iyms_dagilim(l1e, l1d, le, ld, n=9):
    """Yalnız gösterim: analiz() içinde hesaplanmış beklenen goller (İY: l1e+l1d, MS: le+ld) üzerinden Poisson İY/MS 9 kombinasyonu.
    2. yarı beklentisi = MS - İY (en az 0.05). -> ({'1/1': p, ...}, {'1': p, 'X': p, '2': p} İY sonucu)"""
    l2e, l2d = max(le - l1e, 0.05), max(ld - l1d, 0.05)
    def fark(a, b):
        pa = [math.exp(-a) * a ** i / math.factorial(i) for i in range(n)]
        pb = [math.exp(-b) * b ** i / math.factorial(i) for i in range(n)]
        d = {}
        for i in range(n):
            for j in range(n):
                d[i - j] = d.get(i - j, 0.0) + pa[i] * pb[j]
        z = sum(d.values()) or 1.0
        return {k: v / z for k, v in d.items()}
    d1, d2 = fark(l1e, l1d), fark(l2e, l2d)
    sym = lambda x: "1" if x > 0 else ("X" if x == 0 else "2")
    kom, iy = {}, {"1": 0.0, "X": 0.0, "2": 0.0}
    for a, pa in d1.items():
        iy[sym(a)] += pa
        for b, pb in d2.items():
            k = sym(a) + "/" + sym(a + b)
            kom[k] = kom.get(k, 0.0) + pa * pb
    return kom, iy


# Yönetici/kurucu SS'i: atıldığı konuya göre yalnız o pazarın analizi (sunum katmanı; hesaplar aynı). "konu" işareti = konu filtreli cevap (canlı ek blok yok).
KONU_TIP = {"IY05": {"iy"}, "IYKORNER": {"kor_iy"}, "IYMS": {"iyms"}, "MS": {"ms", "1x2"}, "KG": {"kg"}}


def is_tip(is_):
    """Kuyruk işinden pazar kümesi. Yönetici + pazar konusu -> o konunun pazarı; diğer her durumda (UYE, GUNLUK, CANLI, SONUC, SS, bilinmeyen,
    'konu' alanı olmayan eski işler) eskisi gibi metindeki soru tipi (yoksa None = tam analiz)."""
    k = is_.get("konu")
    if is_.get("yonetici") and k in KONU_TIP:
        return set(KONU_TIP[k]) | {"konu"}
    return T.soru_tipi((is_.get("notu") if is_.get("tur") == "foto" else is_.get("metin")) or "")


def analiz(m, ss=None, once=None, tip=None):
    """m: satir_dict. ss: görüntüden okunan maç (oran/istatistik). once: bu tarihten önceki veri (geri test).
    tip: None (tam cevap) ya da {'iy','kg','ms','1x2'} alt kümesi (yalnız sorulan pazar, kısa cevap). -> (metin, kayıt)"""
    once = once or m["tarih"]
    ss = ss or {}
    Hm, Hs, Hgel = takim_gecmis(m["ev_id"], m["sezon"], once)
    Am, As, Agel = takim_gecmis(m["dep_id"], m["sezon"], once)
    try:
        h2 = h2h_maclar(m["mkid"], m["ev_id"], once)
    except Exception as e:
        log(f"H2H alınamadı {m['mkid']}: {type(e).__name__}"); h2 = []
    Hv, Ht = ozet(Hm, "H"), ozet(Hm)
    Av, At = ozet(Am, "A"), ozet(Am)
    bas = f"⚽ {m['ev']} - {m['dep']} ({m['ulke']} {m['lig']}) · {m['tarih'][8:]}.{m['tarih'][5:7]} {m['saat']} TSİ"
    kayit = dict(mkid=m["mkid"], tarih=m["tarih"], saat=m["saat"], ulke=m["ulke"], lig=m["lig"], ev=m["ev"], dep=m["dep"])
    veri = (f"Veri: {m['ev']} {Hs} sezon {Ht['n']} maç (evde {Hv['nht']} HT'li, İY gol {pct(Hv['r_iy'] / Hv['nht']) if Hv['nht'] else '-'}); "
            f"{m['dep']} {As} sezon {At['n']} maç (deplasmanda {Av['nht']} HT'li, İY gol {pct(Av['r_iy'] / Av['nht']) if Av['nht'] else '-'})")
    h2_ht = [x for x in h2 if x["hh"] is not None]
    if h2:
        veri += (f"; H2H son {len(h2)} maç: İY gol {sum(1 for x in h2_ht if x['hh'] + x['ha'] >= 1)}/{len(h2_ht)}"
                 f", KG {sum(1 for x in h2 if x['h'] > 0 and x['a'] > 0)}/{len(h2)}, 2.5Ü {sum(1 for x in h2 if x['h'] + x['a'] >= 3)}/{len(h2)}")
    else:
        veri += "; H2H: aralarında maç bulunamadı"
    if Ht["nht"] < MIN_HT or At["nht"] < MIN_HT:
        kayit.update(pas=True)
        return "\n".join([bas, f"⛔ Veri yetersiz, pas — İY skoru bilinen maç: {m['ev']} {Ht['nht']}, {m['dep']} {At['nht']} (en az {MIN_HT} gerekli).", veri]), kayit
    # --- (a)+(c) takım oranları ve beklenen goller
    r_iy = (karisik(Hv, Ht, "iy", "wht", ON["iy"]) + karisik(Av, At, "iy", "wht", ON["iy"])) / 2
    l1e = (sh(Hv["gf1"], Hv["wht"], ON["gf1_h"]) + sh(Av["ga1"], Av["wht"], ON["gf1_h"])) / 2
    l1d = (sh(Av["gf1"], Av["wht"], ON["gf1_a"]) + sh(Hv["ga1"], Hv["wht"], ON["gf1_a"])) / 2
    le = (sh(Hv["gf"], Hv["w"], ON["gf_h"]) + sh(Av["ga"], Av["w"], ON["gf_h"])) / 2
    ld = (sh(Av["gf"], Av["w"], ON["gf_a"]) + sh(Hv["ga"], Hv["w"], ON["gf_a"])) / 2
    p_pois_iy = 1 - math.exp(-(l1e + l1d))
    # --- (b) H2H
    def h2_oran(fn, lst, prior):
        if not lst:
            return None, 0
        return sh(sum(1 for x in lst if fn(x)), len(lst), prior, K_H2H), len(lst)
    h_iy, n_hiy = h2_oran(lambda x: x["hh"] + x["ha"] >= 1, h2_ht, r_iy)
    def birlestir(rate, pois, h2v, nh, prior):
        if h2v is not None and nh >= 3:
            p = 0.40 * rate + 0.35 * pois + 0.25 * h2v
        else:
            p = 0.55 * rate + 0.45 * pois
        return prior + 0.85 * (p - prior)            # aşırı güveni kırp
    p_iy = birlestir(r_iy, p_pois_iy, h_iy, n_hiy, ON["iy"])
    # KG
    r_kg = (karisik(Hv, Ht, "kg", "w", ON["kg"]) + karisik(Av, At, "kg", "w", ON["kg"])) / 2
    h_kg, n_hkg = h2_oran(lambda x: x["h"] > 0 and x["a"] > 0, h2, r_kg)
    p_kg = birlestir(r_kg, (1 - math.exp(-le)) * (1 - math.exp(-ld)), h_kg, n_hkg, ON["kg"])
    # MS üst
    msu = {}
    for ad, k, key in (("0.5", 1, "u05"), ("1.5", 2, "u15"), ("2.5", 3, "u25"), ("3.5", 4, "u35")):
        rr = (karisik(Hv, Ht, key, "w", ON[key]) + karisik(Av, At, key, "w", ON[key])) / 2
        hh_, nh_ = h2_oran(lambda x, k=k: x["h"] + x["a"] >= k, h2, rr)
        msu[ad] = birlestir(rr, C.pois_ge(le + ld, k), hh_, nh_, ON[key])
    msu["1.5"] = max(msu["1.5"], msu["2.5"]); msu["2.5"] = max(msu["2.5"], msu["3.5"])   # (önceki davranış aynen)
    msu["0.5"] = max(msu["0.5"], msu["1.5"])
    # --- (d) kadro
    kad_txt, kad_eksik, duz = kadro_bul(m, l1e, l1d, p_iy)
    p_iy = min(0.97, max(0.03, p_iy + duz))
    # --- (e) motivasyon
    mot = motivasyon(m, Hgel, Agel)
    # --- (f) oran desteği
    od = oran_destek(m, ss.get("oranlar"))
    # --- (g) karar + güven
    nmin = min(Hv["nht"], Av["nht"])
    def karar(p, h2v, nh, etiket_var, etiket_yok, od_key):
        guc = max(p, 1 - p)
        cel = h2v is not None and nh >= 6 and ((p >= 0.5) != (h2v >= 0.5)) and abs(h2v - p) >= 0.20
        if guc < 0.56 or (cel and guc < 0.62):
            return f"Veri yetersiz, pas ({'H2H ile takım verisi çelişiyor' if cel else 'net sinyal yok'}; {etiket_var} {pct(p)})", None, None
        yon = etiket_var if p >= 0.5 else etiket_yok
        uyum = h2v is None or nh < 4 or ((p >= 0.5) == (h2v >= 0.5))
        g = guven_et(guc, nmin, uyum, kad_eksik)
        s = f"{yon} {pct(guc)} · {g} güven"
        io = od.get(od_key)
        if io is not None:
            ip = io if p >= 0.5 else 1 - io
            if guc - ip >= DEGER_FARK:
                s += f" · 💎 değerli (iddaa ima %{ip * 100:.0f})"
            else:
                s += f" · oran ima %{ip * 100:.0f} (değer yok)"
        return s, yon, round(guc, 3)
    iy_s, iy_y, iy_p = karar(p_iy, h_iy, n_hiy, "VAR (İY 0.5 ÜST)", "YOK (İY 0.5 ALT)", "iy05")
    kg_s, kg_y, kg_p = karar(p_kg, h_kg, n_hkg, "KG VAR", "KG YOK", "kg")
    et, po = F.ms_ust_oneri({"p": msu})
    ms_s = " · ".join(f"{a}Ü {pct(msu[a])}" for a in ("1.5", "2.5", "3.5")) + f" → öneri MS {et} ({pct(po)})"
    io = od.get("ms25")
    if io is not None and et and et.startswith("2.5"):
        ip = io if et.endswith("ÜST") else 1 - io
        if po - ip >= DEGER_FARK:
            ms_s += f" · 💎 değerli (iddaa ima %{ip * 100:.0f})"
    kor = korner_bul(m, Hm, Am, once) if (not tip or "kor" in tip or "kor_iy" in tip) else None     # KA-21
    satir = [bas, f"İY gol: {iy_s}", f"KG: {kg_s}", f"MS gol: {ms_s}"] + KR.tam(kor) + [veri,
             f"Form (son 6, İY gol): {m['ev']} {form_txt(Hm)}, {m['dep']} {form_txt(Am)} · beklenen İY gol {l1e:.2f}+{l1d:.2f}, MS {le:.2f}+{ld:.2f}",
             f"Kadro: {kad_txt}" + (" → güven bir kademe düşürüldü" if kad_eksik else ""),
             f"Motivasyon: {mot}",
             "Oran (yalnız destek): " + (f"{od.get('_t') or 'var'} ({od['_k']})" if od.get("_k") else "bulunamadı")]
    kayit.update(iy=[iy_y, iy_p, round(p_iy, 3)], kg=[kg_y, kg_p, round(p_kg, 3)], msu=[et, round(po, 3) if po else None], msu_p={a: round(msu[a], 3) for a in ("1.5", "2.5", "3.5")},
                 veri=dict(ev_sez=Hs, dep_sez=As, ev_n=Ht["n"], dep_n=At["n"], h2h=len(h2)), kadro_eksik=kad_eksik, lam=[round(l1e, 3), round(l1d, 3), round(le, 3), round(ld, 3)])
    if kor is not None:
        kayit["korner"] = {k_: kor.get(k_) for k_ in ("mu_iy", "mu_ms", "oneri_ms", "oneri_ms_p", "oneri_iy", "oneri_iy_p", "kaynak", "yok")}
    if tip:
        def oran(a, b):
            return f"{a}/{b} ({pct(a / b)})" if b else "-"
        h2n = len(h2)
        kisa = [bas]
        if "iy" in tip:
            kisa.append(f"İY 0,5 Alt/Üst: {iy_s}")
            kisa.append(f"Veri: {m['ev']} {Hs} sezon {Ht['n']} maç, evde İY gol {oran(Hv['r_iy'], Hv['nht'])}; {m['dep']} {As} sezon {At['n']} maç, deplasmanda İY gol {oran(Av['r_iy'], Av['nht'])}; "
                        f"H2H son {h2n}: İY gol {oran(sum(1 for x in h2_ht if x['hh'] + x['ha'] >= 1), len(h2_ht)) if h2_ht else 'yok'}; form (son 6) {form_txt(Hm)} / {form_txt(Am)}")
        if "kg" in tip:
            kisa.append(f"KG: {kg_s}")
            kisa.append(f"Veri: {m['ev']} {Hs} sezon, evde KG {oran(Hv['r_kg'], Hv['n'])}; {m['dep']} {As} sezon, deplasmanda KG {oran(Av['r_kg'], Av['n'])}; "
                        f"H2H son {h2n}: KG {oran(sum(1 for x in h2 if x['h'] > 0 and x['a'] > 0), h2n) if h2 else 'yok'}")
        if "ms" in tip or "1x2" in tip:
            kisa.append("MS gol Üst: " + " · ".join(f"{a} {pct(msu[a])}" for a in ("0.5", "1.5", "2.5", "3.5")) + f" → öneri MS {et} ({pct(po)})")
            if "1x2" in tip:
                p1, px, p2 = ms_1x2(le, ld)
                kisa.append(f"MS 1/X/2 (Poisson): 1 {pct(p1)} · X {pct(px)} · 2 {pct(p2)}")
            kisa.append(f"Veri: {m['ev']} {Hs} sezon, evde 2.5Ü {oran(Hv['r_u25'], Hv['n'])}; {m['dep']} {As} sezon, deplasmanda 2.5Ü {oran(Av['r_u25'], Av['n'])}; "
                        f"H2H son {h2n}: 2.5Ü {oran(sum(1 for x in h2 if x['h'] + x['a'] >= 3), h2n) if h2 else 'yok'}; beklenen gol {le:.2f}+{ld:.2f}")
        if "iyms" in tip:
            kom, iy3 = iyms_dagilim(l1e, l1d, le, ld)
            ilk = sorted(kom.items(), key=lambda x: -x[1])[:3]
            kisa.append("İlk Yarı/MS (İY/MS, 1=ev sahibi X=beraberlik 2=deplasman): " + " · ".join(f"{k_} {pct(p_)}" for k_, p_ in ilk) + f" → en olası {ilk[0][0]}")
            kisa.append("İY sonucu: " + " · ".join(f"{k_} {pct(iy3[k_])}" for k_ in "1X2"))
            kisa.append(f"Veri: Poisson, beklenen gol İY {l1e:.2f}+{l1d:.2f}, MS {le:.2f}+{ld:.2f} (2. yarı = MS − İY); {m['ev']} {Hs} sezon {Ht['n']} maç, {m['dep']} {As} sezon {At['n']} maç. "
                        "Not: İY/MS bu botta düşük isabetli bir pazardır (geri testte İY sonucu ≈%42, MS sonucu ≈%46); bilgi amaçlıdır.")
        if "kor" in tip:
            kisa += KR.tam(kor)
        if "kor_iy" in tip:
            kisa += KR.tam_iy(kor)
        if kad_eksik and not (tip <= {"kor", "kor_iy", "konu"}):
            kisa.append(f"Kadro: {kad_txt} → güven bir kademe düşürüldü")
        # karne yalnız sorulan pazarları tutsun
        if "iy" not in tip:
            kayit["iy"] = [None, None, kayit["iy"][2]]
        if "kg" not in tip:
            kayit["kg"] = [None, None, kayit["kg"][2]]
        if not ("ms" in tip or "1x2" in tip):
            kayit["msu"] = [None, None]
        kayit["tip"] = sorted(tip)
        return "\n".join(kisa), kayit
    return "\n".join(satir), kayit


def canli_ek(m, kayit):
    """Canlı maçta (Maçkolik durum 1/2/3): maç önü model λ + kalan süre + istatistik temposu (+ iddaa canlı oranı varsa yarı yarıya)."""
    if not kayit.get("lam"):
        return ""
    l1e, l1d, le, ld = kayit["lam"]
    per = {1: 1, 2: "IY", 3: 2}[m["durum"]]
    dk = 45 if per == "IY" else (C.dk_coz(m["dk"]) or 0)
    w1, w2 = C.paylar(dk, per)
    st = C.mk_istatistik(m["mkid"])
    carp, idx, ack = T.tempo(st, dk if per in (1, 2) else 45)
    g = m["g"]; gtop = sum(g)
    lam_rem = (le + ld) * (w1 + w2) * carp
    lam_1y = (l1e + l1d) * (w1 / C.PAY1 if C.PAY1 else 0) * carp
    kay = "model + istatistik"
    il = T.iddaa_canli_bul(m["ev"], m["dep"])
    if il:
        cl = C.canli_oran(il["iid"])
        if cl:
            sec = min(cl, key=lambda x: abs(x[1] - 0.5)); k = int(math.floor(sec[0])) + 1 - gtop
            ll = C.lam_coz(sec[1], k) if k > 0 else None
            if ll:
                lam_rem = 0.5 * lam_rem + 0.5 * ll; kay += " + iddaa canlı oran"
    s = [f"🔴 Canlı: {'devre arası' if per == 'IY' else 'dk ' + str(dk)} · {g[0]}-{g[1]}"]
    if per == 1:
        p = 1 - math.exp(-lam_1y)
        s.append(("İY'de (kalan) gol: " if gtop == 0 else "İY'de bir gol daha: ") + f"{'VAR' if p >= 0.5 else 'YOK'} {pct(max(p, 1 - p))}")
    p2 = 1 - math.exp(-lam_rem)
    s.append(f"Kalan sürede gol: {'VAR' if p2 >= 0.5 else 'YOK'} {pct(max(p2, 1 - p2))}")
    ms = [f"{L}Ü {pct(C.pois_ge(lam_rem, int(math.floor(L)) + 1 - gtop))}" for L in (0.5, 1.5, 2.5, 3.5) if L > gtop]
    if ms:
        s.append("MS (canlı): " + " · ".join(ms))
    if ack:
        s.append("Tempo: " + "; ".join(ack[:2]))
    s.append(f"(canlı hesap: {kay})")
    return "\n".join(s)


def mac_mesaji(m, ss=None, once=None, tip=None):
    metin, kayit = analiz(m, ss, once, tip)
    if m["durum"] in (1, 2, 3):
        try:
            ek = canli_ek(m, kayit) if not (tip and "konu" in tip) else ""
            if ek:
                metin += "\n" + ek
        except Exception as e:
            log("canlı ek hatası " + type(e).__name__)
        kayit["canli"] = dict(durum=m["durum"], dk=m["dk"], g=list(m["g"]))
    elif m["durum"] == 4:
        metin += f"\nNot: maç bitmiş görünüyor (İY {m['iy'] or '-'}, MS {m['g'][0]}-{m['g'][1]}); tahmin karneye yazılmadı."
        kayit["bitmis"] = True
    return metin + f"\n(Kaynak: Maçkolik 5 sezon + H2H, iddaa, FotMob. {NOT})", kayit


def _tarih_coz(s):
    m = re.match(r"\s*(\d{1,2})[./](\d{1,2})", str(s or ""))
    if not m:
        return None
    bug = F.now().date()
    try:
        d = date(bug.year, int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    if (d - bug).days > 180:
        d = d.replace(year=d.year - 1)
    elif (bug - d).days > 180:
        d = d.replace(year=d.year + 1)
    return d


# ------------------------------------------------------------------ SS-05.12: tek ana maç seçimi
_TR = str.maketrans("çğıöşüâîûÇĞİÖŞÜ", "cgiosuaiuCGIOSU")
_DUR = {"fc", "fk", "sk", "sc", "ac", "as", "cf", "cd", "ud", "the", "club", "real", "city", "united", "spor"}


def _norm(s):
    return re.sub(r"[^a-z0-9 ]+", " ", str(s or "").translate(_TR).lower())


def _takim_kelimeleri(ad):
    return {w for w in _norm(ad).split() if len(w) >= 3 and w not in _DUR}


def ana_mac_puan(x, notu=""):
    """Bir görüntü satırının 'ana maç' olma puanı: kullanıcı notundaki takımlar > modelin ana işareti > ayrıntı zenginliği."""
    p = 0.0
    nw = set(_norm(notu).split())
    if nw:
        for k in ("ev", "dep"):
            if _takim_kelimeleri(x.get(k)) & nw:
                p += 50
    if x.get("ana") is True:
        p += 20
    elif x.get("ana") is False:
        p -= 15
    ist = x.get("istatistik") if isinstance(x.get("istatistik"), dict) else {}
    p += 2 * len([v for v in ist.values() if v])
    p += 1.5 * len(x.get("oranlar") or [])
    p += 4 if x.get("skor_ev") is not None and x.get("skor_dep") is not None else 0
    p += 6 if x.get("dakika") is not None else 0
    return p


def ana_mac_sec(maclar, notu=""):
    """Görüntüden okunan satırlardan YALNIZ ana maçı döndürür (en çok 1). Eşitlikte görüntüdeki ilk sıra kazanır."""
    adaylar = [x for x in (maclar or []) if isinstance(x, dict) and (x.get("ev") or "").strip() and (x.get("dep") or "").strip()]
    if not adaylar:
        return []
    en = max(range(len(adaylar)), key=lambda i: (ana_mac_puan(adaylar[i], notu), -i))
    return [adaylar[en]]



def analiz_gorsel(img, mime, notu="", once=None, tip=None):
    """-> [(metin, kayıt)]"""
    eski = T.GORSEL_ISTEM
    T.GORSEL_ISTEM = SS_ISTEM
    try:
        d = T.gorsel_oku(img, mime, notu)
    finally:
        T.GORSEL_ISTEM = eski
    maclar = ana_mac_sec(d.get("maclar") or ([d] if d.get("ev") else []), notu)   # SS-05.12: yalnız ana maç
    out = []
    for x in maclar:
        ev, dep = (x.get("ev") or "").strip(), (x.get("dep") or "").strip()
        if not ev or not dep:
            continue
        m, s = mac_ara(ev, dep, tarih=_tarih_coz(x.get("tarih")))
        if not m:
            out.append((f"⚽ {ev} - {dep}\nBu maç Maçkolik listesinde (dün–7 gün sonrası) bulunamadı; 5 sezon/H2H verisi alınamadığı için tahmin yapılmadı. "
                        "Takım adlarını metinle yazarak tekrar deneyin.", {"bulunamadi": True, "ev": ev, "dep": dep}))
            continue
        try:
            out.append(mac_mesaji(m, x, once, tip))
        except Exception as e:
            log(f"analiz hatası {m['ev']}-{m['dep']}: {type(e).__name__} {e}")
            out.append((f"⚽ {m['ev']} - {m['dep']}\nAnaliz yapılamadı ({type(e).__name__}); veri kaynağına ulaşılamadı olabilir.", {}))
    if not out:
        out.append(("Görüntüde takım adları okunamadı. Maçın iki takımını metinle yazın (ör. \"Atalanta Inter\").", {}))
    return out, d.get("_model")


# ------------------------------------------------------------------ karne
def karne_yukle():
    return F.jload(KARNE, {}) or {"tahmin": {}}


def karne_ekle(kayit, chat):
    if not kayit or not kayit.get("mkid") or kayit.get("pas") or kayit.get("bitmis"):
        return
    k = karne_yukle(); key = str(kayit["mkid"])
    if key in k["tahmin"]:
        k["tahmin"][key]["sorulma"] = k["tahmin"][key].get("sorulma", 1) + 1
    else:
        k["tahmin"][key] = dict(kayit, ts=F.now().isoformat(timespec="seconds"), chat=chat, durum="bekliyor", sorulma=1)
    F.jsave(KARNE, k)


def degerlendir(t, hh, ha, fh, fa):
    sonuc = {}
    iy = t.get("iy") or [None]
    if iy[0] and not (t.get("canli") and t["canli"]["durum"] != 1):
        if t.get("canli") and sum(t["canli"]["g"]) > 0:
            pass                      # İY golü zaten olmuştu: değerlendirme dışı
        elif hh is not None:
            sonuc["iy"] = (hh + ha >= 1) == iy[0].startswith("VAR")
    kg = t.get("kg") or [None]
    if kg[0]:
        sonuc["kg"] = (fh > 0 and fa > 0) == (kg[0] == "KG VAR")
    ms = t.get("msu") or [None]
    if ms[0]:
        hat, yon = ms[0].split()
        sonuc["msu"] = (fh + fa > float(hat)) if yon == "ÜST" else (fh + fa < float(hat))
    return sonuc


def karne_isle(zorla=False):
    k = karne_yukle(); simdi = F.now(); deg = 0
    gunler = {}
    for key, t in k["tahmin"].items():
        if t.get("durum") != "bekliyor":
            continue
        try:
            bas = datetime.fromisoformat(f"{t['tarih']}T{t.get('saat') or '00:00'}")
        except Exception:
            bas = datetime.fromisoformat(t["tarih"] + "T00:00")
        if not zorla and simdi.replace(tzinfo=None) < bas + timedelta(hours=2, minutes=30):
            continue
        d = date.fromisoformat(t["tarih"])
        if d not in gunler:
            gunler[d] = {r[0]: r for r in gun_listesi(d)}
        r = gunler[d].get(int(key))
        if r and r[5] == 4:
            hh = ha = None
            if re.fullmatch(r"\d+-\d+", r[7] or ""):
                hh, ha = (int(x) for x in r[7].split("-"))
            fh, fa = int(r[12] or 0), int(r[13] or 0)
            t.update(durum="sonuclandi", sonuc=dict(hh=hh, ha=ha, fh=fh, fa=fa), deger=degerlendir(t, hh, ha, fh, fa), isleme=simdi.isoformat(timespec="seconds"))
            deg += 1
        elif simdi.replace(tzinfo=None) > bas + timedelta(days=3):
            t.update(durum="sonuc_yok", isleme=simdi.isoformat(timespec="seconds")); deg += 1
    if deg:
        F.jsave(KARNE, k)
        log(f"karne: {deg} tahmin işlendi")
    return deg


def karne_ozet(gun=None):
    k = karne_yukle()
    lig, top = {}, {"iy": [0, 0], "kg": [0, 0], "msu": [0, 0]}
    for t in k["tahmin"].values():
        if t.get("durum") != "sonuclandi":
            continue
        L = lig.setdefault(f"{t['ulke']} {t['lig']}", {"iy": [0, 0], "kg": [0, 0], "msu": [0, 0]})
        for kat, v in (t.get("deger") or {}).items():
            L[kat][0] += 1 if v else 0; L[kat][1] += 1; top[kat][0] += 1 if v else 0; top[kat][1] += 1
    def s(x):
        return f"{x[0]}/{x[1]} ({pct(x[0] / x[1])})" if x[1] else "-"
    bek = sum(1 for t in k["tahmin"].values() if t.get("durum") == "bekliyor")
    L = [f"📒 SS karnesi (Futbol SS Analiz Botu) — {F.now():%d.%m.%Y %H:%M} TSİ",
         f"Toplam: İY gol {s(top['iy'])} · KG {s(top['kg'])} · MS gol {s(top['msu'])} · bekleyen {bek}"]
    if gun:
        dun = [t for t in k["tahmin"].values() if t.get("tarih") == gun and t.get("durum") == "sonuclandi"]
        for t in dun:
            dg = t.get("deger") or {}; so = t["sonuc"]
            L.append(f"• {t['ev']} - {t['dep']} (İY {so['hh']}-{so['ha']}, MS {so['fh']}-{so['fa']}): " +
                     ", ".join(f"{ {'iy': 'İY ' + str((t.get('iy') or ['-'])[0]), 'kg': str((t.get('kg') or ['-'])[0]), 'msu': 'MS ' + str((t.get('msu') or ['-'])[0])}[kk]} {'✅' if v else '❌'}" for kk, v in dg.items()))
    L.append("Lig bazında:")
    for ad, v in sorted(lig.items(), key=lambda x: -sum(y[1] for y in x[1].values())):
        L.append(f"- {ad}: İY {s(v['iy'])} · KG {s(v['kg'])} · MS {s(v['msu'])}")
    if not lig:
        L.append("- henüz sonuçlanmış SS tahmini yok")
    return "\n".join(L)


def karne_rapor():
    os.makedirs(os.path.dirname(RAPOR), exist_ok=True)
    open(RAPOR, "w", encoding="utf-8").write(karne_ozet((F.now().date() - timedelta(days=1)).isoformat()) + "\n")


# ------------------------------------------------------------------ kuyruk
def kuyruga_yaz(is_):
    """Dinleyici (futbol_tgbot) çağırır. İşçi canlı değilse görevini başlatmayı dener."""
    os.makedirs(KUYRUK, exist_ok=True)
    ad = f"{time.time():.3f}_{is_.get('chat')}_{is_.get('mid')}.json"
    tmp = os.path.join(KUYRUK, ad + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(is_, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(KUYRUK, ad))
    try:
        if not os.path.exists(NABIZ) or time.time() - os.path.getmtime(NABIZ) > 180:
            subprocess.run(["schtasks", "/run", "/tn", "Futbol SS Analiz Botu"], capture_output=True, timeout=20)
    except Exception:
        pass
    return ad


_TOPLU = {}          # sohbet -> {"ts": son fotoğraf işi zamanı, "grup": medya grubu kimliği, "mk": bu toplu gönderimde analiz edilen maç kimlikleri}
TOPLU_ARA = 180      # sn: aynı sohbetten bu aralıkta gelen fotoğraflar tek toplu gönderim sayılır


def _toplu_grup(is_, simdi=None):
    """Fotoğraf işinin ait olduğu toplu gönderimin 'analiz edilmiş maç' kümesini döndürür (medya grubu ya da 3 dk içindeki ardışık fotoğraflar)."""
    simdi = time.time() if simdi is None else simdi
    chat, mg = is_.get("chat"), is_.get("grup")
    d = _TOPLU.get(chat)
    yeni = d is None or simdi - d["ts"] > TOPLU_ARA or bool(mg and d.get("grup") and d["grup"] != mg)
    if yeni:
        d = _TOPLU[chat] = {"ts": simdi, "grup": mg, "mk": set()}
    if mg:
        d["grup"] = mg
    d["ts"] = simdi
    return d["mk"]


def is_isle(bot, is_):
    chat, mid = is_.get("chat"), is_.get("mid")
    t0 = time.time(); ozetler = []
    kw = {"thread": is_["thread"]} if is_.get("thread") else {}        # forum: cevap aynı konuya (yalnız konu kimliği varsa)
    gon = lambda metin: bot.gonder(chat, metin, mid, **kw)
    try:
        if is_.get("tur") == "karne":
            karne_isle(); gon(karne_ozet()); return
        if is_.get("tur") == "foto":
            img, mime = bot.indir(is_["file_id"])
            sonuc, model = analiz_gorsel(img, mime, is_.get("notu") or "", tip=is_tip(is_))
        else:
            m, s = mac_ara(metin=T.soru_temizle(is_.get("metin") or ""))
            if m:
                sonuc = [mac_mesaji(m, tip=is_tip(is_))]
            elif is_.get("sessiz"):                  # yönetici konudaki sıradan yazı (maç değil): cevap verme
                log("yönetici metni maç değil; cevap verilmedi"); return
            else:
                sonuc = [T.analiz_metin(is_.get("metin") or "")]
        grup = _toplu_grup(is_) if is_.get("tur") == "foto" else None
        for metin, kayit in sonuc:
            mk = kayit.get("mkid") if isinstance(kayit, dict) else None
            if grup is not None and mk is not None and mk in grup:      # aynı toplu gönderimde aynı maç ikinci kez
                gon(f"{AD}\n↩️ {kayit.get('ev')} - {kayit.get('dep')} maçı bu toplu gönderimde zaten analiz edildi; tekrar yazmadım.")
                ozetler.append({"mkid": mk, "ev": kayit.get("ev"), "dep": kayit.get("dep"), "tekrar": True})
                continue
            if grup is not None and mk is not None:
                grup.add(mk)
            gon(metin)
            if not is_.get("test"):
                karne_ekle(kayit, chat)
            ozetler.append({k: kayit.get(k) for k in ("mkid", "ev", "dep", "iy", "kg", "msu", "pas") if isinstance(kayit, dict)})
    except Exception as e:
        log("iş hatası " + type(e).__name__ + " " + F.redact(str(e))[:150])
        gon(f"{AD}\nAnaliz yapılamadı ({type(e).__name__}). Biraz sonra tekrar deneyin.")
    finally:
        try:
            with open(GECMIS, "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": F.now().isoformat(timespec="seconds"), "chat": chat, "user": is_.get("user"), "tur": is_.get("tur"), "konu": is_.get("konu"),
                                    "sn": round(time.time() - t0, 1), "ozet": ozetler}, ensure_ascii=False) + "\n")
        except Exception:
            pass


def kilit():
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", KILIT_PORT))
    except OSError:
        return None
    return s


def dongu():
    tok = (os.environ.get("FUTBOL_TELEGRAM_BOT_TOKEN") or "").strip()
    if not tok:
        log("FUTBOL_TELEGRAM_BOT_TOKEN yok; çıkılıyor"); return 2
    k = kilit()
    if k is None:
        return 5
    bot = T.Bot(tok)
    os.makedirs(HATALI, exist_ok=True)
    log("SS işçisi başladı (kuyruk: state\\ss_kuyruk)")
    son_karne = 0; son_rapor = None
    while True:
        open(NABIZ, "w").write(F.now().isoformat(timespec="seconds"))
        for ad in sorted(x for x in os.listdir(KUYRUK) if x.endswith(".json")):
            p = os.path.join(KUYRUK, ad)
            try:
                is_ = json.load(open(p, encoding="utf-8"))
                os.remove(p)
            except Exception:
                try:
                    os.replace(p, os.path.join(HATALI, ad))
                except Exception:
                    pass
                continue
            if time.time() - is_.get("ts", time.time()) > 3600:
                log("1 saatten eski iş atlandı"); continue
            open(NABIZ, "w").write(F.now().isoformat(timespec="seconds"))   # SS-05.12: uzun toplu işte nabız eskimesin
            is_isle(bot, is_)
            open(NABIZ, "w").write(F.now().isoformat(timespec="seconds"))
        if time.time() - son_karne > 1800:
            try:
                karne_isle()
            except Exception as e:
                log("karne hatası " + type(e).__name__)
            son_karne = time.time()
        sm = F.now()
        if sm.hour == 10 and sm.minute >= 40 and son_rapor != sm.date():
            try:
                karne_isle(); karne_rapor(); son_rapor = sm.date()
            except Exception as e:
                log("karne rapor hatası " + type(e).__name__)
        time.sleep(2)


def main(argv):
    def arg(n):
        return argv[argv.index(n) + 1] if n in argv and argv.index(n) + 1 < len(argv) else None
    once = arg("--tarih")
    if "--test-foto" in argv:
        yol = arg("--test-foto"); img = open(yol, "rb").read()
        res, model = analiz_gorsel(img, "image/png" if yol.lower().endswith(".png") else "image/jpeg", arg("--not") or "", once, T.soru_tipi(arg("--not") or ""))
        print(f"[görsel model: {model}]")
        for t, k in res:
            print("-----\n" + t)
        return 0
    if "--test-mac" in argv:
        mkid = int(arg("--test-mac"))
        for back in range(0, 15):
            d = (date.fromisoformat(once) if once else F.now().date()) - timedelta(days=back - 3)
            r = next((x for x in gun_listesi(d) if x[0] == mkid), None)
            if r:
                m = satir_dict(r)
                if once:
                    m["durum"] = 0
                t, k = mac_mesaji(m, None, once, T.soru_tipi(arg("--soru") or ""))
                print(t); print(json.dumps(k, ensure_ascii=False)); return 0
        print("maç bulunamadı"); return 1
    if "--test-metin" in argv:
        q = arg("--test-metin"); m, s = mac_ara(metin=T.soru_temizle(q))
        print(f"[soru tipi: {sorted(T.soru_tipi(q) or []) or 'tam'}]")
        print(mac_mesaji(m, tip=T.soru_tipi(q))[0] if m else T.analiz_metin(q)[0]); return 0
    if argv and argv[0] == "karne-isle":
        print(karne_isle(zorla="--zorla" in argv), "tahmin işlendi"); return 0
    if argv and argv[0] == "karne":
        karne_isle(); karne_rapor(); print(karne_ozet((F.now().date() - timedelta(days=1)).isoformat())); return 0
    os.makedirs(KUYRUK, exist_ok=True)
    return dongu()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
