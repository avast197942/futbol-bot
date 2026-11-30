"""Futbol İY botu - kadro ve sakatlık/ceza durumu (FotMob, ücretsiz; erişim engeli varsa bot içi DoH - sistem DNS'i değişmez).  Grok kotası 0.

Kaynak: www.fotmob.com/api/data/...
  leagues?id=<lig>&season=<sezon>     -> fikstür (maç kimliği, takım kimlikleri)
  matchDetails?matchId=<id>           -> content.lineup.<homeTeam|awayTeam>.unavailable: sakat / cezalı / şüpheli oyuncular (+ piyasa değeri)
  teams?id=<takım>                    -> kadro (mevki, gol, asist, reyting) ve son maçın ilk 11'i
Önem: takımın ilk golcüsü / 2.-3. golcüsü (en az 4 gol) / asist lideri olup olmadığı (FotMob topPlayers), kadro istatistiği varsa gol+asist payı, ilk kaleci olup olmadığı (son maçta ilk 11'de mi),
yüksek piyasa değeri (takımın ilk 11 ortalamasının 1,5 katı) ve son maçta ilk 11'de oynayıp oynamadığı. 'İlk 11'de başlama sıklığı' kaynakta yok; yerine 'son maçta ilk 11'de' kullanılır.
Düzeltme (yalnızca İY 0,5 Üst olasılığına, küçük ve açık): önemli forvet/golcü eksiğinde takımın İY gol beklentisi düşer (yedeğin yarısı telafi eder), ilk kaleci eksiğinde rakibin beklentisi %4 artar;
şüpheli oyuncu yarım ağırlıkla sayılır; toplam düzeltme ±3 puanla sınırlıdır. Bu düzeltmenin büyüklüğü geçmiş veriyle SINANMAMIŞTIR (geçmiş sakatlık verisi yok); bu yüzden küçük tutulur,
ayrı gösterilir ve tahmin kaydında ayrı saklanır (ileride sonuçlarla ölçülebilsin).
Sınır: bilgi rapor saatindeki FotMob verisidir. Açıklanmış ilk 11 maçtan ~1 saat önce gelir, raporlar ondan önce hazırlanır; son dakika değişiklikleri yansımaz.
Veri yoksa 'kadro verisi yok (neden)' yazılır; hiçbir şey uydurulmaz.
"""
import os, re, time
from datetime import date, datetime, timedelta
import futbol_lib as F

FM_ID = {"UCL": 42}            # kayıtlı ligde fotmob kimliği yoksa
MAXDUZ = 0.03                  # İY 0,5 Üst olasılığına toplam kadro düzeltmesi tavanı (mutlak)
YEDEK_TELAFI = 0.6             # forvet eksiğinde yedeğin telafi oranı
KALECI_ETKI = 0.04             # ilk kaleci eksiğinde rakip gol beklentisi artışı
PAY_ONEMLI = 0.18              # gol+asist payı eşiği (kadro istatistiği varsa)
DEGER_ONEMLI = 1.5             # piyasa değeri / takımın ilk 11 ortalaması eşiği (yıldız)
PAY_TAHMIN = {1: 0.25, 2: 0.18, 3: 0.12}   # takımın 1./2./3. golcüsü için gol payı tahmini (kadro istatistiği yoksa)
PAY_TAVAN = 0.35
SAYI_TAKIM = 3                 # satırda takım başına en fazla oyuncu
CK = os.path.join(F.CACHE, "kadro")
_F = {"n": 0, "son": None}     # art arda başarısız FotMob çağrıları
_LG, _TM, _MD = {}, {}, {}


