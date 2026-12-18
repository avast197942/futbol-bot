"""Futbol İY botu - maç sonu kontrolü (tuttu / tutmadı) ve isabet istatistiği.  Yalnızca standart kütüphane; Grok kotası 0, ücretsiz kaynak.

Akış:
  1) Rapor (hafta sonu / ŞL) üretilirken verilen tahminler state\\tahminler.json içine KALICI kaydedilir (kaydet()).
  2) Maçlar bitince 'futbol_run.py sonuc' çalışır: gerçek İY ve MS skorları Livescore gün listesinden (ücretsiz; fikstürle aynı kaynak) alınır,
     her tahmin TUTTU / TUTMADI / SONUÇ YOK işaretlenir; rapor\\sonuc_*.md yazılır ve FUTBOL ANALİZ kanalına gider.
Kategoriler (ayrı ayrı): İY 0,5 Üst (genel liste), İY 0,5 Üst (istenen ülkeler), MS sonucu 1/X/2, MS gol, KG, korner (MS toplam).
KA-21 (25.11.2026, t205u): İY sonucu 1/X/2 ve İY/MS kombinasyonu artık DEĞERLENDİRİLMEZ (eski kayıtlar silinmedi, json'da durur).
Referans: o günün sıralanan TÜM maçlarında gerçekleşen İY 0,5 Üst oranı (liste, rastgele seçime göre ne kadar iyi?).
Bulunamayan / ertelenen / bitmemiş maç 'sonuç yok' yazılır; hiçbir skor uydurulmaz. Uzatma/penaltı biten maçta MS (90 dk) doğrulanamadığı için MS 'sonuç yok'.
"""
import json, os, sys, time
from collections import defaultdict
from datetime import date, datetime, timedelta
import futbol_lib as F
import futbol_kadro as KD
import futbol_korner as KR

BEKLE_SAAT = 4          # son maçın başlangıcından sonra sonuç kontrolüne hazır sayılma süresi
GERI_GUN = 21           # eksik sonucu tekrar aramak için geri bakış (gün)
KAT_AD = {"iy05_genel": "İY 0,5 Üst (genel liste)", "iy05_istenen": "İY 0,5 Üst (istenen ülkeler)", "iy": "İY sonucu (1/X/2)",
          "ms": "MS sonucu (1/X/2)", "combo": "İY/MS kombinasyonu", "ref": "Referans: sıralanan tüm maçlarda İY 0,5 Üst",
          "g_iy05": "Günlük liste: İY 0,5 Üst/Alt yönü", "g_combo": "Günlük liste: İY/MS beklentisi",
          "g_iy": "Günlük liste: İY sonucu (1/X/2) önerisi", "g_ms": "Günlük liste: MS sonucu (1/X/2) önerisi",
          "g_msu": "Günlük liste: MS gol Alt/Üst önerisi", "g_kg": "Günlük liste: KG (karşılıklı gol) önerisi",
          "kor": "Korner (MS toplam) önerisi", "g_kor": "Günlük liste: korner (MS toplam) önerisi"}
# KA-21: 'iy', 'combo', 'g_combo', 'g_iy' (İY sonucu, İY/MS) değerlendirmeden çıkarıldı; adları eski kayıtlar için KAT_AD'da kalır
KAT_SIRA = ["iy05_genel", "iy05_istenen", "ms", "ref", "kor", "g_iy05", "g_ms", "g_msu", "g_kg", "g_kor"]
RAPOR_KAT = ("iy05_genel", "iy05_istenen", "ms", "kor", "g_iy05", "g_ms", "g_msu", "g_kg", "g_kor")


def kor_alan(r):
    """KA-21: analyze_match çıktısındaki korner beklentisi -> kayıt alanları."""
    k = r.get("korner") or {}
    if not k or k.get("yok"):
        return {}
    return dict(kor_mu_ms=k.get("mu_ms"), kor_mu_iy=k.get("mu_iy"), kor_oneri=k.get("oneri_ms"), kor_oneri_p=k.get("oneri_ms_p"),
                kor_iy_oneri=k.get("oneri_iy"), kor_kaynak=k.get("kaynak"))


def state_path():
    return os.environ.get("FUTBOL_STATE_FILE") or os.path.join(F.HOME, "state", "tahminler.json")


def yukle():
    st = F.jload(state_path(), None)
    if not isinstance(st, dict) or "batches" not in st:
        st = {"batches": {}}
    return st


def kaydet_state(st):
    F.jsave(state_path(), st)


def mk(r):
    return f"{r['tarih']}|{r['lig']}|{r['ev']}|{r['dep']}"


