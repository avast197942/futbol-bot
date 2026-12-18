"""⚽ Futbol Telegram soru-cevap botu (uzun yoklama / getUpdates; yalnızca standart kütüphane; ücretsiz modeller; Grok kotası 0).
Bot: FUTBOL_TELEGRAM_BOT_TOKEN (Telegram botunuz). Bu token ile getUpdates çağıran başka süreç YOK (21.11.2026 kontrol edildi; webhook yok).
Ne yapar:
  - Canlı maç EKRAN GÖRÜNTÜSÜ: görsel model (Gemini ücretsiz -> LiteLLM yedek) takımları, dakikayı, skoru ve görünen istatistikleri okur.
    Maç Maçkolik/iddaa canlı verisinde bulunursa dakika/skor/istatistik/canlı oran oradan alınır (daha güvenilir). Sonra kodla:
    İY gol VAR/YOK (İY 0.5 Üst olasılığı), gerekirse 2. yarı / MS 0.5-3.5 Üst olasılıkları + Yüksek/Düşük güven + kısa gerekçe.
    Lig sınırı yok (Çin Ligi dahil); veri azsa güven 'Düşük'.
  - Metin sorusu: mesajda bugünkü bir maçın iki takımı geçiyorsa o maç için aynı hesap; yoksa ücretsiz modelle kısa genel cevap.
Yetki: FUTBOL ANALİZ kanalı (kanal gönderileri: fotoğraf her zaman; metin '?' içerirse ya da /soru ile), kanalın kurucusu/yöneticileri
       (insan) ve state\\futbol_izinli.txt içindeki kullanıcı/grup kimlikleri. Diğerlerine kimliğini söyleyen kısa ret mesajı gider.
Kullanım: futbol_tgbot.py                         (dinler; tek kopya)
          futbol_tgbot.py --test-foto resim.png [--not "metin"]   (Telegram'a hiçbir şey göndermez)
          futbol_tgbot.py --test-metin "Galatasaray Fenerbahçe maçı ne olur?"
"""
import base64, json, math, os, re, socket, sys, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import futbol_canli as C          # env_yukle() burada çalışır
import futbol_hedef as H          # hedef sohbetler (CANLI/GUNLUK/SS kanalları, UYE grubu)
F = C.F

LOGN = "futbol_tgbot"
_cid = (os.environ.get("FUTBOL_TELEGRAM_CHAT_ID") or "").strip()
KANAL = int(_cid) if _cid else None
STATE = os.path.join(C.STATE_D, "futbol_tgbot.json")
IZIN = os.path.join(C.STATE_D, "futbol_izinli.txt")
GECMIS = os.path.join(C.STATE_D, "futbol_tgbot_gecmis.jsonl")
KILIT_PORT = 47242
GUNLUK_LIMIT = 150
YONETICI_TTL = 300          # sn: getChatMember (kurucu/yönetici) sonucu önbellek süresi
AD = "⚽ Futbol Analiz Botu"
NOT = "İstatistiksel tahmindir, kesinlik yoktur; bahis tavsiyesi değildir."
GEMINI_MODELLER = ("gemini-flash-latest", "gemini-3.1-flash-lite", "gemini-3.5-flash")
YARDIM = (f"{AD}\n\nNasıl kullanılır:\n"
          "1) Canlı maçın ekran görüntüsünü gönderin (skor, dakika ve varsa istatistikler görünsün). Kanalda başlık gerekmez; özelden de olur.\n"
          "2) Metinle sorun: \"Galatasaray Fenerbahçe maçında İY gol olur mu?\" (kanalda soru işaretiyle ya da /soru ile).\n"
          "Cevap (Futbol SS Analiz Botu): önce iki takımın son 5 sezon İY performansı ve aralarındaki son 20 maç, sonra form, kadro, motivasyon; oran yalnız destek. "
          "İY gol VAR/YOK, KG VAR/YOK, MS gol Üst + Yüksek/Orta/Düşük güven; veri yetersizse 'pas'. Lig sınırı yoktur.\n"
          "Sadece bir pazar sorabilirsiniz (soru işareti şart değil): \"Atalanta Inter KG var mı\", \"Atalanta Inter MS\" (0.5-3.5 Üst; \"maç sonucu\" yazarsanız 1/X/2 de), "
          "\"Atalanta Inter İY 0,5 alt mı üst mü\", \"Atalanta Inter korner kaç\" (İY + MS toplam korner). Ekran görüntüsünün açıklamasına da yazabilirsiniz.\n"
          "3) /karne — SS tahminlerinin tuttu/tutmadı karnesi (lig bazında).\n" + NOT)

GORSEL_ISTEM = """Bu bir futbol maçının (canlı skor sitesi, iddaa/bahis uygulaması veya TV yayını) ekran görüntüsü. Görünen bilgileri OKU, tahmin etme.
Yalnızca şu JSON'u döndür (görünmeyen alan null):
{"ev": "ev sahibi takım", "dep": "deplasman takımı", "lig": "lig/ülke (görünüyorsa)", "dakika": sayı ya da null,
 "devre": "1Y" | "IY" (devre arası) | "2Y" | "MS" (bitti) | "baslamadi" | null,
 "skor_ev": sayı, "skor_dep": sayı, "iy_ev": sayı|null, "iy_dep": sayı|null,
 "istatistik": {"sut": [ev, dep], "isabetli_sut": [ev, dep], "korner": [ev, dep], "topa_sahip": [ev, dep], "tehlikeli_atak": [ev, dep], "atak": [ev, dep], "xg": [ev, dep], "kirmizi": [ev, dep]},
 "oranlar": [{"pazar": "ör. Alt/Üst 2.5 veya İY 0.5", "secenek": "Üst", "oran": 1.85}],
 "emin": "yuksek" | "orta" | "dusuk", "not": "kısa gözlem"}
istatistik içinde görünmeyen anahtarları hiç yazma. Sayıları rakamla yaz."""