def _al(url, name, ttl_h, timeout=40):
    p = os.path.join(CK, name)
    if F.fresh(p, ttl_h):
        return F.jload(p)
    if _F["n"] >= 5:
        return F.jload(p)                     # FotMob erişilemiyor: bu çalışmada tekrar denenmez, eski önbellek
    try:
        j = F.http(url, timeout=timeout, retries=1)
        F.jsave(p, j)
        _F["n"] = 0
        time.sleep(0.2)
        return j
    except Exception as e:
        _F["n"] += 1; _F["son"] = f"{type(e).__name__}"
        F.log(f"kadro: FotMob çağrısı başarısız ({type(e).__name__}); {_F['n']}/5")
        return F.jload(p)


# ----------------------------------------------------------------------------- maç eşleme
def _lig_maclari(lig, d):
    fid = FM_ID.get(lig) or F.REGK[lig]["fm"]
    if not fid:
        return None
    cal = F.REGK[lig]["cal"]
    ss = F.fm_season_str(F.season_of(d, cal), cal)
    key = (fid, ss)
    if key not in _LG:
        import urllib.parse
        j = _al(f"https://www.fotmob.com/api/data/leagues?id={fid}&season={urllib.parse.quote(ss, safe='')}&ccode3=TUR",
                f"lg_{fid}_{ss.replace('/', '-')}.json", 3, timeout=45)
        ms = []
        if j:
            for m in (j.get("fixtures") or {}).get("allMatches", []):
                try:
                    ms.append((str(m["id"]), (m["status"].get("utcTime") or "")[:10], m["home"]["name"], str(m["home"]["id"]), m["away"]["name"], str(m["away"]["id"])))
                except Exception:
                    continue
        _LG[key] = ms
    return _LG[key]


def bul_mac(fx):
    """fx: lig, tarih(TSİ), ev, dep -> (match_id, home_id, away_id, ev_ad, dep_ad) | (None, neden)"""
    lig = fx["lig"]
    ms = _lig_maclari(lig, F.parse_d(fx["tarih"]))
    if ms is None:
        return None, "bu lig FotMob kapsamında değil"
    if not ms:
        return None, "FotMob fikstürü alınamadı"
    pool = sorted({x[2] for x in ms} | {x[4] for x in ms})
    rs = F.Resolver(pool)
    h, a = rs(fx["ev"]), rs(fx["dep"])
    if not h and not a:
        return None, "takım adı FotMob'ta eşleşmedi"
    d0 = F.parse_d(fx["tarih"])
    best = None
    for mid, utc, hn, hid, an, aid in ms:
        if (not h or hn == h) and (not a or an == a) and utc:
            gap = abs((F.parse_d(utc) - d0).days)
            if gap <= (3 if (h and a) else 1) and (best is None or gap < best[0]):
                best = (gap, (mid, hid, aid, hn, an))
    if not best:
        return None, "maç FotMob fikstüründe bulunamadı" if (h and a) else "takım adı FotMob'ta eşleşmedi"
    return best[1], None


# ----------------------------------------------------------------------------- takım ve oyuncu önemi
POZ = {"keepers": "K", "defenders": "D", "midfielders": "O", "attackers": "F"}


def takim(tid):
    if tid in _TM:
        return _TM[tid]
    j = _al(f"https://www.fotmob.com/api/data/teams?id={tid}&ccode3=TUR", f"tm_{tid}.json", 6, timeout=45)
    out = None
    if j:
        try:
            pl = {}
            for g in ((j.get("squad") or {}).get("squad") or []):
                poz = POZ.get(g.get("title"))
                if not poz:
                    continue
                for m in (g.get("members") or []):
                    pl[str(m["id"])] = dict(ad=m.get("name"), poz=poz, gol=m.get("goals") or 0, asist=m.get("assists") or 0, reyting=m.get("rating"))
            tp = (j.get("overview") or {}).get("topPlayers") or {}
            gt = {str(x["id"]): (i + 1, x.get("value") or 0) for i, x in enumerate((tp.get("byGoals") or {}).get("players") or []) if x.get("id")}
            at = {str(x["id"]): (i + 1, x.get("value") or 0) for i, x in enumerate((tp.get("byAssists") or {}).get("players") or []) if x.get("id")}
            ilk = {str(x["id"]) for x in (((j.get("overview") or {}).get("lastLineupStats") or {}).get("starters") or []) if x.get("id")}
            tg = sum(v["gol"] for v in pl.values()); ta = sum(v["asist"] for v in pl.values())
            sirala = sorted(pl.items(), key=lambda kv: -kv[1]["gol"])
            rank = {pid: i + 1 for i, (pid, v) in enumerate(sirala)}
            out = dict(oyuncu=pl, ilk=ilk, tg=tg, ta=ta, rank=rank, gt=gt, at=at)
        except Exception as e:
            import traceback
            F.log(f"kadro: takım {tid} ayrıştırılamadı ({type(e).__name__}: {e}; satır {traceback.extract_tb(e.__traceback__)[-1].lineno})")
    _TM[tid] = out
    return out