# ----------------------------------------------------------------------------- tahminleri kalıcı sakla
def kaydet(tur, days_iso, res, per_day, a4, top_iy05, top_ist, top_sonuc, gonderildi=False):
    # gonderildi=True: bu çalışma kanala gidecek (daha önce gönderilmiş partinin kayıtlarını güncelleyebilir); gönderim işareti isaretle() ile sonradan konur
    """res: analyze_match çıktıları; per_day: gün -> sıralı liste; a4: ajan4 çıktısı. Yalnızca sıralanabilen (yetersiz olmayan) maçlar saklanır.
    Telegram'daki listeler işaretlenir: iy05_genel (ilk top_iy05), iy05_istenen (istenen ülkelerden ilk top_ist), iy/ms/combo (her gün ilk top_sonuc)."""
    st = yukle()
    bid = ("H" if tur == "hafta" else "U") + days_iso[0]
    if bid in st["batches"] and st["batches"][bid].get("gonderildi") and not gonderildi:
        F.log(f"[Sonuç takibi] parti {bid} daha önce kanala gönderilmiş; bu (gönderimsiz) çalışma kayıtları değiştirmedi")
        return bid
    b = st["batches"].setdefault(bid, dict(tur=tur, maclar={}, raporlandi=None))
    b.update(tur=tur, gunler=list(days_iso), olusturma=F.now().isoformat(), liste_boyu=dict(iy05=top_iy05, istenen=top_ist, sonuc=top_sonuc))
    gen, ist, sira = set(), set(), {}
    for d, lst in per_day.items():
        for i, r in enumerate(lst):
            sira[mk(r)] = i + 1
        for r in lst[:top_iy05]:
            gen.add(mk(r))
        if top_ist:
            for r in [x for x in lst if F.REGK[x["lig"]]["grup"] == "istenen"][:top_ist]:
                ist.add(mk(r))
    lst_k = {"iy": defaultdict(dict), "ms": defaultdict(dict)}
    for kind in ("iy", "ms"):
        for d in a4[kind]:
            for sym in a4[kind][d]:
                for p, r in a4[kind][d][sym][:top_sonuc]:
                    lst_k[kind][mk(r)][sym] = round(p, 4)
    cmb = {}
    for d in a4["combo"]:
        for p, r in a4["combo"][d][:top_sonuc]:
            cmb[mk(r)] = (r["combo"][0][0], round(p, 4))
    n = 0
    for r in res:
        if r.get("yetersiz") or r.get("p") is None:
            continue
        k = mk(r)
        old = b["maclar"].get(k) or {}
        s20 = r.get("s20") or {}
        b["maclar"][k] = dict(
            tarih=r["tarih"], saat=r.get("saat", ""), lig=r["lig"], ev=r["ev"], dep=r["dep"], kaynak=r.get("kaynak"),
            p=round(r["p"], 4), p5=round(r["p_5sez"], 4) if r.get("p_5sez") is not None else None, s20_ort=s20.get("ort"),
            p_model=round(r["p_model"], 4) if r.get("p_model") is not None else None, guven=r.get("guven"),
            kadro_duz=round(r.get("kadro_duz") or 0.0, 4), kadro=KD.kayit(r),
            sira=sira.get(k), iy05_genel=k in gen, iy05_istenen=k in ist,
            iy=lst_k["iy"].get(k, {}), ms=lst_k["ms"].get(k, {}),
            combo=cmb[k][0] if k in cmb else None, combo_p=cmb[k][1] if k in cmb else None,
            iy_dagilim={a: round(c, 4) for a, c in (r.get("iy") or {}).items()}, ms_dagilim={a: round(c, 4) for a, c in (r.get("ms") or {}).items()},
            sonuc=old.get("sonuc"), **kor_alan(r))
        n += 1
    kaydet_state(st)
    F.log(f"[Sonuç takibi] {n} tahmin kalıcı kaydedildi (parti {bid}; dosya {state_path()})")
    return bid


def isaretle(bid):
    """Liste kanala gönderildi: maç sonu raporuna uygun hale gelir."""
    st = yukle()
    if bid in st["batches"]:
        st["batches"][bid]["gonderildi"] = F.now().isoformat(timespec="minutes")
        kaydet_state(st)


def kaydet_gunluk(iso, secilen, gonderildi=False):
    """Günlük liste (10-20 maç): secilen = [(analyze_match çıktısı, yön 'ÜST'|'ALT')]."""
    st = yukle(); bid = "G" + iso
    if bid in st["batches"] and st["batches"][bid].get("gonderildi") and not gonderildi:
        return bid
    b = st["batches"].setdefault(bid, dict(tur="gunluk", maclar={}, raporlandi=None))
    b.update(tur="gunluk", gunler=[iso], olusturma=F.now().isoformat(), maclar={})
    if gonderildi:
        b["gonderildi"] = F.now().isoformat(timespec="minutes")
    for r, yon in secilen:
        s20 = r.get("s20") or {}
        b["maclar"][mk(r)] = dict(tarih=r["tarih"], saat=r.get("saat", ""), lig=r["lig"], ev=r["ev"], dep=r["dep"], kaynak=r.get("kaynak"),
                                  gunluk=True, yon=yon, p=round(r["p"], 4), p5=round(r["p_5sez"], 4) if r.get("p_5sez") is not None else None,
                                  s20_ort=s20.get("ort"), combo=r["combo"][0][0], combo_p=round(r["combo"][0][1], 4), sonuc=None,
                                  p_model=round(r["p_model"], 4) if r.get("p_model") is not None else None, guven=r.get("guven"),
                                  kadro_duz=round(r.get("kadro_duz") or 0.0, 4), kadro=KD.kayit(r))
        # İY 1/X/2 ve MS 1/X/2 önerileri (en olası sonuç) + dağılımlar; eski kayıtlarda bu alanlar yoktur
        for kind in ("iy", "ms"):
            dd = r.get(kind)
            if dd:
                o = max("1X2", key=lambda x: dd[x])
                b["maclar"][mk(r)].update({kind + "_oneri": o, kind + "_oneri_p": round(dd[o], 4),
                                           kind + "_dagilim": {a: round(c, 4) for a, c in dd.items()}})
        b["maclar"][mk(r)]["combo_top3"] = [[c, round(p_, 4)] for c, p_ in r["combo"]]
        mu = r.get("ms_ust")          # KA-19: MS gol 0.5/1.5/2.5/3.5 Üst olasılıkları + öneri
        if mu:
            et, po = F.ms_ust_oneri(mu)
            b["maclar"][mk(r)].update(msu=mu["p"], msu_oneri=et, msu_oneri_p=round(po, 4) if po is not None else None)
        if r.get("kg"):               # SS-25.11: KG var/yok
            et, po = F.kg_oneri(r["kg"])
            b["maclar"][mk(r)].update(kg=r["kg"]["p"], kg_oneri=et, kg_oneri_p=round(po, 4))
        b["maclar"][mk(r)].update(kor_alan(r))   # KA-21: korner
    kaydet_state(st)
    F.log(f"[Sonuç takibi] günlük 10: {len(secilen)} tahmin kaydedildi (parti {bid})")
    return bid


