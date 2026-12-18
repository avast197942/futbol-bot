"""FotMob herkese açık web sayfalarından (__NEXT_DATA__ JSON) önbellekli İY korner ve xG verisi.

Yalnızca Python standart kütüphanesi; ücretsiz, API anahtarsız, Grok kotası 0.
Botun kullandığı api/data uçları Turnstile (HTTP 403) verebildiği için herkese açık
lig ve maç web sayfalarının içindeki __NEXT_DATA__ JSON'u okunur.
Tahmin matematiğine dokunmaz; yalnızca bilgi amaçlı xG satırı ve IYKORNER sabah
sonuç karnesi için bitmiş maç 1. yarı korner verisi sağlar.

Hata toleransı: ağ hatası, timeout, 403/429 veya eksik veride ASLA hata fırlatmaz, None döner.
"""
import json
import os
import re
import time
import futbol_lib as F

FM_ID = {"UCL": 42}                  # REGK'te fm kimliği olmayan ligler için yedek
CACHE_DIR = os.path.join(F.CACHE, "fotmob_web")
TIMEOUT_S = 12                       # makul zaman aşımı; botu asla uzun süre bekletmez
SLEEP_S = 0.25                       # art arda ağ çağrıları arasında kısa bekleme
MAX_FAIL = 5                         # art arda başarısız istek sınırı (devre kesici)
TTL_LIG_H = 3                        # lig fikstür + istatistik bağlantıları önbellek süresi (saat)
TTL_XG_H = 6                         # lig takım xG/xGA önbellek süresi (saat)
TTL_MAC_H = 720                      # bitmiş maç İY korner önbelleği (30 gün)