def durum_ad(u):
    """FotMob unavailability -> 'sakat' | 'cezalı' | 'şüpheli' | ..."""
    t = str((u or {}).get("type") or "").lower(); er = str((u or {}).get("expectedReturn") or "")
    if re.search(r"doubt", er, re.I):
        return "şüpheli", 0.5
    if re.search(r"susp|card|ban", t):
        return "cezalı", 1.0
    if "inter" in t:
        return "milli takımda", 1.0
    if "ill" in t or "sick" in t:
        return "hasta", 1.0
    return "sakat", 1.0


def degerlendir(u, tm, ort_deger):
    """Eksik oyuncu -> dict(ad, durum, w, onem('onemli'|'orta'|'dusuk'), notu, pay, kaleci, poz, mv)"""
    durum, w = durum_ad(u.get("unavailability"))
    pid = str(u.get("id"))
    tm = tm or {}
    o = tm.get("oyuncu", {}).get(pid) or {}
    poz = o.get("poz") or ("K" if u.get("positionId") == 11 else None)
    gr, gv = tm.get("gt", {}).get(pid, (None, 0))            # takım içi gol sırası (ilk 3) ve gol sayısı
    ar, av = tm.get("at", {}).get(pid, (None, 0))
    gol, ast = max(o.get("gol", 0), gv), max(o.get("asist", 0), av)
    ilk11 = pid in (tm.get("ilk") or set())
    mv = u.get("marketValue") or 0
    rel = (mv / ort_deger) if (mv and ort_deger) else 0
    notlar = []; onem = "dusuk"; pay = 0.0
    tot = (tm.get("tg", 0) + tm.get("ta", 0)) if tm else 0
    if poz == "K":
        if ilk11:
            onem = "onemli"; notlar.append("ilk kaleci")
        else:
            notlar.append("yedek kaleci")
    else:
        if tot >= 8:
            pay = (gol + ast) / tot
        if gr == 1 and gol >= 3:
            onem = "onemli"; notlar.append(f"ilk golcü, {gol} gol"); pay = max(pay, PAY_TAHMIN[1])
        elif gr in (2, 3) and gol >= 4:
            onem = "onemli"; notlar.append(f"takımın {gr}. golcüsü, {gol} gol"); pay = max(pay, PAY_TAHMIN[gr])
        elif ar == 1 and ast >= 3:
            onem = "onemli"; notlar.append(f"asist lideri, {ast} asist"); pay = max(pay, 0.12)
        elif pay >= PAY_ONEMLI:
            onem = "onemli"; notlar.append(f"{gol} gol, {ast} asist")
        elif rel >= DEGER_ONEMLI:
            onem = "onemli"; notlar.append("yıldız oyuncu (piyasa değeri yüksek)"); pay = max(pay, 0.10 if poz in ("F", "O") else 0.04)
        elif ilk11:
            onem = "orta"; notlar.append("son maçta ilk 11'de")
            if gol + ast >= 3:
                notlar[-1] += f", {gol} gol {ast} asist"
    return dict(ad=u.get("name") or "?", durum=durum, w=w, onem=onem, notu="; ".join(notlar), pay=pay, kaleci=(poz == "K"), poz=poz or "?", mv=mv)