def gonderilmis_liste(tur, isos):
    """Verilen günlerde, gönderilmiş hafta sonu raporunun genel İY 0,5 Üst listesinde yer alan maç anahtarları."""
    isos = {isos} if isinstance(isos, str) else set(isos)
    st = yukle(); out = set()
    for b in st["batches"].values():
        if b["tur"] == tur and b.get("gonderildi"):
            for k, r in b["maclar"].items():
                if r["tarih"] in isos and r.get("iy05_genel"):
                    out.add(k)
    return out


# ----------------------------------------------------------------------------- gerçek sonuçlar (Livescore gün listesi)
def _nrm(x):
    """Takım adı karşılaştırması için: aksan/büyük-küçük harf farkını ve 'Red Bull' = 'RB' yazımını eşitler."""
    import unicodedata
    x = unicodedata.normalize("NFKD", x or "")
    x = "".join(c for c in x if not unicodedata.combining(c)).lower().strip()
    return x.replace("red bull ", "rb ")


class Sonuclar:
    def __init__(self):
        self.today = F.now().date()
        self.cache = {}
        self.names = {}

    def gun(self, d):
        if d not in self.cache:
            self.cache[d] = F.ls_day(d, force=(d >= self.today - timedelta(days=3))) or []
        return self.cache[d]

    def ad(self, n):
        if n not in self.names:
            try:
                self.names[n] = F.s20_resolve(n)
            except Exception:
                self.names[n] = None
        return self.names[n]

    def bul(self, rec):
        d0 = F.parse_d(rec["tarih"])
        nh = {rec["ev"], self.ad(rec["ev"])} - {None}
        na = {rec["dep"], self.ad(rec["dep"])} - {None}
        best = None
        for off in (0, 1, -1):
            for e in self.gun(d0 + timedelta(days=off)):
                if e["h"] in nh and e["a"] in na:
                    best = e; break
            if best:
                break
        if not best:
            return self.espn_bul(rec, nh, na, d0)       # Livescore'ta yok / erişilemiyor: ESPN (gol dakikalarından İY türetilir)
        r = self.parse(best)
        if r.get("durum") not in ("FT", "AET", "AP", "Postp.", "Canc."):
            # Livescore önbelleği bayat olabilir (erişilemezse eski dosya kullanılır; maç hâlâ 'NS' görünür).
            # Başlangıçtan 3 saat geçtiyse ESPN'den sorgula.
            try:
                ko = datetime.strptime(rec["tarih"] + " " + (rec.get("saat") or "00:00"), "%Y-%m-%d %H:%M").replace(tzinfo=F.now().tzinfo)
                gecti = F.now() - ko >= timedelta(hours=3)
            except Exception:
                gecti = False
            if gecti:
                e = self.espn_bul(rec, nh, na, d0)
                if e:
                    return e
        return r

    def espn_bul(self, rec, nh, na, d0):
        slug = (F.REGK.get(rec["lig"]) or {}).get("espn")
        if not slug:
            return None
        try:
            rows = F.espn_year(slug, d0.year)
        except Exception:
            return None
        for r in rows:
            try:
                if abs((F.parse_d(r[0]) - d0).days) > 1:
                    continue
            except Exception:
                continue
            nz = lambda x: _nrm(x)
            h_ok = (r[1] in nh or self.ad(r[1]) in nh or nz(r[1]) in {nz(x) for x in nh})
            a_ok = (r[2] in na or self.ad(r[2]) in na or nz(r[2]) in {nz(x) for x in na})
            if h_ok and a_ok:
                return dict(durum="FT", hh=r[3], ha=r[4], fh=r[5], fa=r[6], eid=None, kaynak="espn", guncelleme=F.now().isoformat(timespec="minutes"))
        return None

    @staticmethod
    def parse(e):
        ps = e.get("ps") or ""
        out = dict(durum=ps, hh=None, ha=None, fh=None, fa=None, eid=e.get("eid"), guncelleme=F.now().isoformat(timespec="minutes"))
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
        if ps == "FT":
            out.update(fh=fh, fa=fa, hh=hh, ha=ha)
        elif ps in ("AET", "AP"):
            out.update(hh=hh, ha=ha)        # İY geçerli; MS (90 dk) doğrulanamaz
        return out


DURUM_YOK = {"NS": "henüz başlamadı", "Postp.": "ertelendi", "Canc.": "iptal", "Aband.": "yarıda kaldı", "AW": "hükmen", "Int.": "yarıda kaldı", "": "veri yok"}


def yok_neden(rec):
    s = rec.get("sonuc")
    if not s or s.get("bulunamadi"):
        return "maç kaynakta bulunamadı"
    d = s.get("durum", "")
    if d in ("AET", "AP"):
        return "uzatma/penaltı: 90 dk skoru doğrulanamadı"
    return DURUM_YOK.get(d, f"durum: {d}") if d != "FT" else "İY skoru kaynakta yok"