def log(m):
    F.log(F.redact(m), LOGN)


# ------------------------------------------------------------------ görsel okuma
def _json_ayikla(t):
    t = re.sub(r"^```(?:json)?|```$", "", (t or "").strip(), flags=re.M).strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j < 0:
        raise ValueError("JSON yok")
    return json.loads(t[i:j + 1])


def gorsel_oku(img, mime, notu=""):
    prompt = GORSEL_ISTEM + (f"\n\nKullanıcı notu: {notu}" if notu else "")
    hatalar = []
    key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if key:
        for m in GEMINI_MODELLER:
            for deneme in range(2):
                try:
                    body = {"contents": [{"role": "user", "parts": [{"text": prompt}, {"inline_data": {"mime_type": mime, "data": base64.b64encode(img).decode()}}]}],
                            "generationConfig": {"temperature": 0, "maxOutputTokens": 4000, "responseMimeType": "application/json"}}
                    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", data=json.dumps(body).encode(),
                                                 headers={"Content-Type": "application/json", "x-goog-api-key": key}, method="POST")
                    r = json.loads(urllib.request.urlopen(req, timeout=90).read().decode())
                    txt = "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"] if not p.get("thought"))
                    d = _json_ayikla(txt); d["_model"] = "gemini:" + m
                    return d
                except Exception as e:
                    kod = getattr(e, "code", "")
                    hatalar.append(f"{m}:{type(e).__name__}{kod}")
                    if kod in (400, 403, 404):
                        break
                    time.sleep(2 * (deneme + 1))
    lk = (os.environ.get("LITELLM_MASTER_KEY") or "").strip()
    if lk:
        for m in ("uzun-belge", "gemini-pro"):
            try:
                body = {"model": m, "temperature": 0, "max_tokens": 3000,
                        "messages": [{"role": "user", "content": [{"type": "text", "text": prompt},
                                                                  {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(img).decode()}"}}]}]}
                req = urllib.request.Request(os.environ.get("LITELLM_URL", "http://127.0.0.1:4000").rstrip("/") + "/v1/chat/completions", data=json.dumps(body).encode(),
                                             headers={"Content-Type": "application/json", "Authorization": "Bearer " + lk}, method="POST")
                r = json.loads(urllib.request.urlopen(req, timeout=120).read().decode())
                d = _json_ayikla(r["choices"][0]["message"]["content"]); d["_model"] = "litellm:" + m
                return d
            except Exception as e:
                hatalar.append(f"litellm {m}:{type(e).__name__}")
    raise RuntimeError("görüntü okunamadı (" + F.redact("; ".join(hatalar[-4:])) + ")")


def _int(v):
    try:
        return int(float(str(v).replace(",", ".")))
    except Exception:
        return None


def _cift(v):
    if isinstance(v, (list, tuple)) and len(v) == 2:
        a, b = _int(str(v[0]).rstrip("%")), _int(str(v[1]).rstrip("%"))
        if a is not None and b is not None:
            return (a, b)
    return None


# ------------------------------------------------------------------ canlı/bugünkü maç arama
def bugunku_maclar():
    """Maçkolik günlük liste (başlamamış + canlı + biten)."""
    try:
        return C.http(C.MK_LIVE, ref="https://arsiv.mackolik.com/").get("m", [])
    except Exception:
        return []


GENEL = {"spor", "sport", "club", "real", "sporting", "athletic", "atletico", "deportivo", "olympique", "racing", "union", "dinamo", "dynamo"}


def mac_bul(ev, dep, metin=None):
    """-> (mackolik satırı, benzerlik) ya da (None, 0). ev/dep verilmezse metin içinde iki takım adını arar."""
    rows = bugunku_maclar()
    best, bs = None, 0.0
    tn = " " + C.nk(metin) + " " if metin else None
    for r in rows:
        try:
            if C.HARIC.search(r[2] + " " + r[4] + " " + f"{r[36][1]} {r[36][3]}"):
                continue
            if tn is not None:
                tt = set(tn.split())
                def kapsar(ad):
                    tk = [w for w in C.nk(ad).split() if len(w) >= 4 and w not in GENEL]
                    return sum(1 for w in tk if w in tt or any(x.startswith(w) for x in tt)) / len(tk) if tk else 0.0
                sh, sa = kapsar(r[2]), kapsar(r[4])
                if sh <= 0 or sa <= 0:
                    continue
                s = 0.75 + 0.25 * (sh + sa) / 2
            else:
                s = (C.benzer(ev, r[2]) + C.benzer(dep, r[4])) / 2
                s2 = (C.benzer(ev, r[4]) + C.benzer(dep, r[2])) / 2
                s = max(s, s2 - 0.05)
            if s > bs:
                best, bs = r, s
        except Exception:
            continue
    return (best, bs) if bs >= 0.72 else (None, bs)


def iddaa_canli_bul(hn, an):
    try:
        idd = C.http(C.ID_LIVE, ref="https://www.iddaa.com/").get("data") or {}
    except Exception:
        return None
    best, bs = None, 0
    for e in idd.get("events", []):
        if e.get("sid") != 1 or str(e["i"]) not in (idd.get("sc") or {}):
            continue
        s = min(C.benzer(hn, e["hn"]), C.benzer(an, e["an"]))
        if s > bs:
            best, bs = e, s
    if not best or bs < 0.6:
        return None
    sc = idd["sc"][str(best["i"])]
    return {"iid": best["i"], "ihn": best["hn"], "ian": best["an"], "d": best.get("d"), "dk": sc.get("min"),
            "per": {2: 1, 4: "IY", 3: 2}.get(sc.get("s")), "g": (sc["ht"].get("r", 0), sc["at"].get("r", 0)),
            "iy": (sc["ht"].get("ht", 0), sc["at"].get("ht", 0)), "korner": (sc["ht"].get("co", 0), sc["at"].get("co", 0)),
            "kirmizi": (sc["ht"].get("rc", 0), sc["at"].get("rc", 0))}


# ------------------------------------------------------------------ hesap
TABAN = {"isabet": 8.5, "sut": 24.0, "korner": 10.0, "tehlikeli": 95.0}
AGIRLIK = {"isabet": 0.45, "sut": 0.25, "korner": 0.15, "tehlikeli": 0.15}


def tempo(ist, dk):
    if not ist or not dk or dk < 5:
        return 1.0, None, []
    oran, w, ack = [], [], []
    for k, taban in TABAN.items():
        v = ist.get(k)
        if not v:
            continue
        top = v[0] + v[1]; bek = taban / 90 * dk; ek = taban / 90 * 10
        o = (top + ek) / (bek + ek)
        oran.append(o); w.append(AGIRLIK[k])
        ad = {"isabet": "isabetli şut", "sut": "şut", "korner": "korner", "tehlikeli": "tehlikeli atak"}[k]
        ack.append(f"{ad} {v[0]}-{v[1]} (beklenen ~{bek:.0f}; {'üstünde' if o > 1.1 else 'altında' if o < 0.9 else 'ortalama'})")
    if not oran:
        return 1.0, None, []
    idx = sum(a * b for a, b in zip(oran, w)) / sum(w)
    return max(0.7, min(1.4, 1 + 0.35 * (idx - 1))), idx, ack


def hesapla(m):
    """m: ev, dep, lig, per(1|'IY'|2|'NS'|'MS'), dk, g(tuple), iy(tuple|None), ist(dict), iid, kirmizi -> cevap metni + özet"""
    per, dk, g = m.get("per"), m.get("dk") or 0, m.get("g") or (0, 0)
    gtop = sum(g)
    pre = F.jload(C.PRE_P, {}) or {}
    pe = C.pre_bul(pre, m.get("ihn") or m["ev"], m.get("ian") or m["dep"], m.get("d")) if pre else None
    lam_pre, kay = None, []
    if pe:
        o = pe.get("o", {}); ad = []
        if o.get("ms25"):
            l_ = C.lam_coz(o["ms25"], 3)
            if l_: ad.append(l_)
        if o.get("iy05"):
            ad.append(-math.log(max(1e-6, 1 - o["iy05"])) / C.PAY1)
        if ad:
            lam_pre = sum(ad) / len(ad); kay.append("iddaa maç önü oranı")
    lam_live = None
    if m.get("iid") and per in (1, "IY", 2):
        cl = C.canli_oran(m["iid"])
        if cl:
            sec = min(cl, key=lambda x: abs(x[1] - 0.5))
            k = int(math.floor(sec[0])) + 1 - gtop
            if k > 0:
                lam_live = C.lam_coz(sec[1], k)
                if lam_live:
                    kay.append(f"iddaa canlı Alt/Üst {sec[0]} oranı")
    devre = 1 if per == 1 else ("IY" if per == "IY" else 2 if per == 2 else 0)
    if devre == 0:
        w1, w2 = C.PAY1, 1 - C.PAY1
    else:
        w1, w2 = C.paylar(dk, devre)
    carp, idx, ack = tempo(m.get("ist"), dk if devre in (1, 2) else 45 if devre == "IY" else 0)
    if lam_live is not None:
        carp = 1 + 0.5 * (carp - 1)
        lam_rem = lam_live
    else:
        lam_tot = lam_pre or C.LIG_ORT
        if lam_pre is None:
            kay.append("lig ortalaması (maç önü oranı bulunamadı)")
        if devre in ("IY", 2) and m.get("iy") == (0, 0):
            lam_tot *= 0.92
        lam_rem = lam_tot * (w1 + w2)
    lam_rem *= carp
    lam_1y = lam_rem * (w1 / (w1 + w2)) if (w1 + w2) > 0 else 0.0
    if m.get("ist"):
        kay.append("istatistik")
    oranli = lam_live is not None or lam_pre is not None
    satir = []
    baslik = f"⚽ {m['ev']} - {m['dep']}" + (f" ({m['lig']})" if m.get("lig") else "")
    durum = {1: f"dk {dk}", "IY": "devre arası", 2: f"dk {dk}", "NS": "başlamadı", "MS": "bitti"}.get(per, "")
    baslik += f" · {durum}" + (f" · {g[0]}-{g[1]}" if per not in ("NS",) else "")
    satir.append(baslik)

    def guv(p):
        guclu = p >= 0.62 or p <= 0.38
        return "Yüksek güven" if (oranli and guclu and (m.get("ist") or lam_live is not None)) else "Düşük güven"
    if per == "MS":
        satir.append("Maç bitmiş görünüyor; tahmin yapılmadı.")
        return "\n".join(satir), {"p": None}
    ozet = {}
    if devre in (0, 1):
        p = 1 - math.exp(-lam_1y)
        if gtop == 0:
            yon = "VAR (İY 0.5 ÜST)" if p >= 0.5 else "YOK (İY 0.5 ALT)"
            satir.append(f"İY gol: {yon} — %{max(p, 1 - p) * 100:.0f} · {guv(p)}")
        else:
            satir.append(f"İY 0.5 ÜST zaten gerçekleşti ({g[0]}-{g[1]}). İY'de bir gol daha: %{p * 100:.0f} · {guv(p)}")
        ozet["p_iy"] = round(p, 3)
    if devre in ("IY", 2):
        p2 = 1 - math.exp(-lam_rem)
        etiket = "2. yarıda gol" if devre == "IY" else "Kalan sürede gol"
        satir.append(f"{etiket}: {'VAR' if p2 >= 0.5 else 'YOK'} — %{max(p2, 1 - p2) * 100:.0f} · {guv(p2)}")
        ozet["p_kalan"] = round(p2, 3)
    ms = []
    for L in (0.5, 1.5, 2.5, 3.5):
        if L < gtop:
            continue
        k = int(math.floor(L)) + 1 - gtop
        ms.append(f"{L} Üst %{C.pois_ge(lam_rem, k) * 100:.0f}")
    if ms:
        satir.append("MS: " + " · ".join(ms))
    ger = []
    if ack:
        ger.append("; ".join(ack[:3]))
    if lam_live is not None and lam_pre:
        bek = lam_pre * (w1 + w2)
        r_ = lam_live / bek if bek else 1
        ger.append(f"canlı oran gol beklentisini maç önüne göre {'artırmış' if r_ > 1.05 else 'düşürmüş' if r_ < 0.95 else 'değiştirmemiş'}")
    if m.get("kirmizi") and sum(m["kirmizi"]):
        ger.append(f"kırmızı kart {m['kirmizi'][0]}-{m['kirmizi'][1]}")
    ger.append("kaynak: " + ", ".join(dict.fromkeys(kay)))
    satir.append("Gerekçe: " + "; ".join(ger) + ".")
    ozet.update(lam_rem=round(lam_rem, 3), oranli=oranli)
    return "\n".join(satir), ozet


def analiz_gorsel(img, mime, notu=""):
    d = gorsel_oku(img, mime, notu)
    ist_g = d.get("istatistik") or {}
    ist = {}
    for a, b in (("isabetli_sut", "isabet"), ("sut", "sut"), ("korner", "korner"), ("tehlikeli_atak", "tehlikeli")):
        v = _cift(ist_g.get(a))
        if v:
            ist[b] = v
    per = {"1Y": 1, "IY": "IY", "2Y": 2, "MS": "MS", "baslamadi": "NS"}.get(str(d.get("devre") or ""), None)
    dk = _int(d.get("dakika"))
    if per is None:
        per = "NS" if dk is None else (1 if dk <= 45 else 2)
    m = {"ev": (d.get("ev") or "?").strip(), "dep": (d.get("dep") or "?").strip(), "lig": d.get("lig"), "per": per, "dk": dk,
         "g": (_int(d.get("skor_ev")) or 0, _int(d.get("skor_dep")) or 0), "iy": None, "ist": ist or None,
         "kirmizi": _cift(ist_g.get("kirmizi"))}
    if _int(d.get("iy_ev")) is not None and _int(d.get("iy_dep")) is not None:
        m["iy"] = (_int(d["iy_ev"]), _int(d["iy_dep"]))
    elif per == "IY":
        m["iy"] = m["g"]
    kaynak = f"ekran görüntüsü ({d.get('_model')})"
    # canlı kaynakta bul (daha güvenilir dakika/skor/istatistik + canlı oran)
    r, s = mac_bul(m["ev"], m["dep"])
    if r:
        m["ev"], m["dep"] = r[2], r[4]
        m["lig"] = f"{r[36][1]} {r[36][3]}"
        if r[5] in (1, 2, 3):
            m["per"] = {1: 1, 2: "IY", 3: 2}[r[5]]
            m["dk"] = 45 if r[5] == 2 else (C.dk_coz(r[6]) or m["dk"])
            m["g"] = (int(r[12] or 0), int(r[13] or 0))
            if re.fullmatch(r"\d+-\d+", r[7] or ""):
                m["iy"] = tuple(int(x) for x in r[7].split("-"))
            elif r[5] == 2:
                m["iy"] = m["g"]
            st = C.mk_istatistik(r[0])
            if st:
                st2 = {k: v for k, v in st.items() if k in ("isabet", "sut", "korner")}
                if m.get("ist") and m["ist"].get("tehlikeli"):
                    st2["tehlikeli"] = m["ist"]["tehlikeli"]
                m["ist"] = st2 or m.get("ist")
        kaynak += " + Maçkolik canlı veri"
    if m["per"] in (1, "IY", 2):
        il = iddaa_canli_bul(m["ev"], m["dep"])
        if il:
            m.update(iid=il["iid"], ihn=il["ihn"], ian=il["ian"], d=il["d"], kirmizi=il["kirmizi"])
            if not (m.get("ist") or {}).get("korner"):
                m.setdefault("ist", {}) or None
                m["ist"] = dict(m.get("ist") or {}, korner=il["korner"])
            kaynak += " + iddaa canlı"
    metin, ozet = hesapla(m)
    emin = str(d.get("emin") or "").lower()
    if not r and emin == "dusuk":
        metin += "\nNot: görüntü net okunamadı; dakika/skoru metinle de yazabilirsiniz."
    return metin + f"\n({kaynak}. {NOT})", dict(ozet, ev=m["ev"], dep=m["dep"], dk=m["dk"], per=str(m["per"]))


def analiz_metin(metin):
    r, s = mac_bul(None, None, metin)
    if r:
        m = {"ev": r[2], "dep": r[4], "lig": f"{r[36][1]} {r[36][3]}", "per": {0: "NS", 1: 1, 2: "IY", 3: 2, 4: "MS"}.get(r[5], "NS"),
             "dk": 45 if r[5] == 2 else C.dk_coz(r[6]), "g": (int(r[12] or 0), int(r[13] or 0)), "iy": None, "ist": None}
        if re.fullmatch(r"\d+-\d+", r[7] or ""):
            m["iy"] = tuple(int(x) for x in r[7].split("-"))
        if r[5] in (1, 2, 3):
            st = C.mk_istatistik(r[0])
            if st:
                m["ist"] = {k: v for k, v in st.items() if k in ("isabet", "sut", "korner")}
            il = iddaa_canli_bul(m["ev"], m["dep"])
            if il:
                m.update(iid=il["iid"], ihn=il["ihn"], ian=il["ian"], d=il["d"], kirmizi=il["kirmizi"])
        else:
            C.mac_onu_guncelle()
        t, oz = hesapla(m)
        return t + f"\n(Kaynak: Maçkolik + iddaa verisi; saat {r[16]} TSİ. {NOT})", dict(oz, ev=m["ev"], dep=m["dep"])
    try:
        import free_llm
        sistem = ("Sen Türkçe konuşan kısa ve dürüst bir futbol istatistik asistanısın. Canlı veriye erişimin yok; uydurma skor, oran veya istatistik yazma. "
                  "Soru belirli bir maçla ilgiliyse kullanıcıdan maçın ekran görüntüsünü göndermesini ya da iki takımın adını tam yazmasını iste. "
                  "En fazla 5 cümle. Bahis tavsiyesi verme; olasılık dili kullan.")
        r_ = free_llm.chat(sistem, metin[:1500], max_tokens=400, temperature=0.3)
        if r_:
            return r_[0].strip() + f"\n(ücretsiz model; bugünkü maç listesinde bu iki takım bulunamadı. {NOT})", {"llm": r_[1]}
    except Exception as e:
        log("LLM hatası " + type(e).__name__)
    return ("Bugünkü maç listesinde bu maçı bulamadım. Maçın ekran görüntüsünü gönderin ya da iki takımın adını tam yazın "
            "(ör. \"Galatasaray Fenerbahçe\")."), {}


# ------------------------------------------------------------------ 25.11: soru tipi (pazar) tanıma
def _soru_norm(metin):
    t = F.fold(metin or "").lower().replace(",", ".")
    t = re.sub(r"[?!:;()\"'’]", " ", t)
    return " " + re.sub(r"\s+", " ", t).strip() + " "


_IY = re.compile(r"(?<![a-z0-9])(i\.?\s?y\.?|ilk ?yari|1\.? ?yari|devre)(?![a-z])")
_KG = re.compile(r"(?<![a-z])(kg|k\.g|karsilikli( gol)?|kars\.? gol|btts|iki takim da gol|iki takimda gol)(?![a-z])")
_MS = re.compile(r"(?<![a-z])(ms|m\.s|mac sonu|toplam gol|gol sayisi|alt ?/? ?ust|ust ?/? ?alt|[0-4]\.5 ?(ust|alt|u|a)|(ust|alt) ?[0-4]\.5|[1-4]\.5)(?![a-z0-9])")
_1X2 = re.compile(r"(?<![a-z0-9])(1x2|1 x 2|mac sonucu|kim kazanir|kazanan|taraf|galibiyet)(?![a-z])")
_KOR = re.compile(r"(?<![a-z])(korner|kornerler|corner|corners|kose vurusu?|kose)(?![a-z])")      # KA-21
_ALTUST = re.compile(r"(?<![a-z])(alt|ust|0\.5|gol var|gol olur|gol cikar|gol)(?![a-z])")


def soru_tipi(metin):
    """Metindeki soru pazarları -> {'iy','kg','ms','1x2'} alt kümesi ya da None (belirtilmemiş -> tam cevap).
    İY: 'İY 0,5 alt/üst', 'iy üst mü', 'ilk yarı gol olur mu', 'İ.Y 0.5 Ü'.  KG: 'KG var mı', 'karşılıklı gol'.
    MS: 'MS?', 'maç sonu 2,5 üst', '2.5 alt mı', 'alt/üst'.  1X2: 'maç sonucu', 'kim kazanır', '1x2'."""
    t = _soru_norm(metin)
    if not t.strip():
        return None
    if _KOR.search(t):                             # KA-21: 'Atalanta Inter korner kaç' -> yalnız korner (İY + MS toplam)
        return {"kor"}
    tip = set()
    iy = _IY.search(t)
    if iy and _ALTUST.search(t[iy.start():] + t[:iy.start()]):
        tip.add("iy")
    elif iy and not _KG.search(t) and not _MS.search(t):
        tip.add("iy")                              # 'İY?' tek başına
    if _KG.search(t):
        tip.add("kg")
    t_ms = _IY.sub(" ", t) if "iy" in tip else t   # 'İY 0,5 üst' MS sayılmasın
    if "iy" in tip:
        t_ms = re.sub(r"0\.5 ?(ust|alt|u|a)?", " ", t_ms)
    if _MS.search(t_ms):
        tip.add("ms")
    if _1X2.search(t):
        tip.add("1x2")
    return tip or None


def soru_temizle(metin):
    """Takım adı aramasından önce pazar sözcüklerini atar."""
    t = _soru_norm(metin)
    for rx in (_KOR, _IY, _KG, _MS, _1X2):
        t = rx.sub(" ", t)
    t = re.sub(r"(?<![a-z0-9])(kac|beklenti|beklentisi|toplam|[0-9]+\.5)(?![a-z0-9])", " ", t)
    t = re.sub(r"(?<![a-z])(var|yok|mi|mu|mı|olur|ne|maci|mac|ust|alt|gol|0\.5|[0-4]\.5|soru)(?![a-z])", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------------ SS-25.11: SS kuyruğu (ayrı 'Futbol SS Analiz Botu' işçisi işler)
SS_KUYRUK = os.path.join(C.STATE_D, "ss_kuyruk")
SS_NABIZ = os.path.join(C.STATE_D, "futbol_ss_nabiz.txt")
SS_AKTIF = os.environ.get("FUTBOL_SS_KUYRUK", "1").strip() != "0"     # 0 = eski davranış (analizi dinleyici yapar)


def ss_kuyruga(is_):
    """Fotoğraf / maç sorusu işini kuyruğa yazar (atomik). İşçi 3 dk'dır nabız vermiyorsa görevini başlatmayı dener."""
    os.makedirs(SS_KUYRUK, exist_ok=True)
    ad = f"{time.time():.3f}_{is_.get('chat')}_{is_.get('mid')}.json"
    tmp = os.path.join(SS_KUYRUK, ad + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(is_, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(SS_KUYRUK, ad))
    try:
        if not os.path.exists(SS_NABIZ) or time.time() - os.path.getmtime(SS_NABIZ) > 180:
            import subprocess
            subprocess.run(["schtasks", "/run", "/tn", "Futbol SS Analiz Botu"], capture_output=True, timeout=20)
            log("SS işçisi nabız vermiyordu; görev başlatıldı")
    except Exception:
        pass
    return ad


# ------------------------------------------------------------------ Telegram
class Bot:
    def __init__(self, token, dry=False):
        self.tok, self.dry, self.me, self.yetkili = token, dry, {}, (0, set())

    def api(self, method, timeout=30, **p):
        """Telegram API çağrısı. Ağ hataları / 429 (retry_after) / 5xx yeniden denenir; sendMessage sohbet başına hız sınırına uyar."""
        if self.dry:
            return {"ok": True, "result": {}}
        import futbol_hedef as H
        body = urllib.parse.urlencode({k: v for k, v in p.items() if v is not None}).encode()
        gonderim = method in ("sendMessage", "sendPhoto", "sendDocument")
        return H.tg_istek(f"https://api.telegram.org/bot{self.tok}/{method}", body, timeout=timeout,
                          chat=p.get("chat_id"), hiz=gonderim, log=log)

    def indir(self, file_id):
        import futbol_hedef as H
        r = self.api("getFile", file_id=file_id)
        for i in range(2):                     # getFile geçici ağ hatasıyla başarısızsa (api kendi denemelerini yaptıktan sonra) iki kez daha
            if r.get("ok") or r.get("error_code"):
                break
            time.sleep(H.TG_AG_BEKLE[i]); r = self.api("getFile", file_id=file_id)
        if not r.get("ok"):
            raise RuntimeError("dosya alınamadı" + (f" ({r.get('_istisna')})" if r.get("_istisna") else ""))
        yol = r["result"]["file_path"]
        veri = H.tg_indir(f"https://api.telegram.org/file/bot{self.tok}/{yol}", timeout=60, log=log)   # ağ hatasında yeniden dener
        low = yol.lower()
        return veri, "image/png" if low.endswith(".png") else "image/webp" if low.endswith(".webp") else "image/jpeg"

    def gonder(self, chat, metin, reply_to=None, thread=None):
        if self.dry:
            print(f"----- DRY-RUN (chat {chat}{', konu ' + str(thread) if thread else ''}) -----\n{metin}\n-----", flush=True); return None
        r = self.api("sendMessage", chat_id=chat, text=metin[:4000], disable_web_page_preview="true", message_thread_id=thread,
                     reply_to_message_id=reply_to, allow_sending_without_reply="true")
        if not r.get("ok"):
            log(f"gönderim hatası {r.get('error_code')} {str(r.get('description') or '')[:80]} (sohbet {chat})")
            return None
        return r["result"].get("message_id")

    def yetkili_ids(self):
        ts, ids = self.yetkili
        if time.time() - ts > 600:
            ids = set()
            r = self.api("getChatAdministrators", chat_id=KANAL) if KANAL is not None else None
            for a in (r.get("result", []) if r and r.get("ok") else []):
                if not a["user"].get("is_bot"):
                    ids.add(a["user"]["id"])
            try:
                for s in open(IZIN, encoding="utf-8"):
                    s = s.split("#")[0].strip()
                    if re.fullmatch(r"-?\d+", s):
                        ids.add(int(s))
            except Exception:
                pass
            self.yetkili = (time.time(), ids)
        return ids

    def yonetici_mi(self, chat, msg):
        """Forum grubunda mesajı yazan kurucu/yönetici mi? Anonim yönetici (sender_chat == grubun kendisi) yöneticidir; diğerleri için
        getChatMember (status creator/administrator), sonuç YONETICI_TTL sn önbellekte; API hatasında yönetici sayılmaz (30 sn sonra yeniden sorulur)."""
        if (msg.get("sender_chat") or {}).get("id") == chat:
            return True
        fr = msg.get("from") or {}
        uid = fr.get("id")
        if uid is None or fr.get("is_bot"):
            return False
        onb = self.__dict__.setdefault("yon_onb", {})
        v = onb.get((chat, uid))
        if v and time.time() < v[0]:
            return v[1]
        r = self.api("getChatMember", chat_id=chat, user_id=uid)
        if r.get("ok"):
            ok = (r.get("result") or {}).get("status") in ("creator", "administrator")
            onb[(chat, uid)] = (time.time() + YONETICI_TTL, ok)
            return ok
        onb[(chat, uid)] = (time.time() + 30, False)
        return False

    def hedef_ogren(self, upd):
        """Bot bir hedef sohbete eklenince/yönetici yapılınca ya da oradan mesaj gelince: kimliği başlığa göre kaydeder,
        yönetici yetkisi varsa açıklamaya yasal uyarıyı yazar ve en üste sabitler (bir kez)."""
        mcm = upd.get("my_chat_member")
        ch = (mcm or upd.get("message") or upd.get("channel_post") or {}).get("chat") or {}
        if not ch or ch.get("type") == "private":
            return
        H.gorulen(ch, log=log)
        mg = upd.get("message") or {}
        if mg.get("migrate_to_chat_id"):                    # grup süpergruba (Konular açılınca) dönüştü: yeni kimlik gelecek
            return
        if H.forum_aday(ch):                                # tek forum grubu akışı
            if not (mcm and (mcm.get("new_chat_member") or {}).get("status") != "administrator") and not self.dry:
                H.forum_kur(self.tok, ch["id"], log=log)
            return
        ad = H.kayit(ch)
        if not ad:
            return
        if mcm and (mcm.get("new_chat_member") or {}).get("status") != "administrator":
            return
        if not self.dry and H.uyari_kur(self.tok, ad, ch["id"], log=log):
            log(f"hedef hazır: {ad} (sohbet {ch['id']}); yasal uyarı sabit")

    def isle(self, upd):
        kanal_mi = "channel_post" in upd
        msg = upd.get("channel_post") or upd.get("message")
        if not msg:
            return
        ch = msg["chat"]; chat = ch["id"]; mid = msg.get("message_id")
        uid = (msg.get("from") or {}).get("id")
        anonim = (not kanal_mi) and ch.get("type") in ("group", "supergroup") and (msg.get("sender_chat") or {}).get("id") == chat   # grup adına yazan anonim yönetici
        if (msg.get("from") or {}).get("is_bot") and not anonim:
            return
        metin = (msg.get("text") or msg.get("caption") or "").strip()
        kmd = (re.match(r"^/(\w+)", metin).group(1).lower() if re.match(r"^/(\w+)", metin) else "")
        foto = None
        for kaynak in (msg, msg.get("reply_to_message") or {}):
            if kaynak.get("photo"):
                foto = kaynak["photo"][-1]["file_id"]; break
            d = kaynak.get("document")
            if d and str(d.get("mime_type", "")).startswith("image/"):
                foto = d["file_id"]; break
        fk = H.forum()
        konu_k, yonetici, thread = None, False, None
        if fk and str(chat) == str(fk["chat"]) and not kanal_mi:     # forum grubu: üyeye yalnız "Üye SS ve Sohbet" konusunda cevap; kurucu/yöneticiye her konuda
            thread = msg.get("message_thread_id")
            konu_k = H.konu_anahtari(thread, chat)
            if konu_k != "UYE":
                yonetici = self.yonetici_mi(chat, msg)
                if not yonetici:
                    return
        sessiz = False
        uye = str(chat) == str(H.chat("UYE")) and H.ayarli_mi("UYE")     # "Üye SS ve Canlı Maç" grubu: herkes yazar/SS gönderir, bot orada cevaplar
        if uye and not kanal_mi:
            if ch.get("type") not in ("group", "supergroup"):
                return
            normal = kmd in ("soru", "analiz", "yardim", "start", "karne") or "?" in metin or (len(metin) <= 200 and soru_tipi(metin))
            # yönetici pazar konusuna (İ.Y 0.5, MS, KG...) kısa bir maç adı yazarsa da analiz edilir; maç bulunamazsa sessiz kalınır
            yon_metin = yonetici and konu_k in H.PAZAR_KONULARI and 3 <= len(metin) <= 80 and not metin.startswith("/")
            if not foto and not (normal or yon_metin):
                return
            sessiz = bool(yon_metin and not normal and not foto)
        elif kanal_mi:
            if chat != KANAL:
                return
            if not foto and not (kmd in ("soru", "analiz", "yardim", "start", "karne") or "?" in metin or (len(metin) <= 200 and soru_tipi(metin))):
                return
        elif ch.get("type") == "private":
            if uid not in self.yetkili_ids():
                log(f"yetkisiz özel sohbet: kullanıcı {uid}")
                self.gonder(chat, f"{AD}\nBu bot yalnızca yetkili kullanıcılara cevap verir. Telegram kimliğiniz: {uid}\n"
                                  "Erişim için bu kimliği kanal yöneticisine iletin.", mid)
                return
        else:   # grup
            if chat not in self.yetkili_ids():
                return
            menti = bool(self.me.get("username")) and ("@" + self.me["username"].lower()) in metin.lower()
            yanit_bota = (msg.get("reply_to_message") or {}).get("from", {}).get("id") == self.me.get("id")
            if not (menti or yanit_bota or kmd in ("soru", "analiz", "karne")):
                return
        if kmd in ("start", "yardim", "help") and not foto:
            self.gonder(chat, YARDIM, mid); return
        st = F.jload(STATE, {}) or {}; gun = f"{F.now():%Y-%m-%d}"
        if st.get("gun") != gun:
            st["gun"], st["sayi"] = gun, 0
        if st.get("sayi", 0) >= GUNLUK_LIMIT:
            self.gonder(chat, f"{AD}\nBugünkü ücretsiz analiz sınırına ({GUNLUK_LIMIT}) ulaşıldı.", mid); return
        st["sayi"] = st.get("sayi", 0) + 1; F.jsave(STATE, dict(F.jload(STATE, {}) or {}, gun=gun, sayi=st["sayi"]))
        if not kanal_mi:
            self.api("sendChatAction", chat_id=chat, action="typing")
        metin_k = re.sub(r"^/\w+(@\w+)?", "", re.sub(r"@\w+bot\b", "", metin, flags=re.I)).strip()
        mg = msg.get("media_group_id")          # SS-05.12: albüm (toplu fotoğraf) -> başlık tüm fotoğraflara uygulanır
        if mg:
            gn = self.__dict__.setdefault("grup_not", {})
            if metin_k:
                gn[(chat, mg)] = metin_k
            elif foto:
                metin_k = gn.get((chat, mg), "")
            while len(gn) > 100:
                gn.pop(next(iter(gn)))
        if SS_AKTIF and (foto or kmd == "karne" or metin_k):
            is_ = {"tur": "foto", "file_id": foto, "notu": metin_k} if foto else ({"tur": "karne"} if kmd == "karne" else {"tur": "metin", "metin": metin_k})
            is_.update(ts=time.time(), chat=chat, mid=mid, user=uid, kanal=kanal_mi, grup=mg)
            if thread is not None:                  # forum grubu: konu anahtarı + yönetici bilgisi + cevabın gideceği konu (eski işlerde bu alanlar yoktur = tam analiz)
                is_.update(konu=konu_k, yonetici=yonetici, thread=thread)
            if sessiz:
                is_["sessiz"] = True
            if self.dry:
                print("----- DRY-RUN SS KUYRUĞU -----\n" + json.dumps(is_, ensure_ascii=False) + "\n-----", flush=True); return
            ss_kuyruga(is_)
            log(f"SS kuyruğuna iş: {is_['tur']} (sohbet {chat})")
            return
        try:
            if foto:
                img, mime = self.indir(foto)
                cevap, ozet = analiz_gorsel(img, mime, metin_k)
            elif metin_k:
                cevap, ozet = analiz_metin(metin_k)
            else:
                cevap, ozet = YARDIM, {}
        except Exception as e:
            log("analiz hatası " + type(e).__name__ + " " + F.redact(str(e))[:150])
            cevap, ozet = f"{AD}\nAnaliz yapılamadı ({type(e).__name__}). Görüntüde skor ve dakika net görünüyorsa tekrar deneyin.", {}
        self.gonder(chat, cevap, mid)
        try:
            with open(GECMIS, "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": F.now().isoformat(timespec="seconds"), "chat": chat, "user": uid, "foto": bool(foto), "ozet": ozet}, ensure_ascii=False) + "\n")
        except Exception:
            pass


def kilit():
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", KILIT_PORT))
    except OSError:
        return None
    return s


def main(argv):
    if "--test-foto" in argv:
        yol = argv[argv.index("--test-foto") + 1]
        notu = argv[argv.index("--not") + 1] if "--not" in argv else ""
        img = open(yol, "rb").read()
        print(analiz_gorsel(img, "image/png" if yol.lower().endswith(".png") else "image/jpeg", notu)[0]); return 0
    if "--test-metin" in argv:
        print(analiz_metin(argv[argv.index("--test-metin") + 1])[0]); return 0
    tok = (os.environ.get("FUTBOL_TELEGRAM_BOT_TOKEN") or "").strip()
    if not tok:
        log("FUTBOL_TELEGRAM_BOT_TOKEN yok; çıkılıyor"); return 2
    k = kilit()
    if k is None:
        return 5
    b = Bot(tok)
    me = b.api("getMe")
    if not me.get("ok"):
        log(f"getMe başarısız ({me.get('error_code')})"); return 3
    b.me = me["result"]
    log(f"dinleyici başladı: @{b.me.get('username')}")
    st = F.jload(STATE, {}) or {}
    offset = st.get("offset")
    hata = 0
    son_temiz = 0; son_aday = 0
    while True:
        if time.time() - son_temiz > 3600:        # saatte bir: süresi dolan bot mesajlarını sil (GUNLUK 24 saat, diğer konular 72 saat; üye konusu ve sabit uyarı hariç)
            son_temiz = time.time()
            try:
                H.temizle(b.tok, log=log)
            except Exception as e:
                log("temizlik hatası " + type(e).__name__)
        if time.time() - son_aday > 60:            # Konular/yetki sonradan açılırsa forum kurulumunu yeniden dene
            son_aday = time.time()
            try:
                ad_ = (H._yukle() or {}).get("aday")
                if ad_ and not b.dry:
                    H.forum_kur(b.tok, ad_, log=log)
            except Exception as e:
                log("forum hatası " + type(e).__name__)
        body = {"timeout": 50, "allowed_updates": json.dumps(["message", "channel_post", "my_chat_member"])}
        if offset:
            body["offset"] = offset
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{b.tok}/getUpdates", data=urllib.parse.urlencode(body).encode())
            r = json.loads(urllib.request.urlopen(req, timeout=70).read().decode())
        except urllib.error.HTTPError as e:
            log(f"getUpdates HTTP {e.code}")
            time.sleep(60 if e.code == 409 else 300 if e.code in (401, 404) else 15); continue
        except Exception as e:
            hata += 1
            if hata in (1, 5, 20):
                log("getUpdates ağ hatası " + type(e).__name__)
            time.sleep(min(60, 5 * hata)); continue
        hata = 0
        for u in r.get("result", []):
            offset = u["update_id"] + 1
            try:
                b.hedef_ogren(u)
            except Exception as e:
                log("hedef hatası " + type(e).__name__ + " " + F.redact(str(e))[:120])
            m = u.get("message") or u.get("channel_post") or {}
            if time.time() - m.get("date", 0) > 1200:      # kapalıyken gelen eski mesajlara cevap verme
                continue
            try:
                b.isle(u)
            except Exception as e:
                log("isle hatası " + type(e).__name__ + " " + str(e)[:150])
        if r.get("result"):
            st = F.jload(STATE, {}) or {}; st["offset"] = offset; F.jsave(STATE, st)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