def _sirala(lst):
    return sorted(lst, key=lambda x: ({"onemli": 0, "orta": 1, "dusuk": 2}[x["onem"]], -x["pay"], -x.get("mv", 0)))


def _oyuncu_txt(x):
    n = x["ad"]
    if x["onem"] == "onemli":
        return f"⚠ {n} ({x['durum']}; {x['notu']})"
    if x["onem"] == "orta":
        return f"{n} ({x['durum']}; {x['notu']})"
    return f"{n} ({x['durum']})"


def _takim_txt(lst):
    if not lst:
        return "yok"
    s = _sirala(lst)
    out = ", ".join(_oyuncu_txt(x) for x in s[:SAYI_TAKIM])
    if len(s) > SAYI_TAKIM:
        out += f" +{len(s) - SAYI_TAKIM} kişi"
    return out


# ----------------------------------------------------------------------------- bir maç için kadro
def mac_kadro(fx):
    """fx: analyze_match çıktısı. Dönen dict: var(bool), neden, ev[], dep[], duz, tip"""
    sonuc = dict(var=False, neden=None, ev=[], dep=[], duz=0.0, tip=None)
    m, neden = bul_mac(fx)
    if not m:
        sonuc["neden"] = neden; return sonuc
    mid, hid, aid, hn, an = m
    md = _MD.get(mid)
    if md is None:
        md = _al(f"https://www.fotmob.com/api/data/matchDetails?matchId={mid}", f"md_{mid}.json", 1, timeout=45) or False
        _MD[mid] = md
    if not md:
        sonuc["neden"] = "FotMob maç ayrıntısı alınamadı"; return sonuc
    lu = ((md.get("content") or {}).get("lineup"))
    if not isinstance(lu, dict) or not lu.get("homeTeam"):
        sonuc["neden"] = "FotMob'ta bu maç için kadro bilgisi henüz yok"; return sonuc
    sonuc["tip"] = lu.get("lineupType")
    res = {}
    for side, tid in (("homeTeam", hid), ("awayTeam", aid)):
        t = lu.get(side) or {}
        tm = takim(tid)
        ort = (t.get("totalStarterMarketValue") or 0) / 11.0
        res[side] = _sirala([degerlendir(u, tm, ort) for u in (t.get("unavailable") or [])])
    sonuc.update(var=True, ev=res["homeTeam"], dep=res["awayTeam"])
    # --- İY 0,5 Üst düzeltmesi (küçük, sınırlı)
    le, ld, p = fx.get("lam_ev"), fx.get("lam_dep"), fx.get("p")
    if le is not None and ld is not None and p is not None:
        d_le = d_ld = 0.0
        for x in res["homeTeam"]:
            if x["onem"] == "onemli":
                if x["kaleci"]:
                    d_ld += KALECI_ETKI * ld * x["w"]
                else:
                    d_le -= (1 - YEDEK_TELAFI) * min(max(x["pay"], 0.12), PAY_TAVAN) * le * x["w"]
        for x in res["awayTeam"]:
            if x["onem"] == "onemli":
                if x["kaleci"]:
                    d_le += KALECI_ETKI * le * x["w"]
                else:
                    d_ld -= (1 - YEDEK_TELAFI) * min(max(x["pay"], 0.12), PAY_TAVAN) * ld * x["w"]
        duz = (1 - p) * (d_le + d_ld)
        sonuc["duz"] = max(-MAXDUZ, min(MAXDUZ, duz))
    return sonuc