def guncelle(st, now, bitis_kontrol=True, sadece=None):
    """Bitmiş ama sonucu henüz alınmamış tahminlerin sonuçlarını getirir. Dönen: güncellenen kayıt sayısı."""
    S = Sonuclar(); n = 0
    for bid, b in st["batches"].items():
        if sadece and bid not in sadece:
            continue
        for k, rec in b["maclar"].items():
            s = rec.get("sonuc")
            if s and s.get("durum") == "FT" and s.get("hh") is not None:
                continue
            if s and s.get("durum") in ("AET", "AP") and s.get("hh") is not None:
                continue
            ko = kickoff(rec)
            if bitis_kontrol and now < ko + timedelta(hours=BEKLE_SAAT):
                continue
            if (now.date() - F.parse_d(rec["tarih"])).days > GERI_GUN and s:
                continue
            r = S.bul(rec)
            if r is not None:
                rec["sonuc"] = r; n += 1
            elif not s:
                rec["sonuc"] = dict(durum="", hh=None, ha=None, fh=None, fa=None, guncelleme=F.now().isoformat(timespec="minutes"), bulunamadi=True)
    return n


def kickoff(rec):
    try:
        h, m = (rec.get("saat") or "00:00").split(":")
        return datetime(*F.parse_d(rec["tarih"]).timetuple()[:3], int(h), int(m), tzinfo=F.TZ)
    except Exception:
        return datetime(*F.parse_d(rec["tarih"]).timetuple()[:3], 23, 59, tzinfo=F.TZ)


# ----------------------------------------------------------------------------- değerlendirme
def s3(a, b):
    return "1" if a > b else ("2" if a < b else "X")


def gercek(rec):
    s = rec.get("sonuc") or {}
    hh, ha, fh, fa = s.get("hh"), s.get("ha"), s.get("fh"), s.get("fa")
    return dict(iy=(s3(hh, ha) if hh is not None else None), ms=(s3(fh, fa) if fh is not None else None),
                o05=((hh + ha >= 1) if hh is not None else None), hh=hh, ha=ha, fh=fh, fa=fa)


def girdiler(rec):
    """Bir maçın değerlendirilen tahminleri: [(kategori, etiket, tuttu|None)]  (None = sonuç yok)."""
    g = gercek(rec); out = []
    if rec.get("gunluk"):
        out.append(("g_iy05", f"İY 0,5 {rec['yon']}", None if g["o05"] is None else (g["o05"] == (rec["yon"] == "ÜST"))))
        if rec.get("ms_oneri"):
            out.append(("g_ms", f"MS {rec['ms_oneri']}", None if g["ms"] is None else g["ms"] == rec["ms_oneri"]))
        if rec.get("msu_oneri"):
            hat, yon = rec["msu_oneri"].split()
            top = None if g["fh"] is None else g["fh"] + g["fa"]
            out.append(("g_msu", f"MS {rec['msu_oneri']}", None if top is None else ((top > float(hat)) if yon == "ÜST" else (top < float(hat)))))
        if rec.get("kg_oneri"):
            kgv = None if g["fh"] is None else (g["fh"] > 0 and g["fa"] > 0)
            out.append(("g_kg", rec["kg_oneri"], None if kgv is None else kgv == (rec["kg_oneri"] == "KG VAR")))
        if rec.get("kor_oneri"):
            out.append(("g_kor", f"Korner MS {rec['kor_oneri']}", kor_hit(rec)))
        return out
    if rec.get("iy05_genel"):
        out.append(("iy05_genel", "İY 0,5 Üst", g["o05"]))
    if rec.get("iy05_istenen"):
        out.append(("iy05_istenen", "İY 0,5 Üst", g["o05"]))
    out.append(("ref", "İY 0,5 Üst", g["o05"]))
    for sym in sorted(rec.get("ms") or {}):
        out.append(("ms", f"MS {sym}", None if g["ms"] is None else g["ms"] == sym))
    if rec.get("kor_oneri") and (rec.get("iy05_genel") or rec.get("iy05_istenen")):
        out.append(("kor", f"Korner MS {rec['kor_oneri']}", kor_hit(rec)))
    return out


def kor_hit(rec):
    """KA-21: MS toplam korner gerçek sonucu bulunursa tuttu/tutmadı, yoksa None (sonuç yok)."""
    if (rec.get("sonuc") or {}).get("fh") is None:
        return None
    n, _ = kor_gercek(rec)
    return None if n is None else KR.tuttu(rec["kor_oneri"], n)


def kor_gercek(rec):
    s = rec.get("sonuc") or {}
    if s.get("korner") is not None:
        return s["korner"], s.get("korner_kaynak")
    n, kay = KR.gercek_ms(rec)
    if n is not None and isinstance(rec.get("sonuc"), dict):
        rec["sonuc"]["korner"] = n; rec["sonuc"]["korner_kaynak"] = kay      # sonraki raporlar için sakla (kaydet_state ile)
    return n, kay


def topla(recs):
    """kategori -> [tuttu, tutmadı, yok]"""
    t = {k: [0, 0, 0] for k in KAT_SIRA}
    for rec in recs:
        for kat, _, hit in girdiler(rec):
            t[kat][2 if hit is None else (0 if hit else 1)] += 1
    return t


def oran(c):
    d = c[0] + c[1]
    return f"{c[0]}/{d} (%{c[0] / d * 100:.0f})" if d else "veri yok"


def skor_iy(g):
    return f"{g['hh']}-{g['ha']}" if g["hh"] is not None else "?"


