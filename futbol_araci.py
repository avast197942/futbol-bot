"""
title: Futbol İY Analiz Aracı
author: Kaya
version: 1.0
description: Cuma-Cumartesi-Pazar İY 0,5 Üst önerileri ve İY/MS sonuç analizi; son raporu ve takım istatistiklerini okur (PC'de ücretsiz çalışan futbol botunun çıktısı).
"""
import json, os, re, time, unicodedata
from datetime import datetime

_HOME = os.environ.get("FUTBOL_HOME") or os.path.expandvars(r"%USERPROFILE%\kaya\futbol")
_GUN = {"cuma": 4, "cumartesi": 5, "cmt": 5, "pazar": 6, "friday": 4, "saturday": 5, "sunday": 6}
_NOT = "Bu bir istatistik çalışmasıdır; kesinlik veya garanti içermez, bahis tavsiyesi değildir."


def _fold(s):
    s = (s or "").replace("ß", "ss").replace("ı", "i").replace("İ", "i").replace("ø", "o").replace("æ", "ae")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9 ]", " ", s).strip()


def _rapor_dir():
    return os.path.join(_HOME, "rapor")


def _load():
    p = os.path.join(_rapor_dir(), "latest.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _text(name):
    try:
        with open(os.path.join(_rapor_dir(), name), encoding="utf-8") as f:
            return f.read()
    except Exception:
        return None


def _yok():
    return ("Henüz rapor yok. Futbol botu Perşembe 20:00 ve Cuma 10:00'da (TSİ) çalışır; elle çalıştırmak için PC'de "
            "%USERPROFILE%\\kaya\\futbol\\futbol_run.cmd rapor komutunu verin.")


def _yas(js):
    try:
        t = datetime.fromisoformat(js["olusturma"])
        saat = (datetime.now(t.tzinfo) - t).total_seconds() / 3600
        return f"Rapor zamanı: {t:%d.%m.%Y %H:%M} TSİ ({saat:.0f} saat önce)" + ("; 36 saatten eski olabilir, güncelleme gerekebilir." if saat > 36 else ".")
    except Exception:
        return ""


def _p(x):
    return "%" + str(int(round(x * 100)))


def _n2(x):
    return f"{x:.2f}".replace(".", ",")


def _satir(m):
    if m.get("yetersiz"):
        return f"{m['tarih'][8:]}.{m['tarih'][5:7]} {m['saat']} {m['ev']} - {m['dep']} [{m['lig']}]: sıralanmadı ({m.get('neden', 'veri yetersiz')})"
    iy, ms = m["iy"], m["ms"]
    return (f"{m['tarih'][8:]}.{m['tarih'][5:7]} {m['saat']} {m['ev']} - {m['dep']} [{m['lig']}]: İY0,5Ü {_p(m['p'])} "
            f"(ev evde {m['ev_o05']}/{m['n_ev']}, dep deplasmanda {m['dep_o05']}/{m['n_dep']}, beklenen İY gol {_n2(m['lam_ev'])}+{_n2(m['lam_dep'])}, güven {m['guven']}); "
            f"İY 1/X/2 {_p(iy['1'])}/{_p(iy['X'])}/{_p(iy['2'])}; MS 1/X/2 {_p(ms['1'])}/{_p(ms['X'])}/{_p(ms['2'])}; "
            f"İY/MS " + ", ".join(f"{c} {_p(p)}" for c, p in m["combo"]) + "; " + _s20(m))


def _p1(x):
    v = round(x * 100, 1)
    return "%" + (str(int(v)) if v == int(v) else str(v).replace(".", ","))


def _s20(m):
    """Son 20 maç (tüm turnuvalar) İY 0,5 Üst satırı; veri yoksa 'veri yok' yazar."""
    s = m.get("s20")
    if not s:
        return "Son 20 maç İY 0,5 Üst: veri yok"
    def t(x):
        if not x or x.get("p") is None:
            return "veri yok"
        e = f"{_p1(x['p'])} ({x['o05']}/{x['m']})"
        return e + (f" [yalnızca {x['n']} maç bulundu]" if x["n"] < 20 else "")
    return f"Son 20 maç İY 0,5 Üst: Ev {t(s['ev'])}, Dep {t(s['dep'])}, Ort. " + (_p1(s["ort"]) if s.get("ort") is not None else "veri yok")


def _bul_mac(js, q):
    q = _fold(q)
    out = []
    for m in js.get("maclar", []):
        if q and (q in _fold(m["ev"]) or q in _fold(m["dep"])):
            out.append(m)
    return out


class Tools:
    def __init__(self):
        pass

    def futbol_rapor(self, bolum: str = "ozet") -> str:
        """
        Futbol İY botunun en son raporunu verir (Cuma-Cumartesi-Pazar maçları için İY 0,5 Üst önerileri ve İY/MS sonuç analizi).
        :param bolum: ozet (kapsam), tavsiye (İY 0,5 Üst listeleri), sonuc (İY ve MS sonuç analizi), istatistik (takım istatistikleri), yontem (yöntem ve sınırlar) veya tam
        :return: raporun ilgili bölümü
        """
        js = _load(); txt = _text("latest.md")
        if not js or not txt:
            return _yok()
        parts = re.split(r"\n(?=## \d\))", txt)
        idx = {"ozet": 1, "kapsam": 1, "tavsiye": 2, "iy": 2, "sonuc": 3, "sonuç": 3, "istatistik": 4, "yontem": 5, "yöntem": 5}
        b = _fold(bolum)
        if b in ("tam", "hepsi", ""):
            return _yas(js) + "\n" + txt[:12000]
        n = idx.get(b, 1)
        head = parts[0].split("\n")[0]
        sec = next((p for p in parts if p.startswith(f"## {n})")), txt[:3000])
        return _yas(js) + "\n" + head + "\n" + sec[:9000]

    def gunun_listesi(self, gun: str = "cuma", adet: int = 10, sadece_istenen: bool = False) -> str:
        """
        Belirli bir gün (cuma, cumartesi, pazar) için İY 0,5 Üst olasılığına göre sıralı maç listesi.
        :param gun: cuma, cumartesi veya pazar
        :param adet: kaç maç (1-25)
        :param sadece_istenen: true ise yalnızca Fransa, Belçika, İspanya, Japonya, Güney Kore, Almanya, Ukrayna, Brezilya ve Arjantin ligleri
        :return: sıralı liste (olasılık, ev/deplasman İY gol oranları, İY ve MS dağılımı)
        """
        js = _load()
        if not js:
            return _yok()
        wd = _GUN.get(_fold(gun))
        if wd is None:
            return "Gün olarak cuma, cumartesi veya pazar yazın."
        ist = set()
        if sadece_istenen:
            ist = {k for k, _ in js.get("kapsam", {}).get("var", [])}
            ist = {k for k in ist if k[:3] in ("FRA", "BEL", "ESP", "JPN", "KOR", "GER", "UKR", "BRA", "ARG")}
        rows = [m for m in js["maclar"] if datetime.fromisoformat(m["tarih"]).weekday() == wd and not m.get("yetersiz") and (not ist or m["lig"] in ist)]
        rows.sort(key=lambda m: -m["p"])
        n = max(1, min(int(adet), 25))
        if not rows:
            return f"{gun} için sıralanabilir maç yok (maç yok ya da veri yetersiz)."
        return _yas(js) + "\n" + "\n".join(f"{i}. {_satir(m)}" for i, m in enumerate(rows[:n], 1)) + "\n" + _NOT

    def mac_analizi(self, takim: str) -> str:
        """
        Bir takımın Cuma-Pazar arasındaki maçı için İY 0,5 Üst olasılığı, İY ve MS sonuç dağılımı, İY/MS kombinasyonu ve iki takımın sezon istatistikleri.
        :param takim: takım adı (ör. Galatasaray, Bayern, Lyon); yazım kolay eşleştirilir
        :return: maç analizi ve takım istatistikleri
        """
        js = _load()
        if not js:
            return _yok()
        ms = _bul_mac(js, takim)
        if not ms:
            return f"'{takim}' için Cuma-Pazar fikstüründe maç bulunamadı (takım adını İngilizce/orijinal yazmayı deneyin ya da futbol_rapor aracını kullanın)."
        out = [_yas(js)]
        for m in ms[:3]:
            out.append(_satir(m))
            for t in (m["ev"], m["dep"]):
                out.append(self._takim_blok(js, t))
        out.append(_NOT)
        return "\n".join(out)

    def _takim_blok(self, js, t):
        q = _fold(t)
        for key, rows in js.get("takimlar", {}).items():
            if _fold(key.split("|", 1)[1]) == q:
                return self._fmt_takim(key.split("|", 1)[1], rows)
        return f"{t}: istatistik kaydı yok"

    def _fmt_takim(self, ad, rows):
        by = {}
        for x in rows:
            by.setdefault(x["sezon"], {})[x["kapsam"]] = x

        def o(x):
            return f"{x['iy05']}/{x['iy']} ({_p(x['iy05'] / x['iy'])})" if x and x["iy"] else "—"
        L = [f"{ad}:"]
        for s, d in by.items():
            t = d.get("tümü")
            if not t:
                continue
            gol = f"{_n2(t['iy_at'])}-{_n2(t['iy_ye'])}" if t["iy"] else "—"
            L.append(f"  {s}: {t['ms']} maç | İY0,5Ü {o(t)}; evde {o(d.get('evde'))}; deplasmanda {o(d.get('deplasmanda'))} | İY gol {gol} | MS gol {_n2(t['ms_at'])}-{_n2(t['ms_ye'])} | G-B-M {t['g']}-{t['b']}-{t['m']}")
        return "\n".join(L)

    def takim_istatistik(self, takim: str) -> str:
        """
        Bir takımın son 5 sezonluk İY ve MS istatistikleri (İY 0,5 Üst oranı, ev/deplasman ayrımı, İY gol atma/yeme ortalaması, MS gol ve galibiyet-beraberlik-mağlubiyet).
        :param takim: takım adı (ör. Fenerbahce, Bayern, PSG); yazım kolay eşleştirilir
        :return: sezon bazlı istatistik satırları
        """
        js = _load()
        if not js:
            return _yok()
        q = _fold(takim)
        hit = [(k, v) for k, v in js.get("takimlar", {}).items() if q and q in _fold(k.split("|", 1)[1])]
        if not hit:
            return f"'{takim}' için istatistik bulunamadı (yalnızca kapsamdaki liglerde son 45 günde maç oynayan takımlar tutulur)."
        hit.sort(key=lambda kv: (_fold(kv[0].split("|", 1)[1]) != q, len(kv[0])))
        return _yas(js) + "\n" + "\n".join(f"[{k.split('|')[0]}] " + self._fmt_takim(k.split("|", 1)[1], v) for k, v in hit[:4])

    def lig_maclari(self, lig_veya_ulke: str, adet: int = 15) -> str:
        """
        Bir ülkenin veya ligin Cuma-Pazar maçları ve İY 0,5 Üst olasılıkları (ör. Fransa, Japonya, Bundesliga, K League).
        :param lig_veya_ulke: ülke (Türkçe) ya da lig adı
        :param adet: kaç maç (1-30)
        :return: olasılığa göre sıralı maçlar
        """
        js = _load()
        if not js:
            return _yok()
        q = _fold(lig_veya_ulke)
        kap = {k: (a, b) for k, b in js.get("kapsam", {}).get("var", []) for a in [k]}
        tr = {"fransa": "FRA", "belcika": "BEL", "ispanya": "ESP", "japonya": "JPN", "kore": "KOR", "guney kore": "KOR", "almanya": "GER", "ukrayna": "UKR", "brezilya": "BRA", "arjantin": "ARG",
              "ingiltere": "ENG", "iskocya": "SCO", "italya": "ITA", "hollanda": "NED", "portekiz": "POR", "turkiye": "TUR", "yunanistan": "GRE", "avusturya": "AUT", "isvicre": "SUI",
              "danimarka": "DEN", "norvec": "NOR", "isvec": "SWE", "polonya": "POL", "romanya": "ROU", "rusya": "RUS"}
        pre = tr.get(q)
        rows = []
        for m in js["maclar"]:
            if (pre and m["lig"].startswith(pre)) or (q and q in _fold(m.get("sahne", ""))) or (q and q.upper() == m["lig"]):
                rows.append(m)
        if not rows:
            return f"'{lig_veya_ulke}' için Cuma-Pazar maçı bulunamadı (sezon dışı/ara olabilir; futbol_rapor('ozet') kapsamı gösterir)."
        rows.sort(key=lambda m: (m.get("yetersiz", False), -m.get("p", 0)))
        n = max(1, min(int(adet), 30))
        return _yas(js) + "\n" + "\n".join(f"{i}. {_satir(m)}" for i, m in enumerate(rows[:n], 1)) + "\n" + _NOT

    def ucl_raporu(self, bolum: str = "tam") -> str:
        """
        UEFA Şampiyonlar Ligi günü için en son raporu verir (haftanın her günü; İY 0,5 Üst sıralaması, İY ve MS sonuç analizi, son 5 sezon ŞL istatistiği).
        :param bolum: kapsam, tavsiye (İY 0,5 Üst), sonuc (İY ve MS), istatistik, yontem veya tam
        :return: ŞL raporunun ilgili bölümü; ŞL maçı olmayan günlerde rapor üretilmez
        """
        txt = _text("ucl_latest.md")
        if not txt:
            return "Henüz Şampiyonlar Ligi raporu yok (rapor yalnızca ŞL maçı olan günlerde üretilir). Elle: %USERPROFILE%\\kaya\\futbol\\futbol_run.cmd ucl --tarih YYYY-MM-DD"
        b = _fold(bolum)
        if b in ("tam", "hepsi", ""):
            return txt[:12000]
        n = {"kapsam": 1, "ozet": 1, "tavsiye": 2, "iy": 2, "sonuc": 3, "istatistik": 4, "yontem": 5}.get(b, 1)
        parts = re.split(r"\n(?=## \d\))", txt)
        sec = next((p for p in parts if p.startswith(f"## {n})")), txt[:3000])
        return parts[0].split("\n")[0] + "\n" + sec[:9000]

    def sonuc_raporu(self, tur: str = "hafta") -> str:
        """
        Biten maçların tahmin sonuçlarını verir: her tahmin tuttu mu tutmadı mı (İY 0,5 Üst, İY sonucu, MS sonucu, İY/MS), tutan/tutmayan kuponlar ve isabet istatistiği (günlük, son 7 ve 30 gün).
        :param tur: hafta (hafta sonu ligleri; Pazartesi öğlen hazırlanır), ucl (Şampiyonlar Ligi; maçın ertesi sabahı) veya gunluk (Günlük 10 listesi; ertesi sabah 10:45)
        :return: son maç sonu kontrol raporu
        """
        k = _fold(tur)
        txt = _text("sonuc_ucl_latest.md" if k in ("ucl", "sl", "sampiyonlar ligi") else ("sonuc_gunluk_latest.md" if k in ("gunluk", "gunluk 10") else "sonuc_latest.md"))
        if not txt:
            return "Henüz maç sonu kontrol raporu yok (maçlar bitince otomatik hazırlanır: hafta sonu ligleri Pazartesi 12:00, Şampiyonlar Ligi ertesi sabah 10:30)."
        return txt[:12000]

    def gunluk_10(self) -> str:
        """
        Günlük 10 maç tavsiyesi: o gün 19:00 sonrası maçlardan (İngiltere, Almanya, Fransa, Belçika, Hollanda, İspanya, İtalya, Ukrayna) İY 0,5 ÜST/ALT beklentisi, İY/MS beklentisi, son 20 maç İY 0,5 Üst yüzdesi ve kısa gerekçe.
        :return: en son Günlük 10 raporu
        """
        txt = _text("gunluk10_latest.md")
        if not txt:
            return "Henüz Günlük 10 raporu yok (her gün 15:00'te hazırlanır; o gün 19:00 sonrası uygun maç yoksa rapor üretilmez)."
        return txt[:12000]

    def rapor_durumu(self) -> str:
        """
        Son raporun ne zaman hazırlandığını ve kaç maçı kapsadığını söyler.
        :return: durum bilgisi
        """
        js = _load()
        if not js:
            return _yok()
        ok = sum(1 for m in js["maclar"] if not m.get("yetersiz"))
        return f"{_yas(js)} Hafta sonu: {', '.join(js['gunler'])}. Analiz edilen maç: {len(js['maclar'])}, sıralanabilen: {ok}, veri yetersiz: {len(js['maclar']) - ok}."