def kadro_metin(r, uzun=True):
    k = r.get("kadro")
    if k is None:
        return None
    if not k["var"]:
        return f"Kadro: kadro verisi yok ({k['neden']})"
    s = f"Kadro: Ev – {_takim_txt(k['ev'])} | Dep – {_takim_txt(k['dep'])}"
    if not k["ev"] and not k["dep"]:
        s += " (FotMob'da bildirilen eksik yok)"
    if abs(k["duz"]) >= 0.0005:
        s += f" · kadro düzeltmesi {k['duz'] * 100:+.1f} puan".replace(".", ",") + f" (İY 0,5 Üst %{(r['p'] - k['duz']) * 100:.0f} → %{r['p'] * 100:.0f})"
    elif any(x["onem"] == "onemli" for x in k["ev"] + k["dep"]):
        s += " · önemli eksik var, olasılık düzeltmesi ihmal edilebilir düzeyde"
    return s


def kadro_ekle(rows, log_ad="kadro"):
    """Maçlara r['kadro'] ekler ve p / güven etiketini günceller (idempotent). Dönen: (veri var, veri yok)."""
    var = yok = 0; t0 = time.time()
    for r in rows:
        if "kadro" in r:
            continue
        try:
            k = mac_kadro(r)
        except Exception as e:
            k = dict(var=False, neden=f"hata: {type(e).__name__}", ev=[], dep=[], duz=0.0, tip=None)
            F.log(f"kadro: {r.get('ev')} - {r.get('dep')}: {type(e).__name__}: {e}")
        r["kadro"] = k
        if k["var"]:
            var += 1
            if abs(k["duz"]) >= 0.0005 and r.get("p") is not None:
                r["p_kadro_oncesi"] = r["p"]
                r["p"] = min(max(r["p"] + k["duz"], 0.01), 0.99)
                r["guven"] = F.guven2(r["p"], r.get("nmin", min(r.get("n_ev", 0), r.get("n_dep", 0))), r.get("s20_min_m", 0))
            r["kadro_duz"] = k["duz"]
        else:
            yok += 1
    if rows:
        F.log(f"[{log_ad}] {len(rows)} maç için kadro/sakatlık: veri var {var}, yok {yok}, {time.time() - t0:.0f} sn" + (f" (FotMob erişim sorunu: {_F['son']})" if _F["n"] >= 5 else ""))
    return var, yok


def kayit(r):
    """Tahmin kaydı için küçük özet (state)."""
    k = r.get("kadro")
    if k is None:
        return None
    return dict(var=k["var"], neden=k["neden"], duz=round(k["duz"], 4), onemli=sum(1 for x in k["ev"] + k["dep"] if x["onem"] == "onemli"),
                ev=[f"{x['ad']} ({x['durum']}{'; ' + x['notu'] if x['notu'] else ''})" for x in k["ev"][:5]],
                dep=[f"{x['ad']} ({x['durum']}{'; ' + x['notu'] if x['notu'] else ''})" for x in k["dep"][:5]])


NOT_KADRO = ("Kadro bilgisi rapor saatindeki FotMob verisidir: açıklanan ilk 11 maçtan yaklaşık 1 saat önce gelir, bu rapor ondan önce hazırlanır; son dakika değişiklikleri yansımaz. "
             f"Olasılığa uygulanan kadro düzeltmesi küçüktür (en çok ±{MAXDUZ * 100:.0f} puan) ve geçmiş veriyle sınanmamıştır.")


def kadro_kisa(r):
    """İY/MS bloklarında maçın yanına kısa not."""
    k = r.get("kadro")
    if k is None:
        return ""
    if not k["var"]:
        return " [kadro verisi yok]"
    lst = k["ev"] + k["dep"]
    if not lst:
        return " [kadro: eksik yok]"
    ev = [x for x in k["ev"] if x["onem"] != "dusuk"]; dp = [x for x in k["dep"] if x["onem"] != "dusuk"]
    if not ev and not dp:
        return f" [kadro: {len(lst)} önemsiz eksik]"
    s = []
    if ev:
        s.append("Ev – " + ", ".join(_oyuncu_txt(x) for x in ev[:2]))
    if dp:
        s.append("Dep – " + ", ".join(_oyuncu_txt(x) for x in dp[:2]))
    return " [kadro: " + " / ".join(s) + "]"