def skor_ms(g):
    return f"{g['fh']}-{g['fa']}" if g["fh"] is not None else "?"


def mac(rec):
    return f"{rec['ev']} - {rec['dep']}"


def lig_ad(rec):
    r = F.REGK.get(rec["lig"], {})
    return f"{r.get('ulke', '')} {r.get('ad', '')}".strip()


def gun_etiket(iso):
    d = F.parse_d(iso)
    return f"{F.GUN_AD.get(d.weekday(), '')} {d.day:02d}.{d.month:02d}.{d.year}"


# ----------------------------------------------------------------------------- rapor metinleri
def kupon_satirlari(recs, kat, baslik, md=False):
    """Bir günün bir kategorisi için tutan/tutmayan/sonuç yok listesi."""
    tut, tutmaz, yok = [], [], []
    for rec in sorted(recs, key=lambda r: (r.get("saat", ""), r["ev"])):
        g = gercek(rec)
        for k, et, hit in girdiler(rec):
            if k != kat:
                continue
            if kat == "iy05_genel" or kat == "iy05_istenen":
                txt = f"{mac(rec)} (İY {skor_iy(g)})"
            elif kat == "g_iy05":
                txt = f"{mac(rec)} — {et} (gerçek İY {skor_iy(g)})"
            elif kat in ("iy", "g_iy"):
                txt = f"{mac(rec)} — {et} (gerçek İY {skor_iy(g)})"
            elif kat in ("ms", "g_ms", "g_msu", "g_kg"):
                txt = f"{mac(rec)} — {et} (gerçek MS {skor_ms(g)})"
            elif kat in ("kor", "g_kor"):
                kn = kor_gercek(rec)[0] if hit is not None else None
                txt = f"{mac(rec)} — {et} (gerçek korner {kn if kn is not None else '?'})"
            else:
                txt = f"{mac(rec)} — {et} (İY {skor_iy(g)}, MS {skor_ms(g)})"
            if hit is None:
                yok.append(f"{txt} — sonuç yok ({'korner sonucu bulunamadı' if kat in ('kor', 'g_kor') and (rec.get('sonuc') or {}).get('fh') is not None else yok_neden(rec)})")
            elif hit:
                tut.append(txt)
            else:
                tutmaz.append(txt)
    n = len(tut) + len(tutmaz) + len(yok)
    if not n:
        return []
    c = [len(tut), len(tutmaz), len(yok)]
    tam = ("tam kupon TUTTU" if (not tutmaz and not yok and tut) else ("tam kupon TUTMADI" if tutmaz else "tam kupon belirsiz (sonuç yok)"))
    L = [f"{baslik}: {oran(c)}" + (f", {len(yok)} sonuç yok" if yok else "") + f"; {tam}"]
    if tut:
        L.append(f"✅ Tutan ({len(tut)}): " + "; ".join(tut))
    if tutmaz:
        L.append(f"❌ Tutmayan ({len(tutmaz)}): " + "; ".join(tutmaz))
    if yok:
        L.append(f"⚪ Sonuç yok ({len(yok)}): " + "; ".join(yok))
    return L


def istatistik_tablo(st, bitis, parti_recs, md=True):
    """Parti + son 7 gün + son 30 gün + tümü, kategori bazında."""
    tum = [r for b in st["batches"].values() for r in b["maclar"].values()]

    def pencere(gun):
        lo = (bitis - timedelta(days=gun - 1)).isoformat(); hi = bitis.isoformat()
        return [r for r in tum if lo <= r["tarih"] <= hi]
    cols = [("Bu rapor", parti_recs), ("Son 7 gün", pencere(7)), ("Son 30 gün", pencere(30)), ("Tümü (kayıtlı)", tum)]
    T = [(ad, topla(rs)) for ad, rs in cols]
    L = ["| Kategori | " + " | ".join(a for a, _ in T) + " |", "|---|" + "---|" * len(T)]
    for k in KAT_SIRA:
        if not any(sum(t[k]) for _, t in T):
            continue
        L.append(f"| {KAT_AD[k]} | " + " | ".join(oran(t[k]) for _, t in T) + " |")
    return L