_NEXT_DATA_RE = re.compile(r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_STAT_URL_RE = re.compile(r'https://data\.fotmob\.com/stats/\d+/season/\d+/[a-zA-Z0-9_\-]+\.json')

_FAIL = {"n": 0, "son": None}
_MEM_LIG = {}
_MEM_XG = {}
_MEM_MAC = {}


def reset_state():
    """Bellek içi önbellekleri ve devre kesiciyi sıfırlar (testler için)."""
    _FAIL["n"] = 0
    _FAIL["son"] = None
    _MEM_LIG.clear()
    _MEM_XG.clear()
    _MEM_MAC.clear()


def _fm_id(lig):
    if not lig:
        return None
    if lig in FM_ID:
        return FM_ID[lig]
    r = F.REGK.get(lig)
    return r.get("fm") if r else None


def _http_text(url, timeout=TIMEOUT_S):
    """FotMob sayfasını veya stat JSON'unu metin olarak getirir. Devre kesici korumalı."""
    if _FAIL["n"] >= MAX_FAIL:
        return None
    try:
        raw = F.http(url, timeout=timeout, retries=0, raw=True)
        _FAIL["n"] = 0
        time.sleep(SLEEP_S)
        return raw.decode("utf-8", "replace")
    except Exception as e:
        _FAIL["n"] += 1
        _FAIL["son"] = type(e).__name__
        F.log(f"[FotMob] istek başarısız ({type(e).__name__}); {_FAIL['n']}/{MAX_FAIL}")
        return None


def _parse_next_data(html_text):
    """HTML içindeki __NEXT_DATA__ script bloğundan props.pageProps sözlüğünü çıkarır."""
    if not html_text:
        return None
    m = _NEXT_DATA_RE.search(html_text)
    if not m:
        return None
    try:
        j = json.loads(m.group(1))
        pp = (j.get("props") or {}).get("pageProps")
        return pp if isinstance(pp, dict) else None
    except Exception:
        return None


def _int_pair(vals):
    """İki elemanlı listeden (int, int) çıkarır; geçersizse None."""
    if not isinstance(vals, (list, tuple)) or len(vals) != 2:
        return None
    if vals[0] is None or vals[1] is None:
        return None
    try:
        a, b = int(float(vals[0])), int(float(vals[1]))
    except (ValueError, TypeError):
        return None
    if a < 0 or b < 0:
        return None
    return a, b


def _extract_match_corners(page_props):
    """FotMob maç sayfası pageProps'undan 1. yarı kornerlerini (ev_iy, dep_iy) döndürür.

    Doğrulama: All (MS) ve SecondHalf mevcutsa 1H + 2H == FT kontrolü yapar; tutmazsa None döner.
    """
    if not isinstance(page_props, dict):
        return None
    periods = (((page_props.get("content") or {}).get("stats") or {}).get("Periods")) or {}
    if not isinstance(periods, dict):
        return None

    def bul(per_key):
        per = periods.get(per_key)
        if not isinstance(per, dict):
            return None
        for grp in per.get("stats") or []:
            if not isinstance(grp, dict):
                continue
            for st in grp.get("stats") or []:
                if not isinstance(st, dict):
                    continue
                title = (st.get("title") or "").strip().lower()
                key = (st.get("key") or "").strip().lower()
                if title == "corners" or key == "corners":
                    pair = _int_pair(st.get("stats"))
                    if pair is not None:
                        return pair
        return None

    fh = bul("FirstHalf")
    if fh is None:
        return None
    ft = bul("All")
    sh = bul("SecondHalf")
    if ft is not None:
        if sh is not None:
            if fh[0] + sh[0] != ft[0] or fh[1] + sh[1] != ft[1]:
                return None
        else:
            if fh[0] > ft[0] or fh[1] > ft[1]:
                return None
    return fh


def _parse_xg_statlist(data):
    """data.fotmob.com takım xG / xGA JSON'undan {takim_adi: (toplam, mac_sayisi, mac_basi)} sözlüğü çıkarır."""
    out = {}
    if not isinstance(data, dict):
        return out
    for tl in data.get("TopLists") or []:
        if not isinstance(tl, dict):
            continue
        for item in tl.get("StatList") or []:
            if not isinstance(item, dict):
                continue
            ad = (item.get("ParticipantName") or item.get("TeamName") or "").strip()
            if not ad:
                continue
            try:
                val = float(item.get("StatValue"))
                mp = int(item.get("MatchesPlayed") or item.get("StatValueCount") or 0)
            except (TypeError, ValueError):
                continue
            if mp <= 0 or val < 0:
                continue
            out[ad] = (val, mp, val / mp)
    return out


def _tr_num(x):
    return f"{x:.2f}".replace(".", ",")


def format_xg_satir(ev_xg, ev_xga, dep_xg, dep_xga):
    """Tahmin kartına eklenecek kısa Türkçe xG bilgi satırı."""
    return (
        f"📊 xG (FotMob): Ev {_tr_num(ev_xg)}/{_tr_num(ev_xga)} · "
        f"Dep {_tr_num(dep_xg)}/{_tr_num(dep_xga)} (atılan/yenilen maç başı)"
    )


def _lig_verisi(fid):
    """Lig fikstür listesi ve takım xG/xGA JSON bağlantılarını önbellekli okur."""
    if fid in _MEM_LIG:
        return _MEM_LIG[fid]
    path = os.path.join(CACHE_DIR, f"lg_{fid}.json")
    if F.fresh(path, TTL_LIG_H):
        d = F.jload(path)
        if isinstance(d, dict):
            _MEM_LIG[fid] = d
            return d

    html = _http_text(f"https://www.fotmob.com/leagues/{fid}/overview")
    pp = _parse_next_data(html)
    if not pp:
        old = F.jload(path)
        _MEM_LIG[fid] = old if isinstance(old, dict) else None
        return _MEM_LIG[fid]

    matches = []
    for m in (pp.get("fixtures") or {}).get("allMatches") or []:
        try:
            st = m.get("status") or {}
            matches.append({
                "id": str(m["id"]),
                "d": (st.get("utcTime") or "")[:10],
                "h": m["home"]["name"],
                "a": m["away"]["name"],
                "fin": bool(st.get("finished")) and not bool(st.get("cancelled")),
                "url": (m.get("pageUrl") or "").split("#")[0],
            })
        except Exception:
            continue

    stat_urls = sorted(set(_STAT_URL_RE.findall(json.dumps(pp.get("stats") or {}))))
    xg_url = next((u for u in stat_urls if u.endswith("/expected_goals_team.json")), None)
    xga_url = next((u for u in stat_urls if u.endswith("/expected_goals_conceded_team.json")), None)

    d = {"fid": fid, "matches": matches, "xg_url": xg_url, "xga_url": xga_url}
    try:
        F.jsave(path, d)
    except Exception:
        pass
    _MEM_LIG[fid] = d
    return d


def _lig_xg(fid):
    """Ligdeki takımların sezonluk maç başı xG ve xGA değerlerini önbellekli döndürür."""
    if fid in _MEM_XG:
        return _MEM_XG[fid]
    path = os.path.join(CACHE_DIR, f"xg_{fid}.json")
    if F.fresh(path, TTL_XG_H):
        d = F.jload(path)
        if isinstance(d, dict):
            _MEM_XG[fid] = d
            return d

    lg = _lig_verisi(fid)
    if not lg:
        old = F.jload(path)
        _MEM_XG[fid] = old if isinstance(old, dict) else None
        return _MEM_XG[fid]

    xg_url, xga_url = lg.get("xg_url"), lg.get("xga_url")
    if not xg_url or not xga_url:
        d = {"fid": fid, "teams": {}, "yok": True}
        try:
            F.jsave(path, d)
        except Exception:
            pass
        _MEM_XG[fid] = d
        return d

    t_xg = _http_text(xg_url)
    t_xga = _http_text(xga_url)
    if not t_xg or not t_xga:
        old = F.jload(path)
        _MEM_XG[fid] = old if isinstance(old, dict) else None
        return _MEM_XG[fid]

    try:
        m_xg = _parse_xg_statlist(json.loads(t_xg))
        m_xga = _parse_xg_statlist(json.loads(t_xga))
    except Exception:
        old = F.jload(path)
        _MEM_XG[fid] = old if isinstance(old, dict) else None
        return _MEM_XG[fid]

    teams = {}
    for ad, (tot_xg, mp, per_xg) in m_xg.items():
        xga_info = m_xga.get(ad)
        if not xga_info:
            continue
        teams[ad] = {
            "xg": round(per_xg, 3),
            "xga": round(xga_info[2], 3),
            "n": min(mp, xga_info[1]),
        }

    d = {"fid": fid, "teams": teams, "yok": not bool(teams)}
    try:
        F.jsave(path, d)
    except Exception:
        pass
    _MEM_XG[fid] = d
    return d


def mac_iy_korner(lig, ev, dep, tarih):
    """Bitmiş maçın FotMob 1. yarı kornerlerini (ev_iy, dep_iy) döndürür; bulunamazsa veya doğrulanamazsa None."""
    try:
        fid = _fm_id(lig)
        if not fid:
            return None
        lg = _lig_verisi(fid)
        if not lg or not lg.get("matches"):
            return None

        ms = lg["matches"]
        pool = sorted({m["h"] for m in ms} | {m["a"] for m in ms})
        rs = F.Resolver(pool)
        h, a = rs(ev), rs(dep)
        if not h or not a:
            return None

        d0 = F.parse_d(tarih) if isinstance(tarih, str) else tarih
        best = None
        for m in ms:
            if m["h"] == h and m["a"] == a and m.get("d") and m.get("url"):
                gap = abs((F.parse_d(m["d"]) - d0).days)
                if gap <= 3 and (best is None or gap < best[0]):
                    best = (gap, m)
        if not best:
            return None

        m = best[1]
        mid = m["id"]
        if mid in _MEM_MAC:
            return _MEM_MAC[mid]

        path = os.path.join(CACHE_DIR, f"md_{mid}.json")
        if F.fresh(path, TTL_MAC_H):
            cached = F.jload(path)
            if isinstance(cached, dict) and cached.get("iy_korner") is not None:
                pair = _int_pair(cached["iy_korner"])
                _MEM_MAC[mid] = pair
                return pair

        html = _http_text("https://www.fotmob.com" + m["url"])
        pp = _parse_next_data(html)
        pair = _extract_match_corners(pp)
        if pair is not None:
            try:
                F.jsave(path, {"id": mid, "iy_korner": [pair[0], pair[1]]})
            except Exception:
                pass
            _MEM_MAC[mid] = pair
        return pair
    except Exception as e:
        F.log(f"[FotMob] İY korner alınamadı ({lig} {ev}-{dep}): {type(e).__name__}")
        return None


def takim_xg_ozeti(lig, ev, dep):
    """Desteklenen liglerde takımların sezonluk maç başı xG/xGA özetini döndürür; yoksa None."""
    try:
        fid = _fm_id(lig)
        if not fid:
            return None
        d = _lig_xg(fid)
        if not d or d.get("yok") or not d.get("teams"):
            return None

        teams = d["teams"]
        rs = F.Resolver(sorted(teams.keys()))
        h, a = rs(ev), rs(dep)
        if not h or not a:
            return None

        ht, at = teams.get(h), teams.get(a)
        if not ht or not at or ht.get("n", 0) < 3 or at.get("n", 0) < 3:
            return None

        ev_xg, ev_xga = round(float(ht["xg"]), 2), round(float(ht["xga"]), 2)
        dep_xg, dep_xga = round(float(at["xg"]), 2), round(float(at["xga"]), 2)
        return {
            "ev_ad": h,
            "dep_ad": a,
            "ev_xg": ev_xg,
            "ev_xga": ev_xga,
            "ev_n": ht["n"],
            "dep_xg": dep_xg,
            "dep_xga": dep_xga,
            "dep_n": at["n"],
            "satir": format_xg_satir(ev_xg, ev_xga, dep_xg, dep_xga),
        }
    except Exception as e:
        F.log(f"[FotMob] xG özeti alınamadı ({lig} {ev}-{dep}): {type(e).__name__}")
        return None


def xg_ekle(rows):
    """analyze_match çıktılarına yalnızca bilgi amaçlı r['xg'] ekler. Matematiğe dokunmaz."""
    n = 0
    for r in rows:
        if "xg" in r:
            if r["xg"]:
                n += 1
            continue
        try:
            r["xg"] = takim_xg_ozeti(r["lig"], r["ev"], r["dep"])
        except Exception:
            r["xg"] = None
        if r["xg"]:
            n += 1
    return n