def rapor_uret(st, bid, bitis):
    b = st["batches"][bid]
    recs = list(b["maclar"].values())
    gunler = sorted({r["tarih"] for r in recs})
    tur_ad = {"hafta": "Hafta sonu ligleri", "ucl": "UEFA Şampiyonlar Ligi", "gunluk": "Günlük liste"}.get(b["tur"], b["tur"])
    gen = F.now()
    M = [f"# Futbol maç sonu kontrolü — {tur_ad} ({', '.join(gun_etiket(d) for d in gunler)})", "",
         f"Hazırlanma: {gen:%d.%m.%Y %H:%M} TSİ. Verilen tahminler (state\\tahminler.json, parti {bid}) gerçek İY ve MS skorlarıyla karşılaştırıldı. "
         "Skor kaynağı: Livescore gün listesi (ücretsiz). Bulunamayan, ertelenen veya bitmemiş maç 'sonuç yok' yazılır. " + F.NOT, ""]
    T = []
    T.append(f"📋 Maç sonu kontrolü — {tur_ad}\n{', '.join(gun_etiket(d) for d in gunler)}\nTahminlerin gerçek İY/MS skorlarıyla karşılaştırması (TSİ).")
    for d in gunler:
        dr = [r for r in recs if r["tarih"] == d]
        M.append(f"## {gun_etiket(d)}")
        tl = [f"📅 {gun_etiket(d)}"]
        for kat in RAPOR_KAT:
            ls = kupon_satirlari(dr, kat, KAT_AD[kat])
            if ls:
                M.append("**" + ls[0] + "**")
                M += ["- " + x for x in ls[1:]]
                tl += ls
                tl.append("")
        ref = topla(dr)["ref"]
        if sum(ref):
            M.append(f"_Referans: o günün sıralanan tüm maçlarında İY 0,5 Üst gerçekleşme oranı {oran(ref)}._\n")
            tl.append(f"Referans (sıralanan tüm maçlar, İY 0,5 Üst): {oran(ref)}")
        T.append("\n".join(tl).strip())
    M.append("## İsabet istatistiği (kategori bazında; yalnızca sonucu bilinen tahminler)")
    tab = istatistik_tablo(st, bitis, recs)
    M += tab
    M.append("")
    M.append("_Yöntem: İY 0,5 Üst = ilk yarı toplam gol ≥ 1. İY/MS sonuçlarında her gün Telegram'da listelenen en olası maçlar değerlendirilir. 'Tam kupon' = listedeki tüm maçların tutması. "
             "Referans satırı, listenin rastgele seçime göre ne kadar iyi olduğunu gösterir. Küçük örneklem kesinlik vermez; bahis tavsiyesi değildir._")
    # telegram istatistik
    ts = ["📈 İsabet istatistiği (tuttu/ sonucu bilinen)"]
    t7 = topla([r for b2 in st["batches"].values() for r in b2["maclar"].values() if (bitis - timedelta(days=6)).isoformat() <= r["tarih"] <= bitis.isoformat()])
    t30 = topla([r for b2 in st["batches"].values() for r in b2["maclar"].values() if (bitis - timedelta(days=29)).isoformat() <= r["tarih"] <= bitis.isoformat()])
    tp = topla(recs)
    for k in KAT_SIRA:
        if not (sum(tp[k]) or sum(t7[k]) or sum(t30[k])):
            continue
        ts.append(f"• {KAT_AD[k]}: bu rapor {oran(tp[k])}; son 7 gün {oran(t7[k])}; son 30 gün {oran(t30[k])}")
    ts.append(F.NOT)
    T.append("\n".join(ts))
    if b["tur"] == "hafta":      # pazartesi hafta sonu raporunun sonuna: kalibrasyon tablosu + lig karnesi
        try:
            import futbol_kal as KL
            mm, tt = KL.hafta_bolum(st, bitis, recs)
            M += mm; T.append(tt)
        except Exception as e:
            F.log(f"[Sonuç] kalibrasyon bölümü eklenemedi: {type(e).__name__}: {e}")
    return "\n".join(M), T


# ----------------------------------------------------------------------------- pazar konularına sonuç tutarlılığı (FB-10 / FB-12)
# Her sonuç raporu (günlük liste her gün 10:45, hafta sonu Pazartesi, ŞL) sonrasında her pazar konusu yalnızca kendi pazarının
# sonuçlarını alır. Mevcut değerlendirme kuralları (girdiler) kullanılır; hesap değişmez. IYKORNER konusu bitmiş maçların
# FotMob 1. yarı korner verisiyle değerlendirilir (1H + 2H == FT doğrulamalı; veri yoksa sonuç yok sayılır).
# Hafta sonu/ŞL kayıtlarında KG ve MS gol önerisi saklanmadığı için o partilerde KG konusu atlanır, MS konusu yalnızca 1/X/2 gösterir.
PAZAR_SONUC_SIRA = ("IY05", "IYKORNER", "IYMS", "MS", "KG")
PAZAR_SONUC_BASLIK = {"IY05": "📊 İ.Y 0.5 Alt/Üst", "IYKORNER": "🚩 İ.Y Korner Tahmini", "IYMS": "🎯 İlk Yarı MS (İY/MS)",
                      "MS": "⚽ MS (Maç Sonucu)", "KG": "🤝 KG Var/Yok"}


def _rapor_listesinde(b, rec):
    """Hafta sonu / ŞL partisinde bu maç pazar konularına gönderilen listedeydi mi? (rapor_pazar_maclari ile aynı kural:
    günün genel ilk top'u, istenen ülkelerden ilk top_ist, MS sonuç analizinde listelenen maçlar)."""
    lb = b.get("liste_boyu") or {}
    if rec.get("iy05_genel") or rec.get("iy05_istenen"):
        return True
    if lb.get("iy05") and rec.get("sira") and rec["sira"] <= lb["iy05"]:
        return True
    return bool(rec.get("ms"))


def _vurus(et, top):
    hat, yon = et.split()
    return (top > float(hat)) if yon == "ÜST" else (top < float(hat))


def iy_korner_gercek(rec):
    """Bitmiş maçın 1. yarı toplam korneri (FotMob). -> (toplam, (ev_iy, dep_iy), kaynak) | (None, None, neden)"""
    s = rec.get("sonuc") or {}
    if s.get("fh") is None:
        return None, None, "maç sonucu yok"
    if s.get("iy_korner") is not None:
        par = s.get("iy_korner_par")
        return s["iy_korner"], tuple(par) if par else None, s.get("iy_korner_kaynak") or "FotMob"
    try:
        import futbol_fotmob as FM
        res = FM.mac_iy_korner(rec["lig"], rec["ev"], rec["dep"], rec["tarih"])
    except Exception as e:
        return None, None, f"alınamadı ({type(e).__name__})"
    if not res:
        return None, None, "FotMob İY korner bulunamadı"
    ev_k, dep_k = res
    top = ev_k + dep_k
    if isinstance(rec.get("sonuc"), dict):
        rec["sonuc"]["iy_korner"] = top
        rec["sonuc"]["iy_korner_par"] = [ev_k, dep_k]
        rec["sonuc"]["iy_korner_kaynak"] = "FotMob"
    return top, (ev_k, dep_k), "FotMob"


def pazar_sonuclari(b, ad):
    """Partideki maçlar için bir pazarın sonuçları: [(rec, etiket, tuttu|None, ek)]."""
    out = []
    gunluk = b.get("tur") == "gunluk"
    for rec in b["maclar"].values():
        if not gunluk and not _rapor_listesinde(b, rec):
            continue
        g = gercek(rec)
        if ad == "IY05":
            if gunluk:
                yon = rec.get("yon")
                if not yon:
                    continue
            else:
                if rec.get("p") is None:
                    continue
                yon = "ÜST" if rec["p"] >= 0.5 else "ALT"      # g10_yon ile aynı kural (konuda gösterilen yön)
            out.append((rec, f"İY 0,5 {yon}", None if g["o05"] is None else g["o05"] == (yon == "ÜST"), f"gerçek İY {skor_iy(g)}"))
        elif ad == "IYKORNER":
            et = rec.get("kor_iy_oneri")
            if not et or "pas" in et.lower():
                continue
            top, par, _ = iy_korner_gercek(rec)
            hit = None if top is None else _vurus(et, top)
            ek = f"gerçek İY korner {top} ({par[0]}-{par[1]})" if (top is not None and par) else (f"gerçek İY korner {top}" if top is not None else "gerçek İY korner ?")
            out.append((rec, f"İY Korner {et}", hit, ek))
        elif ad == "KG":
            et = rec.get("kg_oneri")
            if not et:
                continue
            kgv = None if g["fh"] is None else (g["fh"] > 0 and g["fa"] > 0)
            out.append((rec, et, None if kgv is None else kgv == (et == "KG VAR"), f"gerçek MS {skor_ms(g)}"))
        elif ad == "MS":
            if gunluk:
                o = rec.get("ms_oneri")
            else:
                dd = rec.get("ms_dagilim") or {}
                o = max("1X2", key=lambda x: dd.get(x, 0)) if dd else None
            satirlar = []
            if o:
                satirlar.append((f"MS {o}", None if g["ms"] is None else g["ms"] == o, f"gerçek MS {skor_ms(g)}"))
            if rec.get("msu_oneri"):
                top = None if g["fh"] is None else g["fh"] + g["fa"]
                satirlar.append((f"MS gol {rec['msu_oneri']}", None if top is None else _vurus(rec["msu_oneri"], top), f"gerçek MS {skor_ms(g)}"))
            for et, hit, ek in satirlar:
                out.append((rec, et, hit, ek))
        elif ad == "IYMS":
            if gunluk:
                top3 = [c for c, _ in (rec.get("combo_top3") or [])] or ([rec["combo"]] if rec.get("combo") else [])
            else:
                top3 = [rec["combo"]] if rec.get("combo") else []
            if not top3:
                continue
            ger = f"{g['iy']}/{g['ms']}" if g["iy"] and g["ms"] else None
            if gunluk and len(top3) > 1:
                et = "İY/MS " + " · ".join(top3[:3])
                hit = None if ger is None else ger in top3[:3]
                ek = f"gerçek İY/MS {ger or '?'}" + (" · 1. seçim" if ger is not None and ger == top3[0] else "")
                out.append((rec, et, hit, ek, None if ger is None else ger == top3[0]))
            else:
                out.append((rec, f"İY/MS {top3[0]}", None if ger is None else ger == top3[0], f"gerçek İY/MS {ger or '?'}"))
    return out


def _oran_s(t, n):
    return f"{t}/{n} (%{t / n * 100:.0f})" if n else "veri yok"


def pazar_sonuc_mesaji(b, bid, ad):
    """Bir pazar konusu için sonuç tutarlılığı mesajı (liste) ya da değerlendirilmiş tahmin yoksa None."""
    rows = pazar_sonuclari(b, ad)
    bilinen = [x for x in rows if x[2] is not None]
    if not bilinen:
        return None
    gunler = sorted({r["tarih"] for r in b["maclar"].values()})
    tur_ad = {"hafta": "Hafta sonu ligleri", "ucl": "UEFA Şampiyonlar Ligi", "gunluk": "Günlük liste"}.get(b["tur"], b["tur"])
    L = [f"{PAZAR_SONUC_BASLIK[ad]} — sonuç tutarlılığı", f"{tur_ad} · " + ", ".join(gun_etiket(d) for d in gunler), ""]
    tut = [x for x in rows if x[2] is True]; tutmaz = [x for x in rows if x[2] is False]; yok = [x for x in rows if x[2] is None]
    def sat(x):
        return f"{x[0].get('saat', '')} {mac(x[0])} — {x[1]} ({x[3]})".strip()
    for bas, lst, im in (("Tutan", tut, "✅"), ("Tutmayan", tutmaz, "❌"), ("Sonuç yok", yok, "⚪")):
        if lst:
            L.append(f"{im} {bas} ({len(lst)}):")
            L += ["  " + sat(x) for x in sorted(lst, key=lambda x: (x[0]["tarih"], x[0].get("saat", ""), x[0]["ev"]))]
    L.append("")
    L.append(f"📈 Tutarlılık: {_oran_s(len(tut), len(tut) + len(tutmaz))}" + (f", {len(yok)} sonuç yok" if yok else ""))
    if ad == "IYMS" and any(len(x) > 4 for x in rows):
        ilk = [x for x in rows if len(x) > 4 and x[4] is not None]
        L.append(f"📈 1. seçim (en olası İY/MS) tutarlılığı: {_oran_s(sum(1 for x in ilk if x[4]), len(ilk))}")
        L.append("Tutarlılık: gerçek İY/MS, gösterilen en olası 3 kombinasyonun içindeyse tuttu sayılır.")
    if ad == "MS" and any(x[1].startswith("MS gol") for x in rows) and any(not x[1].startswith("MS gol") for x in rows):
        for onek, nm in (("MS gol", "MS gol çizgisi"), ("MS ", "MS 1/X/2")):
            alt = [x for x in rows if x[2] is not None and (x[1].startswith("MS gol") if onek == "MS gol" else not x[1].startswith("MS gol"))]
            if alt:
                L.append(f"  • {nm}: {_oran_s(sum(1 for x in alt if x[2]), len(alt))}")
    L.append("")
    L.append(F.NOT)
    return "\n".join(L)


def pazar_sonuc_gonder(b, bid, tg_send, dry=False):
    """Pazar konularına kendi sonuç tutarlılıklarını gönderir. İ.Y 0.5 ilk; diğerleri ortak hız sınırıyla. Hatalar ana raporu bozmaz."""
    import futbol_hedef as H
    if not H.forum():
        return []
    giden = []
    for ad in PAZAR_SONUC_SIRA:
        try:
            if H.konu(ad) is None:
                continue
            m = pazar_sonuc_mesaji(b, bid, ad)
            if not m:
                F.log(f"[Sonuç] {ad}: değerlendirilmiş tahmin yok; konu atlandı")
                continue
            if tg_send([m], dry=dry, hedef=ad):
                giden.append(ad)
        except Exception as e:
            F.log(f"[Sonuç] {ad} konusuna sonuç tutarlılığı gönderilemedi: {type(e).__name__}")
    if giden:
        F.log(f"[Sonuç] pazar sonuç tutarlılığı gönderildi: {', '.join(giden)}")
    return giden


# ----------------------------------------------------------------------------- ana akış
def hazir_partiler(st, tur, now, yeniden=False, bid=None):
    out = []
    for k, b in st["batches"].items():
        if bid and k != bid:
            continue
        if tur != "auto" and b["tur"] != tur:
            continue
        if b.get("raporlandi") and not yeniden:
            continue
        if not b["maclar"]:
            continue
        if not b.get("gonderildi") and not os.environ.get("FUTBOL_STATE_FILE"):
            continue                      # liste kanala hiç gönderilmediyse sonuç raporu da yok
        son = max(kickoff(r) for r in b["maclar"].values())
        if now >= son + timedelta(hours=BEKLE_SAAT):
            out.append(k)
        else:
            F.log(f"[Sonuç] parti {k}: son maç {son:%d.%m %H:%M} + {BEKLE_SAAT} sa bekleniyor; şimdilik rapor yok")
    return sorted(out)


def calistir(tur, tg_send, dry=False, yeniden=False, no_telegram=False, bid=None, bitis=None):
    t0 = time.time()
    now = F.now()
    st = yukle()
    if not st["batches"]:
        F.log("[Sonuç] kayıtlı tahmin yok; yapılacak bir şey yok")
        return 0
    n = guncelle(st, now)
    F.log(f"[Sonuç] {n} tahmin için sonuç güncellendi")
    kaydet_state(st)
    parts = hazir_partiler(st, tur, now, yeniden, bid)
    if not parts:
        F.log(f"[Sonuç] ({tur}) raporlanacak biten parti yok; mesaj gönderilmedi")
        return 0
    for p in parts:
        b = st["batches"][p]
        bt = bitis or max(F.parse_d(r["tarih"]) for r in b["maclar"].values())
        md, T = rapor_uret(st, p, bt)
        os.makedirs(F.RAPOR, exist_ok=True)
        pref = {"hafta": "sonuc_", "ucl": "sonuc_ucl_", "gunluk": "sonuc_gunluk_"}.get(b["tur"], "sonuc_x_")
        pth = os.path.join(F.RAPOR, f"{pref}{p}.md")
        open(pth, "w", encoding="utf-8").write(md)
        open(os.path.join(F.RAPOR, pref + "latest.md"), "w", encoding="utf-8").write(md)
        F.log(f"[Sonuç] rapor yazıldı: {pth} ({len(md)} karakter)")
        if not no_telegram or dry:
            ok = tg_send(T, dry=dry)
            try:    # forum: sonuç raporu ayrıca 📋 Günlük Sonuç Raporu konusuna (yalnızca yönlendirme; rapor metni aynı)
                import futbol_hedef as H
                if H.konu("SONUC") is not None:
                    tg_send(T, dry=dry, hedef="SONUC")
            except Exception as e:
                F.log(f"[Sonuç] SONUC konusuna gönderilemedi: {type(e).__name__}")
            try:    # pazar konuları: her konu kendi pazarının sonuç tutarlılığını alır (İ.Y 0.5 ilk); hata ana raporu etkilemez
                pazar_sonuc_gonder(b, p, tg_send, dry=dry)
            except Exception as e:
                F.log(f"[Sonuç] pazar sonuç tutarlılığı gönderilemedi: {type(e).__name__}")
        else:
            ok = True; F.log("Telegram: KAPALI (--no-telegram)")
        if not dry and ok:
            b["raporlandi"] = F.now().isoformat(timespec="minutes")
    kaydet_state(st)
    F.log(f"[Sonuç] tamam, {time.time() - t0:.0f} sn")
    return 0
