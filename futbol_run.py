"""Futbol İY analiz botu - komut satırı.
Kullanım:  futbol_run.py ucl [--tarih YYYY-MM-DD]   (UEFA Şampiyonlar Ligi günü analizi; maç yoksa sessizce çıkar)
           futbol_run.py ornek   (TEK örnek gönderim: hafta sonu raporu + en yakın ŞL günü; = herhangi bir komut + --send-sample)
           futbol_run.py rapor [--tarih 2026-11-20] [--top 10] [--llm 0|1] [--dry-run] [--no-telegram]
           futbol_run.py sonuc [--tur hafta|ucl|auto] [--yeniden] [--dry-run]   (biten maçların tahminlerini gerçek skorlarla karşılaştırır: tuttu/tutmadı + istatistik -> kanal)
           futbol_run.py gunluk10 [--tarih YYYY-MM-DD] [--yeniden] [--dry-run]   (her gün: o gün 24:00 TSİ'ye kadar başlamamış maçlardan Pzt–Per en çok 20, Cum–Paz en çok 30 tavsiye: İY 0,5 ÜST/ALT + İY/MS + son 20 maç)
           futbol_run.py deneme --tarih <geçmiş Cuma>   (geçmiş hafta sonuyla sonuç kontrolü denemesi; kanala gitmez)
           futbol_run.py veri            (yalnızca önbellek/geçmiş güncelle)
           futbol_run.py derin [--lig KOR2,GER3] [--max 2500] [--sure 1500]   (eksik geçmiş için FotMob, kademeli)
           futbol_run.py kapsam          (lig bazında kaynak/sezon kapsamı)
Ajan zinciri: 1 Fikstür -> 2 İstatistik -> 3 Tavsiye (İY 0,5 üst) -> 4 İY/MS Sonuç Analizi.
Telegram: FUTBOL_TELEGRAM_BOT_TOKEN ve FUTBOL_TELEGRAM_CHAT_ID ortam değişkenleri tanımlıysa gönderir. --dry-run: yalnızca ekrana yazar, göndermez. --no-telegram: göndermez.
"""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from datetime import date, timedelta
import futbol_lib as F
import futbol_sonuc as S
import futbol_kadro as KD
import futbol_kal as KL
import futbol_korner as KR      # KA-21: korner beklentisi

AYLAR = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def arg(n, default=None):
    return sys.argv[sys.argv.index(n) + 1] if n in sys.argv and sys.argv.index(n) + 1 < len(sys.argv) else default


def pct(x):
    return "%" + str(int(round(x * 100)))


def n2(x):
    return f"{x:.2f}".replace(".", ",")


KAL_NOT = ("Olasılık kalibrasyonu: model olasılığı geriye dönük testteki (12.496 maç) gerçekleşme oranlarına göre küçük bir eşlemeyle düzeltilir (ham model p_model, kalibre p); "
           "güven etiketi kalibre olasılığın gücü ve veri miktarına göre verilir: Yüksek = en güçlü ~%25 dilim ve yeterli veri, Orta = orta dilim, Düşük = zayıf sinyal ya da az veri. "
           "Tablo ve ayrıntı: pazartesi sonuç raporunun sonu, rapor\\kalibrasyon.md.")


def pct1(x):
    """%75 veya %67,5 (ondalık yalnızca gerekiyorsa)."""
    v = round(x * 100, 1)
    return "%" + (str(int(v)) if v == int(v) else str(v).replace(".", ","))


def s20_takim(t):
    """Tek takım: '%75 (15/20)'; eksik veri açıkça yazılır."""
    if not t or t.get("p") is None:
        return "veri yok" if not t or not t.get("n") else f"İY skoru yok ({t['n']} maç)"
    s = f"{pct1(t['p'])} ({t['o05']}/{t['m']})"
    nt = []
    if t["n"] < F.S20_N:
        nt.append(f"yalnızca {t['n']} maç bulundu")
    if t["m"] < t["n"]:
        nt.append(f"{t['n'] - t['m']} maçta İY skoru yok")
    return s + (" [" + "; ".join(nt) + "]" if nt else "")


def s20_satir(r):
    """'Son 20 maç İY 0,5 Üst: Ev %75 (15/20), Dep %60 (12/20), Ort. %67,5'"""
    s = r.get("s20")
    if not s:
        return "Son 20 maç İY 0,5 Üst: veri yok"
    ort = pct1(s["ort"]) if s.get("ort") is not None else "veri yok"
    return f"Son 20 maç İY 0,5 Üst: Ev {s20_takim(s['ev'])}, Dep {s20_takim(s['dep'])}, Ort. {ort}"


def s20_gol(r):
    """Son 20 maç İY gol ortalaması (atılan/yenilen): Ev a/b, Dep c/d."""
    s = r.get("s20")
    def f(t):
        return "veri yok" if not t or t.get("gf1") is None else f"{n2(t['gf1'])}/{n2(t['ga1'])}"
    return f"Ev {f(s['ev'])}, Dep {f(s['dep'])}" if s else "Ev veri yok, Dep veri yok"


def tr_date(iso):
    d = F.parse_d(iso)
    return f"{d.day} {AYLAR[d.month]} {d.year}"


def gun_etiket(iso):
    d = F.parse_d(iso)
    return f"{F.GUN_AD.get(d.weekday(), '')} {d.day:02d}.{d.month:02d}.{d.year}"


# ----------------------------------------------------------------------------- ajanlar
def ajan1_fikstur(days, names):
    t = time.time()
    espn_keys = [k for k, v in F.REF_SRC.items() if v == 'espn' and F.REGK[k]['espn'] and F.REGK[k]['grup'] != 'ucl']
    fx, err = F.fixtures(days, espn_keys)
    ns = [m for m in fx if m["durum"] in ("NS", "")]
    F.log(f"[Ajan 1 Fikstür] {len(fx)} maç bulundu ({len(ns)} başlamamış), {len(set(m['lig'] for m in fx))} lig, {time.time() - t:.0f} sn" + (f"; alınamayan gün: {err}" if err else ""))
    return fx, err


def ajan2_istatistik(hist, fx):
    t = time.time()
    idx = F.team_index(hist)
    pri = F.lig_priors(hist)
    F.log(f"[Ajan 2 İstatistik] {len(idx)} takım kaydı, {sum(len(v) for v in hist.values())} lig maçı, {len(pri)} lig ortalaması, {time.time() - t:.0f} sn")
    return idx, pri


def ajan3_tavsiye(idx, pri, fx, top, kadro=True):
    t = time.time()
    res = []
    for m in fx:
        if m["durum"] not in ("NS", ""):
            continue
        res.append(F.analyze_match(idx, pri, m))
    ok = [r for r in res if not r.get("yetersiz")]
    ok.sort(key=lambda r: (-r["p"], -min(r["n_ev"], r["n_dep"])))
    if kadro:           # kadro/sakatlık: her günün ilk 20'si ve istenen ülkelerin ilk 10'u (listelere girebilecek maçlar) için; sonra yeniden sırala
        gor, havuz = set(), []
        pd0 = defaultdict(list)
        for r in ok:
            pd0[r["tarih"]].append(r)
        for lst0 in pd0.values():
            for r in lst0[:20] + [x for x in lst0 if F.REGK[x["lig"]]["grup"] == "istenen"][:10]:
                if id(r) not in gor:
                    gor.add(id(r)); havuz.append(r)
        KD.kadro_ekle(havuz)
        ok.sort(key=lambda r: (-r["p"], -min(r["n_ev"], r["n_dep"])))
    per_day = defaultdict(list)
    for r in ok:
        per_day[r["tarih"]].append(r)
    F.log(f"[Ajan 3 Tavsiye] {len(res)} maç analiz, {len(ok)} sıralanabilir, {len(res) - len(ok)} veri yetersiz, {time.time() - t:.0f} sn")
    return res, per_day


def ajan4_sonuc(res):
    """İY ve MS sonuçlarını ayrı ayrı sınıflar (yalnızca yarı sonu ve maç sonu sonuçları)."""
    out = {"iy": defaultdict(lambda: defaultdict(list)), "ms": defaultdict(lambda: defaultdict(list)), "combo": defaultdict(list)}
    for r in res:
        if not r.get("iy") or not r.get("ms") or min(r["n_ev"], r["n_dep"]) < F.MIN_N:
            continue
        for kind in ("iy", "ms"):
            for sym in "1X2":
                out[kind][r["tarih"]][sym].append((r[kind][sym], r))
        out["combo"][r["tarih"]].append((r["combo"][0][1], r))
    for kind in ("iy", "ms"):
        for d in out[kind]:
            for sym in out[kind][d]:
                out[kind][d][sym].sort(key=lambda x: -x[0])
    for d in out["combo"]:
        out["combo"][d].sort(key=lambda x: -x[0])
    F.log("[Ajan 4 İY/MS Sonuç] İY ve MS dağılımları ayrı ayrı hazırlandı")
    return out


# ----------------------------------------------------------------------------- metin üretimi
def mac_adi(r):
    return f"{r['ev']} - {r['dep']}"


def tablo_tavsiye(rows):
    L = ["| # | Saat | Lig | Maç | İY 0,5 Üst olasılığı | Ev sahibi (evde) | Deplasman (deplasmanda) | Son 20 maç İY 0,5 Üst: Ev / Dep / Ort. | Son 20 maç İY gol ort. (atılan/yenilen) | Beklenen İY gol (ev+dep) | Güven | Kadro (rapor saatinde) | Korner (İY / MS toplam) |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        L.append(f"| {i} | {r['saat']} | {F.REGK[r['lig']]['ulke']} {F.REGK[r['lig']]['ad']} | {mac_adi(r)} | {pct(r['p'])} | "
                 f"{r['ev_o05']}/{r['n_ev']} ({pct(r['ev_o05'] / r['n_ev'])}) | {r['dep_o05']}/{r['n_dep']} ({pct(r['dep_o05'] / r['n_dep'])}) | "
                 f"{s20_satir(r).replace('Son 20 maç İY 0,5 Üst: ', '')} | {s20_gol(r)} | "
                 f"{n2(r['lam_ev'])}+{n2(r['lam_dep'])} | {r['guven']} | {(KD.kadro_metin(r) or '-').replace('|', '/')} | {KR.kisa(r.get('korner'))} |")
    return "\n".join(L)


KOR_NOT = ("Korner (KA-21): football-data.co.uk lig CSV'lerindeki maç korner sayıları (HC/AC); ev sahibinin evdeki ve deplasman takımının deplasmandaki son 5 sezonu "
           "(kazandığı/verdiği ayrı, sezon ağırlığı 1,0→0,3, son 6 maç ×2, lig ortalamasına çekilmiş) + aralarındaki maçlar (≥3 maçta %25). "
           "İY korner hiçbir ücretsiz kaynakta yok: MS beklentisinin %45'i alınır (varsayım, 'İY tahmini'). Olasılıklar negatif binom; öneri ≥ %60. "
           "Bu CSV'lerin olmadığı liglerde (Ukrayna, Brezilya, Arjantin, Polonya, İsviçre, Norveç, Avustralya, ŞL vb.) 'korner verisi yetersiz' yazılır.")
SYM_AD = {"1": "İY 1 (ev sahibi önde)", "X": "İY X (berabere)", "2": "İY 2 (deplasman önde)"}
MS_AD = {"1": "MS 1 (ev sahibi)", "X": "MS X (beraberlik)", "2": "MS 2 (deplasman)"}
CB_AD = lambda c: f"{c.split('/')[0]}/{c.split('/')[1]}"


def a4_kadro(a4, days, top=4):
    """İY/MS bloklarında görünen maçlar için de kadro bilgisini ekler (çoğu zaten İY 0,5 listesi havuzunda; kalanlar için çağrı yapılır)."""
    gor, rows = set(), []
    for kind in ("ms",):              # KA-21 (t205u): İY sonucu ve İY/MS iptal; yalnız MS 1/X/2
        for d in days:
            for sym in "1X2":
                for p, r in a4[kind].get(d, {}).get(sym, [])[:top]:
                    if id(r) not in gor:
                        gor.add(id(r)); rows.append(r)
    KD.kadro_ekle(rows, "Kadro MS")


def blok_sonuc(a4, days, top=4):
    L = []
    for kind, ad in (("ms", MS_AD),):     # KA-21 (t205u): İY sonucu (1/X/2) ve İY/MS kombinasyonu kaldırıldı
        L.append("### Maç sonu sonucu (MS 1/X/2)")
        for d in days:
            if d not in a4[kind]:
                continue
            L.append(f"**{gun_etiket(d)}**")
            for sym in "1X2":
                lst = a4[kind][d][sym][:top]
                if not lst:
                    continue
                L.append(f"- {ad[sym]}: " + "; ".join(f"{mac_adi(r)} {pct(p)}{KD.kadro_kisa(r)}" for p, r in lst))
        L.append("")
    return "\n".join(L).rstrip()


def tablo_takim(idx, ulke, takim):
    """Takım için sezon bazlı ham (ağırlıksız) istatistik satırları."""
    recs = idx.get((ulke, takim), [])
    by = defaultdict(list)
    for r in recs:
        by[r["sez"]].append(r)
    rows = []
    for s in sorted(by, reverse=True)[:F.NSEAS + 1]:
        cal = by[s][0]["cal"]
        for scope, flt in (("tümü", None), ("evde", "H"), ("deplasmanda", "A")):
            rr = [r for r in by[s] if not flt or r["v"] == flt]
            if not rr:
                continue
            ht = [r for r in rr if r["gf1"] is not None]
            o = sum(1 for r in ht if r["gf1"] + r["ga1"] >= 1)
            rows.append(dict(sezon=F.season_lbl(s, cal), kapsam=scope, ms=len(rr), iy=len(ht), iy05=o,
                             iy_at=(sum(r["gf1"] for r in ht) / len(ht)) if ht else None, iy_ye=(sum(r["ga1"] for r in ht) / len(ht)) if ht else None,
                             ms_at=sum(r["gf"] for r in rr) / len(rr), ms_ye=sum(r["ga"] for r in rr) / len(rr),
                             g=sum(1 for r in rr if r["gf"] > r["ga"]), b=sum(1 for r in rr if r["gf"] == r["ga"]), m=sum(1 for r in rr if r["gf"] < r["ga"])))
    return rows


def md_takim(idx, ulke, takim):
    rows = tablo_takim(idx, ulke, takim)
    by = defaultdict(dict)
    for x in rows:
        by[x["sezon"]][x["kapsam"]] = x
    L = [f"*{takim}*"]

    def oran(x):
        return f"{x['iy05']}/{x['iy']} ({pct(x['iy05'] / x['iy'])})" if x and x["iy"] else "—"
    tot = defaultdict(lambda: [0, 0])      # kapsam -> [iy05, iy]
    ms = [0, 0, 0, 0]
    for sez, d in by.items():
        t = d.get("tümü")
        if not t:
            continue
        ev, dp = d.get("evde"), d.get("deplasmanda")
        gol = f"{n2(t['iy_at'])}-{n2(t['iy_ye'])}" if t["iy"] else "—"
        L.append(f"- {sez}: {t['ms']} maç | İY0,5Ü {oran(t)}; evde {oran(ev)}; deplasmanda {oran(dp)} | İY gol {gol}")
        for kap, x in (("tümü", t), ("evde", ev), ("dep", dp)):
            if x:
                tot[kap][0] += x["iy05"]; tot[kap][1] += x["iy"]
        ms[0] += t["ms"]; ms[1] += t["g"]; ms[2] += t["b"]; ms[3] += t["m"]
    if len(by) > 1 and tot["tümü"][1]:
        f = lambda k: f"{tot[k][0]}/{tot[k][1]} ({pct(tot[k][0] / tot[k][1])})" if tot[k][1] else "—"
        L.append(f"- Toplam ({len(by)} sezon): {ms[0]} maç | İY0,5Ü {f('tümü')}; evde {f('evde')}; deplasmanda {f('dep')} | MS G-B-M {ms[1]}-{ms[2]}-{ms[3]}")
    return "\n".join(L)


def lig_durumu(fx, hist, names, days):
    cnt = defaultdict(int)
    for m in fx:
        cnt[m["lig"]] += 1
    today = F.now().date()
    var, yok = [], []
    for r in F.REG:
        k = r["key"]
        if r["grup"] == "ucl":
            continue
        last = max((x[0] for x in hist.get(k, [])), default=None)
        if cnt.get(k):
            var.append((r, cnt[k], last))
        else:
            if not names.get(k):
                dur = "fikstür kaynağında (Livescore/ESPN) bu lig için kayıt yok veya kaynak erişilemedi"
            elif last and (today - F.parse_d(last)).days > 28:
                dur = f"sezon dışı/ara görünüyor (son maç {tr_date(last)})"
            else:
                dur = f"bu Cuma-Pazar maç yok (son maç {tr_date(last) if last else 'bilinmiyor'}; milli ara/yeniden planlama olabilir)"
            yok.append((r, dur))
    return var, yok, cnt


def veri_kapsami(rep, hist):
    """Lig başına: sezon -> kaynak (maç/HT'li). Dönüş: satırlar."""
    rows = []
    for r in F.REG:
        k = r["key"]
        v = rep.get(k, {})
        if not v:
            rows.append((r, "—"))
            continue
        parts = [f"{s}: {src} {n}/{h}" for s, (src, n, h) in v.items()]
        rows.append((r, "; ".join(parts)))
    return rows


# ----------------------------------------------------------------------------- LLM yorumu
SYS_TAVSIYE = ("Sen futbol istatistiği yazan bir Türkçe yorumcusun. VERİ'deki her tablo bir günün İY 0,5 Üst (ilk yarıda en az 1 gol) listesidir. "
               "'Ev sahibi (evde)' sütunu: o takımın evdeki maçlarının kaçında ilk yarıda gol oldu (örn. 39/43 = %91). 'Deplasman (deplasmanda)' aynı şekilde deplasman maçları içindir. "
               "Kurallar: Yalnızca VERİ'deki rakamları aynen kullan; yeni rakam üretme, hesaplama, yuvarlama yapma. Kesinlik, garanti, 'kesin', 'banko' yasak; "
               "'geçmiş istatistiğe göre daha olası' dilini kullan; bahis yönlendirmesi yapma. "
               "Biçim: Cuma:, Cumartesi:, Pazar: başlıklı üç satır; her satır tek cümle ve o günün en yüksek olasılıklı 1-2 maçını olasılıkla anar. "
               "Son satır 'Not:' ile başlasın ve düşük güvenli maç olabileceğini söylesin. Emoji yok.")
SYS_SONUC = ("Sen futbol istatistiği yazan bir Türkçe yorumcusun. Konu yalnızca maç sonu (MS) sonuç dağılımları (1=ev sahibi, X=beraberlik, 2=deplasman); ilk yarı sonucu ve gol altı/üstü yazma. "
             "Yalnızca VERİ'deki rakamları aynen kullan; yeni rakam üretme. Kesinlik/garanti dili ve bahis yönlendirmesi yasak. "
             "Biçim: 'MS:' ile başlayan en fazla iki cümle; VERİ'deki bir iki maçı olasılıkla anar. "
             "Son satır 'Not:' ile başlasın. Emoji yok.")


def llm_yorum(system, facts, enable=True):
    if not enable:
        return None
    try:
        import free_llm as FL
    except Exception:
        return None
    r = FL.chat(system, "VERİ:\n" + facts, max_tokens=600, facts=facts, log=lambda m: F.log(m), must_contain="Not:", deadline=float(os.environ.get("FREE_LLM_DEADLINE", "110")))
    if r:
        F.log(f"yorum: {r[1]}")
        return r[0].strip()
    F.log("yorum: ücretsiz modeller yanıt vermedi (yorumsuz devam)")
    return None


# ----------------------------------------------------------------------------- telegram (varsayılan AÇIK: FUTBOL ANALİZ kanalı)
TG_CHAT_DEFAULT = ""  # yalnızca FUTBOL_TELEGRAM_CHAT_ID ortam değişkeni kullanılır
TG_LIMIT = 3900
SAMPLE = False   # 'ornek' / --send-sample: örnek rapor etiketi + gönderim


def tg_parcala(text, limit=TG_LIMIT):
    """Metni satır sınırlarından <limit karakterlik parçalara böler."""
    out, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:                      # tek satır çok uzunsa zorla kes
            if cur:
                out.append(cur); cur = ""
            out.append(line[:limit]); line = line[limit:]
        if len(cur) + len(line) + 1 > limit and cur:
            out.append(cur); cur = line
        else:
            cur = line if not cur else cur + "\n" + line
    if cur.strip():
        out.append(cur)
    return out


def tg_send(parts, dry, hedef="GUNLUK"):
    """parts: mesaj metinleri listesi (her biri ayrıca <4000 karaktere bölünür). dry=True ise yalnızca ekrana yazar.
    hedef: futbol_hedef adı (varsayılan GUNLUK = Günlük Belirlenen Maçlar; SS = SS Alınacak Maçlar)."""
    import futbol_hedef as H
    chat = H.chat(hedef) or TG_CHAT_DEFAULT
    msgs = []
    for p in parts:
        msgs += tg_parcala(p)
    if dry:
        print(f"----- TELEGRAM KURU ÇALIŞMA (kanal {chat}; {len(msgs)} mesaj; GÖNDERİLMEDİ) -----", flush=True)
        for i, m in enumerate(msgs, 1):
            print(f"[mesaj {i}/{len(msgs)}, {len(m)} karakter]\n{m}\n", flush=True)
        print("-----", flush=True)
        return True
    tok = os.environ.get("FUTBOL_TELEGRAM_BOT_TOKEN", "").strip()
    if not tok or not chat:
        F.log("FUTBOL_TELEGRAM_BOT_TOKEN veya FUTBOL_TELEGRAM_CHAT_ID yok; Telegram'a gönderilmedi (rapor dosyası yazıldı)")
        return False
    ok = True
    for i, m in enumerate(msgs, 1):
        body = urllib.parse.urlencode(H.ekle_konu({"chat_id": chat, "text": m, "disable_web_page_preview": "true"}, hedef, chat)).encode()
        r = H.tg_istek(f"https://api.telegram.org/bot{tok}/sendMessage", body, timeout=30, chat=chat, hiz=True, log=F.log)
        sent = bool(r.get("ok"))
        if sent:
            H.mesaj_kaydet(hedef, chat, r["result"].get("message_id"))
        elif r.get("error_code"):
            F.log(f"telegram hatası {r.get('error_code')}: {F.redact(str(r.get('description') or ''))[:120]}")
        else:
            F.log("telegram hatası: " + F.redact(str(r.get("description") or ""))[:150])
        ok = ok and sent
    F.log(f"Telegram: {len(msgs)} mesaj {'gönderildi' if ok else 'gönderilirken hata oluştu'} (kanal {chat}, hedef {hedef}"
          + (f", konu {H.konu(hedef, chat)}" if H.konu(hedef, chat) else "") + ")")
    return ok


def tg_modu():
    dry = ("--dry-run" in sys.argv) or ("--telegram-dry" in sys.argv)
    off = ("--no-telegram" in sys.argv) or (os.environ.get("FUTBOL_TELEGRAM", "1") == "0" and not SAMPLE)
    return dry, off


def _tg_satir(i, r):
    L = F.REGK[r["lig"]]
    xg_s = (r.get("xg") or {}).get("satir")
    return (f"{i}) {r['saat']} {mac_adi(r)}\n    {L['ulke']} {L['ad']} · İY 0,5 Üst {pct(r['p'])} · "
            f"ev {r['ev_o05']}/{r['n_ev']}, dep {r['dep_o05']}/{r['n_dep']} · güven {r['guven']}\n"
            f"    {s20_satir(r)} · İY gol ort. (at/ye) {s20_gol(r)}" + (f"\n    {KD.kadro_metin(r)}" if r.get("kadro") is not None else "")
            + f"\n    {KR.satir(r.get('korner'))}" + (f"\n    {xg_s}" if xg_s else ""))


def telegram_mesajlari(per_day, days, top, kapsam_satiri, com=None, com2=None, a4=None):
    ornek = "🧪 ÖRNEK RAPOR (kurulum denemesi)\n" if SAMPLE else ""
    parts = [f"{ornek}⚽ Futbol İY analizi — {tr_date(days[0])} – {tr_date(days[2])} (Cuma–Pazar, TSİ)\n{kapsam_satiri}\n\n{F.NOT}"]
    for d in days:
        lst = per_day.get(d, [])
        if not lst:
            parts.append(f"📅 {gun_etiket(d)}\nBu gün için sıralanabilir maç yok.")
            continue
        L = [f"📅 {gun_etiket(d)} — İY 0,5 Üst istatistik sıralaması", "", f"Genel ilk {min(top, len(lst))}:"]
        L += [_tg_satir(i, r) for i, r in enumerate(lst[:top], 1)]
        ist5 = [x for x in lst if F.REGK[x["lig"]]["grup"] == "istenen"][:5]
        if ist5:
            L += ["", "İstenen ülkelerden ilk 5 (Fransa, Belçika, İspanya, Japonya, Kore, Almanya, Ukrayna, Brezilya, Arjantin):"]
            L += [_tg_satir(i, r) for i, r in enumerate(ist5, 1)]
        parts.append("\n".join(L))
    if com:
        parts.append("💬 Yorum (ücretsiz model)\n" + com)
    if a4 is not None:
        parts.append("📊 MS sonuç analizi (1/X/2; her günün en olası ilk 3 maçı)\n" + blok_sonuc(a4, days, top=3).replace("### ", "").replace("**", ""))
    if com2:
        parts.append("💬 MS sonuç yorumu (ücretsiz model)\n" + com2)
    parts.append("Yüzdeler lig ortalamasına çekilmiş ve geriye dönük testle kalibre edilmiş istatistiksel olasılıktır; güven: Yüksek = güçlü sinyal + yeterli veri, Orta, Düşük = zayıf sinyal ya da az veri. " + KD.NOT_KADRO + " Ayrıntı ve tüm maçlar: PC'deki rapor dosyası. " + F.NOT)
    return parts


# ----------------------------------------------------------------------------- rapor
def cmd_rapor():
    t0 = time.time()
    top = int(arg("--top", "10"))
    use_llm = arg("--llm", "1") != "0"
    ref = None
    if arg("--tarih"):
        ref = F.parse_d(arg("--tarih"))
    days = F.hafta_sonu(ref=ref)
    dl = [d.isoformat() for d in days]
    F.log(f"hedef hafta sonu (TSİ): {', '.join(dl)}")
    # veri güncelle
    n, fails = F.ls_crawl()
    hist, names, rep = F.build_history()
    fx, err = ajan1_fikstur(days, names)
    if not fx and err:
        _sifir_mac_bildir("futbol_run rapor", err)
    idx, pri = ajan2_istatistik(hist, fx)
    res, per_day = ajan3_tavsiye(idx, pri, fx, top, kadro=(arg("--kadro", "1") != "0"))
    a4 = ajan4_sonuc(res)
    try:
        F.log(f"[Korner] {KR.ekle([r for r in res if not r.get('yetersiz')])} maçta korner beklentisi hesaplandı")
    except Exception as e:
        F.log(f"[Korner] hesaplanamadı: {type(e).__name__}: {e}")
    try:
        import futbol_fotmob as FM
        _xg_hedef = [r for d in dl for r in (per_day.get(d, [])[:top] + [x for x in per_day.get(d, []) if F.REGK[x["lig"]]["grup"] == "istenen"][:5])]
        F.log(f"[xG] {FM.xg_ekle(_xg_hedef)}/{len(_xg_hedef)} maçta FotMob xG özeti alındı")
    except Exception as e:
        F.log(f"[xG] alınamadı: {type(e).__name__}: {e}")
    if arg("--kadro", "1") != "0":
        try:
            a4_kadro(a4, dl, 4)
        except Exception as e:
            F.log(f"kadro (İY/MS): {type(e).__name__}: {e}")
    bid = None
    try:
        bid = S.kaydet("hafta", dl, res, per_day, a4, top, 5, 3, gonderildi=(not tg_modu()[0] and not tg_modu()[1]))      # tahminleri kalıcı sakla (maç sonu kontrolü için)
    except Exception as e:
        F.log(f"[Sonuç takibi] tahminler kaydedilemedi: {type(e).__name__}: {e}")
    var, yok, cnt = lig_durumu(fx, hist, names, days)

    # ---- markdown
    gen = F.now()
    M = [f"# Futbol İY analizi — {tr_date(dl[0])} – {tr_date(dl[2])} (Cuma–Pazar, TSİ)", "",
         f"Hazırlanma: {gen:%d.%m.%Y %H:%M} TSİ. Ajan zinciri: Fikstür → İstatistik → İY 0,5 Üst tavsiye → MS sonuç analizi + korner. {F.NOT}", ""]
    nns = [m for m in fx if m["durum"] in ("NS", "")]
    M.append("## 1) Kapsam")
    M.append(f"- Cuma–Pazar toplam **{len(fx)}** maç ({len(nns)} tanesi başlamamış), **{len(var)}** ligde. Analiz edilen: {len(res)}; sıralanabilen: {sum(len(v) for v in per_day.values())}; veri yetersiz: {len(res) - sum(len(v) for v in per_day.values())}.")
    if err:
        M.append(f"- Uyarı: bu günlerin fikstürü alınamadı: {', '.join(err)}")
    uc = defaultdict(int)
    for r_, c, last in var:
        uc[r_["ulke"]] += c
    M.append("- Ülke bazında maç sayısı: " + "; ".join(f"{u} {c}" for u, c in sorted(uc.items(), key=lambda x: -x[1])))
    ist = [(r_, c) for r_, c, last in var if r_["grup"] == "istenen"]
    M.append("- İstenen ülkelerde maçı olan ligler: " + "; ".join(f"{r_['ulke']} {r_['ad']} ({c})" for r_, c in ist))
    ist_yok = [f"{r_['ulke']} {r_['ad']}: {d}" for r_, d in yok if r_["grup"] == "istenen" and not r_["ek"]]
    if ist_yok:
        M.append("- İstenen ligler, maç yok: " + "; ".join(ist_yok))
    sez_disi = [f"{r_['ulke']} {r_['ad']}" for r_, d in yok if "sezon dışı" in d and r_["grup"] != "istenen"]
    kayitsiz = [f"{r_['ulke']} {r_['ad']}" for r_, d in yok if "kayıt bulunamadı" in d]
    if sez_disi:
        M.append("- Diğer sezon dışı/ara ligler: " + ", ".join(sez_disi))
    if kayitsiz:
        M.append("- Veri kaynağında kaydı olmayan ligler: " + ", ".join(kayitsiz))
    M.append("")
    M.append(f"## 2) İY 0,5 Üst önerileri (her gün ilk {top})")
    M.append("_Formül: ham = ½·(iki takımın İY0,5Ü oranı ortalaması) + ½·(Poisson: 1−e^−(λev+λdep)); oranlar güncel sezon + önceki 5 sezon (ağırlık 1,0/0,85/0,70/0,55/0,45/0,35) ve lig ortalamasına çekilmiş (k=20). "
             f"Sonuç olasılık = lig ortalaması + 0,7·(ham − lig ortalaması) (geriye dönük testle kalibre). Ev sahibi evde ve deplasman takımı deplasmanda en az {F.MIN_N} HT'li maça sahip olmalı. Takım farkı küçüktür: olasılıklar lig ortalamasına yakın çıkar, sıralama göreceli bilgidir._")
    facts_t = []
    for d in dl:
        lst = per_day.get(d, [])
        M.append(f"\n### {gun_etiket(d)}")
        if not lst:
            M.append("Bu gün için sıralanabilir maç yok.")
            continue
        tb = tablo_tavsiye(lst[:top])
        M.append("**Genel ilk %d**\n" % min(top, len(lst)) + tb)
        facts_t.append(f"{gun_etiket(d)} genel:\n" + tb)
        ist5 = [x for x in lst if F.REGK[x["lig"]]["grup"] == "istenen"][:5]
        if ist5:
            tb2 = tablo_tavsiye(ist5)
            M.append("\n**İstenen ülkelerden ilk 5** (Fransa, Belçika, İspanya, Japonya, Güney Kore, Almanya, Ukrayna, Brezilya, Arjantin)\n" + tb2)
            facts_t.append(f"{gun_etiket(d)} istenen ülkeler:\n" + tb2)
    yet = [r for r in res if r.get("yetersiz")]
    if yet:
        M.append(f"\n_Veri yetersiz olduğu için sıralanmayan maç: {len(yet)} (ayrıntı: detay dosyası)._")
    com = llm_yorum(SYS_TAVSIYE, "\n\n".join(facts_t), use_llm and bool(facts_t))
    if com:
        M.append("\n**Yorum (ücretsiz model):** " + com)
    M.append("")
    M.append("## 3) MS sonuç analizi (1/X/2)")
    M.append("_Her takımın ev/deplasman MS sonuç oranları lig ortalamasına çekilip birleştirilir; gol çizgisi yok. İY sonucu ve İY/MS tahmini 25.11.2026'dan itibaren verilmiyor._\n")
    sb = blok_sonuc(a4, dl)
    M.append(sb)
    com2 = llm_yorum(SYS_SONUC, sb, use_llm and bool(a4["combo"]))
    if com2:
        M.append("\n**Yorum (ücretsiz model):** " + com2)
    M.append("")
    M.append("## 4) İstatistik özeti (her günün ilk 2 önerisindeki takımlar; ayrıntı için detay dosyası ve araç)")
    seen = set()
    for d in dl:
        for r in per_day.get(d, [])[:2]:
            for t, kind in ((r["ev"], "ev"), (r["dep"], "dep")):
                key = (F.REGK[r["lig"]]["ulke"], t)
                if key in seen:
                    continue
                seen.add(key)
                M.append(md_takim(idx, key[0], t))
    M.append("")
    M.append("## 5) Yöntem ve sınırlar")
    M.append("- Tüm rakamlar kodla hesaplanır; model yalnızca kısa yorum yazar ve yorumdaki her rakam verideki rakamlarla doğrulanır.")
    M.append("- Veri: football-data.co.uk (büyük Avrupa ligleri), ESPN (gol dakikalarından HT türetilir, toplam skorla tutmayan maçlar HT'siz sayılır), Livescore (fikstür + son ~1 yıl). 'derin' komutu eksik sezonları FotMob'tan tamamlar.")
    M.append("- Beş tamamlanmış sezondan az geçmişi olan ligler (ör. Kore, Ukrayna, 3. Lig, Challenger Pro, Primera RFEF) için örneklem küçüktür; 'Güven: Düşük' etiketine bakın.")
    M.append("- Geriye dönük test (kurulumda, Mart–Mayıs 2026, 3.999 maç, her maç yalnızca öncesindeki 5 sezonluk veriyle): sıralamada en üst %10 diliminde gerçekleşen İY 0,5 Üst oranı %75, en alt %10 diliminde %63 (genel ortalama %70,5). Takım farkı küçüktür; İY/MS sınıf isabeti yalnızca %42/%46 (her zaman 'ev sahibi' demek MS'de %44).")
    M.append("- Son 20 maç (yeni): her takımın maçtan önce oynadığı son 20 maç (lig + ulusal kupa + Avrupa kupaları; Livescore gün listesi önbelleği, ~13 ay geriye; dostluk, kadın ve genç/yedek maçları sayılmaz). İY 0,5 Üst = ilk yarı toplam gol ≥ 1. Yüzde = İY skoru bilinen maçlar içinde; 20'den az maç bulunursa satırda yazılır, veri yoksa 'veri yok'. Ortalama = iki takımın yüzdesinin aritmetik ortalaması. Tavsiye olasılığına %10 ağırlıkla (lige çekilmiş) katılır; %90 5 sezonluk model değişmeden kalır.")
    M.append("- " + KAL_NOT)
    M.append("- " + KD.NOT_KADRO + " Kadro bilgisi tablodaki 'Kadro' sütununda ve Telegram'da maçın altında; her günün ilk 20 maçı ile istenen ülkelerin ilk 10 maçı ve MS listelerindeki maçlar için sorgulanır, diğerleri için sorgulanmaz. Veri yoksa 'kadro verisi yok' yazılır.")
    M.append("- " + KOR_NOT)
    M.append("- Terfi eden takımın alt ligdeki maçları da sayılır; hava ve motivasyon hesaba katılmaz.")
    M.append("- Geçmiş istatistik geleceği garanti etmez; bu rapor bahis tavsiyesi değildir.")
    ana = "\n".join(M)

    # ---- detay
    D = [f"# Detay — tüm maçlar ({tr_date(dl[0])} – {tr_date(dl[2])})", ""]
    for d in dl:
        D.append(f"## {gun_etiket(d)}")
        for r in sorted([x for x in res if x["tarih"] == d], key=lambda x: (x["lig"], x["saat"])):
            if r.get("yetersiz"):
                D.append(f"- {r['saat']} {F.REGK[r['lig']]['ulke']} {F.REGK[r['lig']]['ad']} | {mac_adi(r)} | sıralanmadı: {r.get('neden', 'veri yetersiz')}")
                continue
            iy = r["iy"]; ms = r["ms"]
            D.append(f"- {r['saat']} {F.REGK[r['lig']]['ulke']} {F.REGK[r['lig']]['ad']} | {mac_adi(r)} | İY0,5Ü {pct(r['p'])} (oran {pct(r['p_oran'])}, Poisson {pct(r['p_poisson'])}; lig ort. {pct(r['lig_o05'])}); "
                     f"{s20_satir(r)}; son 20 İY gol ort. (at/ye) {s20_gol(r)}; 5 sezon modeli {pct(r['p_5sez'])}, son 20 ağırlığı {pct(r.get('s20_agirlik') or 0)}; "
                     f"MS 1/X/2 {pct(ms['1'])}/{pct(ms['X'])}/{pct(ms['2'])}; {KR.satir(r.get('korner'))}; güven {r['guven']}" + (f"; ham model {pct(r['p_model'])}" if r.get("p_model") is not None else "") + (f"; {KD.kadro_metin(r)}" if r.get("kadro") is not None else ""))
        D.append("")
    detay = "\n".join(D)

    os.makedirs(F.RAPOR, exist_ok=True)
    stamp = gen.date().isoformat()
    p_main = os.path.join(F.RAPOR, f"{stamp}.md")
    open(p_main, "w", encoding="utf-8").write(ana)
    open(os.path.join(F.RAPOR, f"{stamp}_detay.md"), "w", encoding="utf-8").write(detay)
    open(os.path.join(F.RAPOR, "latest.md"), "w", encoding="utf-8").write(ana)
    open(os.path.join(F.RAPOR, "latest_detay.md"), "w", encoding="utf-8").write(detay)
    # makine okunur
    teams = {}
    cutoff = (gen.date() - timedelta(days=45)).isoformat()
    for (u, t), recs in idx.items():
        if max(r["d"] for r in recs) >= cutoff:
            teams[f"{u}|{t}"] = tablo_takim(idx, u, t)
    js = dict(olusturma=gen.isoformat(), gunler=dl, maclar=[{k: v for k, v in r.items()} for r in res], takimlar=teams,
              kapsam=dict(var=[(r["key"], c) for r, c, l in var], yok=[(r["key"], d) for r, d in yok]),
              rapor_dosyasi=p_main, hatalar=err)
    F.jsave(os.path.join(F.RAPOR, "latest.json"), js)
    F.log(f"rapor yazıldı: {p_main} ({len(ana)} karakter), detay ve latest.* ; toplam {time.time() - t0:.0f} sn")
    # telegram (varsayılan AÇIK; --dry-run / --telegram-dry yalnızca ekrana yazar; --no-telegram veya FUTBOL_TELEGRAM=0 kapatır)
    dry, off = tg_modu()
    if dry or not off:
        kap = (f"{len(fx)} maç, {len(var)} lig; analiz edilen {len(res)}, sıralanabilen {sum(len(v) for v in per_day.values())}, veri yetersiz "
               f"{len(res) - sum(len(v) for v in per_day.values())}." + (f" Fikstürü alınamayan gün: {', '.join(err)}." if err else ""))
        _hs_kw = dict(dry=dry, kaynak="hafta sonu raporu", donem=f"{tr_date(dl[0])} – {tr_date(dl[-1])} (TSİ)", etiket="Hafta sonu")
        try:
            _hs = rapor_pazar_maclari(per_day, dl, top, 5, a4, 3)
        except Exception as e:
            _hs = None; F.log(f"[Hafta sonu] pazar konusu maçları hazırlanamadı: {type(e).__name__}: {e}")
        if _hs is not None:
            iy05_once_gonder(lambda **kw: pazar_konularina_gonder(_hs, dl[0], dl[-1], **_hs_kw, **kw))   # İ.Y 0.5 ilk
        gitti = tg_send(telegram_mesajlari(per_day, dl, top, kap, com, com2, a4), dry=dry)
        if (gitti or dry) and _hs is not None:   # pazar konuları: raporun listelediği maçlardan yalnızca o pazarda tahmini olanlar
            try:
                pazar_konularina_gonder(_hs, dl[0], dl[-1], haric=("IY05",), **_hs_kw)
            except Exception as e:
                F.log(f"[Hafta sonu] pazar konularına gönderilemedi: {type(e).__name__}: {e}")
        if gitti and not dry and bid:
            S.isaretle(bid)        # liste kanala gitti -> maç sonu kontrolüne dahil
    else:
        F.log("Telegram: KAPALI (--no-telegram veya FUTBOL_TELEGRAM=0)")
    return 0


# ----------------------------------------------------------------------------- UEFA Şampiyonlar Ligi (haftanın her günü)
SYS_UCL = ("Sen futbol istatistiği yazan bir Türkçe yorumcusun. VERİ, bir günün UEFA Şampiyonlar Ligi maçları için İY 0,5 Üst (ilk yarıda en az 1 gol) sıralamasıdır. "
           "'Ev sahibi (evde)' sütunu o takımın ŞL'deki evdeki maçlarının kaçında ilk yarıda gol olduğunu gösterir (son 5 sezon). "
           "Kurallar: Yalnızca VERİ'deki rakamları aynen kullan; yeni rakam üretme. Kesinlik, garanti, 'banko' yasak; 'geçmiş istatistiğe göre daha olası' dilini kullan; bahis yönlendirmesi yok. "
           "Biçim: en fazla iki cümle; en yüksek olasılıklı 1-2 maçı olasılıkla anar. Son satır 'Not:' ile başlasın ve örneklemin küçük olabileceğini söylesin. Emoji yok.")


def ucl_gunu_bul(bas, gun=10):
    """bas tarihinden itibaren ilk UCL maçı olan TSİ gününü döndürür (yoksa None)."""
    for i in range(gun + 1):
        d = bas + timedelta(days=i)
        for dd in (d - timedelta(days=1), d, d + timedelta(days=1)):
            for e in F.espn_day("uefa.champions", dd):
                t = F.datetime.fromisoformat(e["utc"].replace("Z", "+00:00")).astimezone(F.TZ)
                if t.date() == d:
                    return d
    return None


def cmd_ucl(hedef=None):
    t0 = time.time()
    top = int(arg("--top", "20"))
    use_llm = arg("--llm", "1") != "0"
    d = hedef or (F.parse_d(arg("--tarih")) if arg("--tarih") else F.now().date())
    iso = d.isoformat()
    F.log(f"[UCL] hedef gün (TSİ): {iso}")
    fx, err = F.fixtures([d], ["UCL"])
    fx = [m for m in fx if m["lig"] == "UCL"]
    if not fx and err:
        _sifir_mac_bildir("futbol_run ucl", err)
    if not fx:
        F.log(f"[UCL] {iso} günü UEFA Şampiyonlar Ligi maçı yok; rapor üretilmedi, mesaj gönderilmedi." + (" (fikstür kaynağına ulaşılamadı olabilir)" if err else ""))
        return 0
    try:
        F.ls_crawl(days_back=30)       # son 20 maç için Livescore önbelleğini güncelle (artımlı, birkaç gün)
    except Exception as e:
        F.log(f"[UCL] livescore önbelleği güncellenemedi ({type(e).__name__}); son 20 maç eldeki veriyle hesaplanacak")
    hist, names, rep = F.build_history(only={"UCL"})
    idx, pri = ajan2_istatistik(hist, fx)
    res, per_day = ajan3_tavsiye(idx, pri, fx, top, kadro=(arg("--kadro", "1") != "0"))
    a4 = ajan4_sonuc(res)
    try:
        KR.ekle([r for r in res if not r.get("yetersiz")])
    except Exception as e:
        F.log(f"[Korner] hesaplanamadı: {type(e).__name__}: {e}")
    try:
        import futbol_fotmob as FM
        _ucl_xg = per_day.get(iso, [])[:top]
        F.log(f"[UCL xG] {FM.xg_ekle(_ucl_xg)}/{len(_ucl_xg)} maçta FotMob xG özeti alındı")
    except Exception as e:
        F.log(f"[UCL xG] alınamadı: {type(e).__name__}: {e}")
    if arg("--kadro", "1") != "0":
        try:
            a4_kadro(a4, [iso], 6)
        except Exception as e:
            F.log(f"kadro (İY/MS): {type(e).__name__}: {e}")
    ucl_bid = None
    try:
        ucl_bid = S.kaydet("ucl", [iso], res, per_day, a4, top, None, 6, gonderildi=(not tg_modu()[0] and not tg_modu()[1]))  # tahminleri kalıcı sakla (ertesi sabah sonuç kontrolü)
    except Exception as e:
        F.log(f"[Sonuç takibi] ŞL tahminleri kaydedilemedi: {type(e).__name__}: {e}")
    lst = per_day.get(iso, [])
    gen = F.now()
    ucl_rep = rep.get("UCL", {})
    M = [f"# UEFA Şampiyonlar Ligi İY analizi — {gun_etiket(iso)} (TSİ)", "",
         f"Hazırlanma: {gen:%d.%m.%Y %H:%M} TSİ. Ajan zinciri: Fikstür → İstatistik → İY 0,5 Üst → MS sonuç analizi + korner. {F.NOT}", "",
         "## 1) Kapsam",
         f"- Bugün **{len(fx)}** ŞL maçı; sıralanabilen: {len(lst)}; veri yetersiz: {len(res) - len(lst)}.",
         "- Geçmiş (yalnızca Şampiyonlar Ligi maçları, kaynak ESPN; ev/deplasman ayrı): " + (", ".join(f"{s}: {n} maç/{h} HT'li" for s, (src, n, h) in ucl_rep.items()) or "veri yok"),
         "- Not: Şampiyonlar Ligi'nde takım başına örneklem küçüktür (sezonda ~4-9 maç); olasılıklar ŞL ortalamasına güçlü biçimde çekilir.", ""]
    M.append("## 2) İY 0,5 Üst sıralaması")
    if lst:
        tb = tablo_tavsiye(lst[:top])
        M.append(tb)
        com = llm_yorum(SYS_UCL, tb, use_llm)
        if com:
            M.append("\n**Yorum (ücretsiz model):** " + com)
    else:
        com = None
        M.append("Sıralanabilir maç yok (yeterli ŞL geçmişi olmayan takımlar).")
    yet = [r for r in res if r.get("yetersiz")]
    for r in yet:
        M.append(f"- Sıralanmadı: {r['saat']} {mac_adi(r)}: {r.get('neden', 'veri yetersiz')}")
    M.append("")
    M.append("## 3) MS sonuç analizi (1/X/2)")
    sb = blok_sonuc(a4, [iso], top=6)
    M.append(sb)
    com2 = llm_yorum(SYS_SONUC, sb, use_llm and bool(a4["combo"]))
    if com2:
        M.append("\n**Yorum (ücretsiz model):** " + com2)
    M.append("")
    M.append("## 4) İstatistik özeti (ŞL, takım başına sezon sezon)")
    seen = set()
    for r in lst:
        for tm in (r["ev"], r["dep"]):
            if tm not in seen:
                seen.add(tm); M.append(md_takim(idx, "UEFA", tm))
    M.append("")
    M.append("## 5) Yöntem ve sınırlar")
    M.append("- Formül hafta sonu raporuyla aynı (ham = ½·oran ortalaması + ½·Poisson; ŞL ortalamasına çekme k=20; kalibrasyon 0,7), yalnızca ŞL maçlarıyla ve güncel + önceki 5 sezonla hesaplanır. " + KAL_NOT)
    M.append("- " + KD.NOT_KADRO)
    M.append(f"- Ev sahibi evinde ve deplasman takımı deplasmanda en az {F.MIN_N} HT'li ŞL maçına sahip olmalı; aksi halde 'veri yetersiz'. Tek maçlık finaller/tarafsız saha ayrımı yapılmaz.")
    M.append("- HT bilgisi ESPN gol dakikalarından türetilir (45+ dakikalar ilk yarı sayılır); toplam skorla tutmayan maç HT'siz sayılır.")
    M.append("- Geçmiş istatistik geleceği garanti etmez; bu rapor bahis tavsiyesi değildir.")
    ana = "\n".join(M)
    os.makedirs(F.RAPOR, exist_ok=True)
    pth = os.path.join(F.RAPOR, f"ucl_{iso}.md")
    open(pth, "w", encoding="utf-8").write(ana)
    open(os.path.join(F.RAPOR, "ucl_latest.md"), "w", encoding="utf-8").write(ana)
    F.jsave(os.path.join(F.RAPOR, "ucl_latest.json"), dict(olusturma=gen.isoformat(), gun=iso, maclar=res, rapor_dosyasi=pth))
    F.log(f"[UCL] rapor yazıldı: {pth} ({len(ana)} karakter), toplam {time.time() - t0:.0f} sn")
    dry, off = tg_modu()
    if dry or not off:
        ornek = "🧪 ÖRNEK RAPOR (kurulum denemesi)\n" if SAMPLE else ""
        parts = [f"{ornek}🏆 UEFA Şampiyonlar Ligi — İY analizi — {gun_etiket(iso)} (TSİ)\n{len(fx)} maç; sıralanabilen {len(lst)}, veri yetersiz {len(res) - len(lst)}.\n\n{F.NOT}"]
        if lst:
            parts.append("İY 0,5 Üst istatistik sıralaması (son 5 sezon, yalnızca ŞL maçları):\n" + "\n".join(_tg_satir(i, r) for i, r in enumerate(lst[:top], 1)))
        if yet:
            parts.append("Sıralanamayanlar (ŞL geçmişi yetersiz): " + "; ".join(f"{mac_adi(r)}" for r in yet))
        if com:
            parts.append("💬 Yorum (ücretsiz model)\n" + com)
        parts.append("📊 MS sonuç analizi\n" + sb.replace("### ", "").replace("**", ""))
        if com2:
            parts.append("💬 MS yorumu (ücretsiz model)\n" + com2)
        parts.append("Düşük örneklem uyarısı: ŞL'de takım başına maç sayısı azdır. Güven etiketi kalibre olasılığın gücüne ve veri miktarına göre verilir. " + KD.NOT_KADRO + " " + F.NOT)
        _ucl_kw = dict(dry=dry, kaynak="Şampiyonlar Ligi raporu", donem=f"{gun_etiket(iso)} (TSİ)", etiket="UCL")
        try:
            _ucl = rapor_pazar_maclari(per_day, [iso], top, 0, a4, 6)
        except Exception as e:
            _ucl = None; F.log(f"[UCL] pazar konusu maçları hazırlanamadı: {type(e).__name__}: {e}")
        if _ucl is not None:
            iy05_once_gonder(lambda **kw: pazar_konularina_gonder(_ucl, iso, iso, **_ucl_kw, **kw))   # İ.Y 0.5 ilk
        gitti = tg_send(parts, dry=dry)
        if (gitti or dry) and _ucl is not None:   # pazar konuları: ŞL raporunun listelediği maçlardan yalnızca o pazarda tahmini olanlar
            try:
                pazar_konularina_gonder(_ucl, iso, iso, haric=("IY05",), **_ucl_kw)
            except Exception as e:
                F.log(f"[UCL] pazar konularına gönderilemedi: {type(e).__name__}: {e}")
        if gitti and not dry and ucl_bid:
            S.isaretle(ucl_bid)
    else:
        F.log("Telegram: KAPALI (--no-telegram veya FUTBOL_TELEGRAM=0)")
    return 0


# ----------------------------------------------------------------------------- GÜNLÜK LİSTE (her gün; o gün 24:00 TSİ’ye kadar başlamamış maçlar)
G10_TIER = {"ENG1": 1, "GER1": 1, "FRA1": 1, "BEL1": 1, "NED1": 1, "ESP1": 1, "ITA1": 1, "UKR1": 1, "BRA1": 1, "ARG1": 1,
            "ENG2": 2, "GER2": 2, "FRA2": 2, "BEL2": 2, "NED2": 2, "ESP2": 2, "ITA2": 2, "UKR2": 2, "BRA2": 2, "ARG2": 2}
# KA-19 (21.11.2026, Mehmet): Polonya, İsviçre, Norveç, İskoçya 1. ligleri + İngiltere'nin tüm ligleri (Championship/League One/League Two/National League
# 1. kademe gibi yarışır) + Avustralya A-League (hafta sonu sabah maçları); alt ligler 2. kademe (10'a tamamlamak için)
G10_TIER.update({"POL1": 1, "SUI1": 1, "NOR1": 1, "SCO1": 1, "AUS1": 1, "ENG2": 1, "ENG3": 1, "ENG4": 1, "ENG5": 1,
                 "POL2": 2, "SUI2": 2, "NOR2": 2, "SCO2": 2, "SCO3": 2, "SCO4": 2})
# FB-16 (23.12.2026, Mehmet): kış arasında da maç oynanan ligler günlük listeye eklendi: Türkiye Süper Lig, Portekiz Primeira Liga,
# Yunanistan Super League (football-data.co.uk T1/P1/G1: 5 sezon + güncel sezon İY skorları tam). Yalnızca lig kapsamı; seçim/sıralama aynı.
G10_TIER.update({"TUR1": 1, "POR1": 1, "GRE1": 1})
G10_ULKE = {"İngiltere", "Almanya", "Fransa", "Belçika", "Hollanda", "İspanya", "İtalya", "Ukrayna", "Brezilya", "Arjantin",
            "Polonya", "İsviçre", "Norveç", "İskoçya", "Avustralya"}
G10_ULKE |= {"Türkiye", "Portekiz", "Yunanistan"}   # FB-16
G10_LIG_METNI = ("İngiltere (tüm ligler), Almanya, Fransa, Belçika, Hollanda, İspanya, İtalya, Ukrayna, Brezilya, Arjantin, Polonya, İsviçre, Norveç, İskoçya,"
                 " Avustralya A-League, Türkiye, Portekiz ve Yunanistan")   # FB-16: A-League zaten her gün kapsamda; kış arası ligleri eklendi
# FB-7 (17.12.2026, Mehmet): günlük liste o günün 24:00 TSİ'ye kadar olan başlamamış maçlarına bakar (ertesi güne taşmaz);
# Pzt–Per en çok 20, Cuma/Cumartesi/Pazar en çok 30 maç.
G10_SAAT = "00:00"      # pencere başı: o gün 00:00 TSİ (başlamış maçlar durum filtresiyle dışarıda kalır)
G10_BITIS = "24:00"     # pencere sonu: o gün 24:00 TSİ
G10_MIN = 10            # eski alt sınır (artık kullanılmıyor; 2. lig günlük sınıra kadar tamamlar)
G10_N = 20              # Pzt–Per üst sınır
G10_N_HS = 30           # Cuma, Cumartesi, Pazar üst sınır


def g10_pencere(d):
    """FB-7: her gün 00:00 -> aynı gün 24:00 TSİ."""
    return "00:00", "24:00"


def g10_limit(d):
    """Günlük maç sınırı: Pazartesi–Perşembe 20, Cuma–Pazar 30."""
    return G10_N_HS if d.weekday() in (4, 5, 6) else G10_N


def g10_pencerede(m, iso):
    """Maç o takvim gününde mi (TSİ)? Ertesi gün 00:00 ve sonrası dışarıda."""
    return m.get("tarih") == iso


def g10_secim(ok, limit, sinyal):
    """1. lig önce (sinyal sırasıyla, en çok limit); 1. lig limite yetmezse 2. lig sinyal sırasıyla limite kadar tamamlar.
    KA-19 garantisi: Polonya Ekstraklasa en güçlü 2, Avustralya A-League en çok 3 maç listede yer alır. Sıralama (sinyal) değişmez."""
    t1 = sorted([r for r in ok if G10_TIER[r["lig"]] == 1], key=sinyal)
    t2 = sorted([r for r in ok if G10_TIER[r["lig"]] == 2], key=sinyal)
    sec = t1[:limit]
    if len(sec) < limit:
        sec += t2[:limit - len(sec)]
    garanti = sorted([r for r in ok if r["lig"] == "POL1"], key=sinyal)[:2] + sorted([r for r in ok if r["lig"] == "AUS1"], key=sinyal)[:3]
    garanti = [r for r in garanti if all(r is not x for x in sec)]
    if garanti:
        sec = sec[:max(0, limit - len(garanti))] + garanti
    return sorted(sec, key=lambda r: (r["tarih"], r["saat"], r["lig"]))


def msu_satir(r):
    mu = r.get("ms_ust")
    if not mu:
        return "    MS gol (Alt/Üst): veri yok"
    et, po = F.ms_ust_oneri(mu)
    return ("    MS gol Üst: " + " · ".join(f"{a} {pct(mu['p'][a])}" for a in F.MSU_HAT) + f" → öneri: MS {et} ({pct(po)})")


def kg_satir(r):
    et, po = F.kg_oneri(r.get("kg"))
    return "    KG (karşılıklı gol): veri yok" if not et else f"    KG (karşılıklı gol): VAR {pct(r['kg']['p'])} → öneri: {et} ({pct(po)})"


def g10_yon(r):
    """İY 0,5 beklentisi: p ≥ %50 -> ÜST (olasılık p), aksi halde ALT (olasılık 1-p)."""
    return ("ÜST", r["p"]) if r["p"] >= 0.5 else ("ALT", 1 - r["p"])


def g10_gerekce(r, yon):
    s = r.get("s20") or {}
    L = [f"5 sezon: ev evde {r['ev_o05']}/{r['n_ev']} ({pct(r['ev_o05'] / r['n_ev'])}), deplasman deplasmanda {r['dep_o05']}/{r['n_dep']} ({pct(r['dep_o05'] / r['n_dep'])}) İY 0,5 Üst"]
    if s.get("ort") is not None:
        L.append(f"son 20 maç ort. {pct1(s['ort'])}")
    L.append(f"beklenen İY gol {n2(r['lam_ev'])}+{n2(r['lam_dep'])}, lig ort. İY 0,5 Üst {pct(r['lig_o05'])}")
    if yon == "ALT":
        L.append("İY'de gol çıkmama (0-0) olasılığı lig ortalamasından yüksek")
    return "; ".join(L) + "."


def g10_oneri(d):
    """Dağılım {'1','X','2'} -> (öneri sembolü, olasılık): en olası sonuç."""
    s = max("1X2", key=lambda k: d[k])
    return s, d[s]


def g10_dagilim(d):
    return " · ".join(f"{k} {pct(d[k])}" for k in "1X2")


def sonraki_gun(r):
    return bool(r.get('_g10_gun')) and r['tarih'] != r['_g10_gun']


def g10_satirlar(i, r, yon, py, uzun=False):
    L = F.REGK[r["lig"]]
    cb = r["combo"]
    alt = ", ".join(f"{c} {pct(p)}" for c, p in cb[1:3])
    zaman = r["saat"] if not sonraki_gun(r) else f"{r['tarih'][8:]}.{r['tarih'][5:7]} {r['saat']}"
    if r.get("ms"):
        so, po = g10_oneri(r["ms"])
        ms_l = f"    Maç sonu sonucu (MS 1/X/2): {g10_dagilim(r['ms'])} → öneri: MS {so} ({pct(po)})"
    else:
        ms_l = "    Maç sonu sonucu (MS 1/X/2): veri yok"
    xg_s = (r.get("xg") or {}).get("satir")
    return [f"{i}) {zaman} {mac_adi(r)}",
            f"    {L['ulke']} {L['ad']} · İY 0,5 {yon} {pct(py)} · güven {r['guven']}",
            ms_l, msu_satir(r), kg_satir(r), f"    {KR.satir(r.get('korner'))}",
            f"    {s20_satir(r)}"] + ([f"    {xg_s}"] if xg_s else []) + ([f"    {KD.kadro_metin(r)}"] if r.get("kadro") is not None else []) + [
            f"    Gerekçe: {g10_gerekce(r, yon)}"]


# ----------------------------------------------------------------------------- forum pazar konuları (yalnızca yönlendirme/sunum)
def iy05_once_gonder(gonder_fn):
    """Öncelik İ.Y 0.5: IY05 konusu, GUNLUK listesinden ÖNCE gönderilir (ilk mesaj beklemeden gider). gonder_fn(sadece=...) çağrılır."""
    try:
        import futbol_hedef as H
        if H.forum() and H.konu("IY05") is not None:
            gonder_fn(sadece=("IY05",))
    except Exception as e:
        F.log(f"IY05 konusu önden gönderilemedi: {type(e).__name__}: {e}")


# Günlük liste GUNLUK konusuna gittikten sonra aynı seçim, her pazar için kendi konusuna ayrıca yazılır. Hesaplar değişmez;
# yalnızca günlük listede zaten hesaplanmış değerler (İY 0,5, korner, İY/MS combo, MS 1/X/2, MS gol, KG) pazara göre gösterilir.
PAZAR_BASLIK = {"IY05": "📊 İ.Y 0.5 Alt/Üst", "IYKORNER": "🚩 İ.Y Korner Tahmini", "IYMS": "🎯 İlk Yarı MS (İY/MS)",
                "MS": "⚽ MS (Maç Sonucu)", "KG": "🤝 KG Var/Yok"}


def _pazar_zaman(r):
    return r["saat"] if not sonraki_gun(r) else f"{r['tarih'][8:]}.{r['tarih'][5:7]} {r['saat']}"


def pazar_satirlari(ad, r, yon, py):
    """Bir maçın yalnızca ilgili pazar satırları (girintili)."""
    if ad == "IY05":
        return [f"    İY 0,5 {yon} {pct(py)} · güven {r['guven']}", f"    {s20_satir(r)}"]
    if ad == "IYKORNER":
        return ["    " + KR.tam_iy(r.get("korner"))[0]]
    if ad == "IYMS":
        cb = r.get("combo") or []
        if not cb:
            return ["    İY/MS: veri yok"]
        return ["    İY/MS: " + " · ".join(f"{c} {pct(p)}" for c, p in cb[:3]) + f" → en olası {cb[0][0]}"]
    if ad == "MS":
        if r.get("ms"):
            so, po = g10_oneri(r["ms"])
            l1 = f"    MS 1/X/2: {g10_dagilim(r['ms'])} → öneri: MS {so} ({pct(po)})"
        else:
            l1 = "    MS 1/X/2: veri yok"
        return [l1, msu_satir(r)]
    if ad == "KG":
        return [kg_satir(r)]
    return []


def pazar_tahmini_var(ad, r):
    """Bu maç için ilgili pazarda tahmin üretilmiş mi? Yalnızca mevcut hesaplanmış alanlara bakar; hesap değiştirmez.
    IY05: İY 0,5 olasılığı var ve veri yeterli; IYKORNER: korner verisi var VE İY korner önerisi var ('pas (net sinyal yok)' değil);
    IYMS: İY/MS kombinasyonu hesaplanmış; MS: MS 1/X/2 dağılımı var; KG: KG olasılığı var."""
    if ad == "IY05":
        return r.get("p") is not None and not r.get("yetersiz")
    if ad == "IYKORNER":
        k = r.get("korner")
        return bool(k) and not k.get("yok") and bool(k.get("oneri_iy"))
    if ad == "IYMS":
        return bool(r.get("combo"))
    if ad == "MS":
        return bool(r.get("ms"))
    if ad == "KG":
        return bool(F.kg_oneri(r.get("kg"))[0])
    return False


def pazar_mesajlari(secilen, iso, iso2, kaynak="günlük liste", donem=None):
    """secilen = [(analyze_match çıktısı, yön)] -> {konu: [mesaj, ...]}. Her konu yalnızca o pazarda tahmini olan maçları alır;
    konu boş kalırsa kısa bilgi yazılır. kaynak/donem: başlık (günlük liste, hafta sonu raporu, ŞL raporu)."""
    out = {}
    tarihli = donem is not None          # birden çok günü kapsayan rapor: saatin yanına tarih
    if donem is None:
        donem = f"{gun_etiket(iso)} {G10_BITIS} TSİ'ye kadar"
    for ad, bas in PAZAR_BASLIK.items():
        satirlar = [(r, yon) for r, yon in secilen if pazar_tahmini_var(ad, r)]
        bas_ = f"{bas} — {kaynak} — {donem}"
        if not satirlar:
            out[ad] = [bas_ + "\nBugün bu pazar için uygun maç yok.\n\n" + F.NOT]
            continue
        blok = []
        for i, (r, yon) in enumerate(satirlar, 1):
            py = g10_yon(r)[1] if r.get("p") is not None else None
            L = F.REGK[r["lig"]]
            zaman = f"{r['tarih'][8:]}.{r['tarih'][5:7]} {r['saat']}" if tarihli else _pazar_zaman(r)
            blok.append("\n".join([f"{i}) {zaman} {mac_adi(r)}", f"    {L['ulke']} {L['ad']}"] + pazar_satirlari(ad, r, yon, py)))
        parts, cur = [bas_], ""
        for b_ in blok:
            if cur and len(cur) + len(b_) + 2 > 3800:
                parts.append(cur); cur = b_
            else:
                cur = b_ if not cur else cur + "\n\n" + b_
        if cur:
            parts.append(cur)
        if ad == "IYMS":
            parts.append("Not: İY/MS bu botta düşük isabetli bir pazardır; bilgi amaçlıdır. " + F.NOT)
        elif ad == "IYKORNER":
            parts.append("İY korner hiçbir ücretsiz kaynakta yok: MS korner beklentisinin %45'i alınır (varsayım, İY tahmini). " + F.NOT)
        else:
            parts.append(F.NOT)
        out[ad] = parts
    return out


def rapor_pazar_maclari(per_day, gunler, top, top_ist, a4=None, top_sonuc=0):
    """Hafta sonu / ŞL raporunun Telegram'da listelediği maçlar (sıralı, tekrarsız): her günün genel ilk top'u, istenen ülkelerden ilk
    top_ist ve MS sonuç analizindeki her gün/sonuç için ilk top_sonuc maç. -> [(r, yön)]."""
    sec, gor = [], set()
    def ekle(r):
        k = (r.get("lig"), r.get("ev"), r.get("dep"), r.get("tarih"))
        if k not in gor:
            gor.add(k); sec.append(r)
    for d in gunler:
        lst = per_day.get(d, [])
        for r in lst[:top]:
            ekle(r)
        if top_ist:
            for r in [x for x in lst if F.REGK[x["lig"]]["grup"] == "istenen"][:top_ist]:
                ekle(r)
    if a4 is not None and top_sonuc:
        for d in gunler:
            for sym in "1X2":
                for _p, r in ((a4.get("ms") or {}).get(d) or {}).get(sym, [])[:top_sonuc]:
                    if not r.get("yetersiz"):
                        ekle(r)
    sec.sort(key=lambda r: (r["tarih"], r.get("saat") or "", r.get("lig") or ""))
    return [(r, g10_yon(r)[0] if r.get("p") is not None else None) for r in sec]


def pazar_konularina_gonder(secilen, iso, iso2, dry=False, kaynak="günlük liste", donem=None, etiket="Günlük10", sadece=None, haric=None):
    """Listeyi pazar konularına (IY05, IYKORNER, IYMS, MS, KG) gönderir; her konu yalnızca o pazarda tahmini olan maçları alır.
    Yalnızca tek forum grubu kuruluysa çalışır."""
    import futbol_hedef as H
    if not H.forum():
        return
    try:
        msj = pazar_mesajlari(secilen, iso, iso2, kaynak, donem)
    except Exception as e:
        F.log(f"[{etiket}] pazar konusu mesajları hazırlanamadı: {type(e).__name__}: {e}")
        return
    for ad, parts in msj.items():
        if H.konu(ad) is None:
            continue
        if (sadece is not None and ad not in sadece) or (haric is not None and ad in haric):
            continue
        try:
            if dry:
                print(f"----- KURU ÇALIŞMA: konu {ad} -----", flush=True)
            tg_send(parts, dry=dry, hedef=ad)
        except Exception as e:
            F.log(f"[{etiket}] {ad} konusuna gönderilemedi: {type(e).__name__}")


def cmd_gunluk10():
    """Günlük liste (Pzt–Per en çok 20, Cum–Paz en çok 30 maç): o gün 24:00 TSİ'ye kadar başlayan başlamamış maçlardan (İngiltere, Almanya, Fransa, Belçika, Hollanda, İspanya, İtalya, Ukrayna, Brezilya, Arjantin; 1. lig öncelikli, sınıra ulaşmak için 2. lig)
    en güçlü istatistik sinyaline sahip maçlar: İY İY 0,5 ÜST/ALT beklentisi, İY/MS beklentisi, son 20 maç, kısa gerekçe. Kanala günde bir kez.
    Seçenekler: --tarih YYYY-MM-DD  --yeniden  --dry-run  --no-telegram"""
    t0 = time.time()
    d = F.parse_d(arg("--tarih")) if arg("--tarih") else F.now().date()
    iso = d.isoformat()
    dry, off = tg_modu()
    bid = "G" + iso
    global G10_SAAT, G10_BITIS
    G10_SAAT, G10_BITIS = g10_pencere(d)
    limit = g10_limit(d)
    if not dry and not off and "--yeniden" not in sys.argv:
        b = S.yukle()["batches"].get(bid)
        if b and b.get("gonderildi"):
            F.log(f"[Günlük10] {iso} listesi zaten gönderilmiş; tekrar gönderilmedi (--yeniden ile zorlanır)")
            return 0
    F.log(f"[Günlük10] hedef gün (TSİ): {iso}, {G10_BITIS}'ye kadar; sınır {limit} maç")
    try:
        F.ls_crawl(days_back=30)
    except Exception as e:
        F.log(f"[Günlük10] livescore önbelleği güncellenemedi ({type(e).__name__}); eldeki veriyle devam")
    keys = {r["key"] for r in F.REG if r["ulke"] in G10_ULKE}
    hist, names, rep = F.build_history(only=keys)
    espn_keys = [k for k in G10_TIER if F.REF_SRC.get(k) == "espn" and F.REGK[k]["espn"]]
    d2 = d + timedelta(days=1); iso2 = d2.isoformat()
    fx, err = F.fixtures([d, d2], espn_keys)
    if not fx and err:
        _sifir_mac_bildir("futbol_run gunluk10", err)
    kaynak_not = ""
    if err:        # Livescore gün listesi alınamadı (erişim engeli): fikstür ESPN'den; takım adları Livescore adlarına eşlenir
        F.log(f"[Günlük10] Livescore {iso} gün listesine ulaşılamadı; fikstür ESPN'den alınıyor")
        ek = [k for k in G10_TIER if F.REGK[k]["espn"] and k not in espn_keys]
        fx2, _ = F.fixtures([d, d2], ek)
        fx = [m for m in fx if m["kaynak"] != "espn"] + [m for m in fx2 if m["kaynak"] == "espn"] + [m for m in fx if m["kaynak"] == "espn"]
        for m in fx:
            if m["kaynak"] == "espn":
                m["ev"] = F.s20_resolve(m["ev"]) or m["ev"]; m["dep"] = F.s20_resolve(m["dep"]) or m["dep"]
        kaynak_not = "Fikstür Livescore yerine ESPN'den alındı (Livescore erişilemedi); ESPN'de olmayan lig (Ukrayna) bu çalışmada kapsam dışı."
    def pencerede(m):
        return g10_pencerede(m, iso)
    tum = [m for m in fx if m["lig"] in G10_TIER and m["durum"] in ("NS", "")]
    _g, _tm = set(), []
    for m in tum:  # aynı maç iki kez gelirse tekilleştir
        k_ = (m["lig"], str(m.get("ev")), str(m.get("dep")), str(m.get("tarih")))
        if k_ not in _g:
            _g.add(k_); _tm.append(m)
    tum = _tm
    cand = [m for m in tum if pencerede(m)]
    F.log(f"[Günlük10] {len(G10_ULKE)} ülkenin günlük liste liglerinde {len(tum)} başlamamış maç ({iso}–{iso2}), pencerede ({iso} {G10_BITIS} TSİ'ye kadar) {len(cand)} maç" + (f"; alınamayan gün: {err}" if err else ""))
    if not cand:
        F.log("[Günlük10] uygun maç yok; rapor üretilmedi, mesaj gönderilmedi.")
        return 0
    idx = F.team_index(hist); pri = F.lig_priors(hist, today=d)
    res = [F.analyze_match(idx, pri, m, today=d) for m in cand]
    ok = [r for r in res if not r.get("yetersiz") and r.get("p") is not None]
    yet = [r for r in res if r.get("yetersiz")]
    if arg("--kadro", "1") != "0":
        KD.kadro_ekle(ok, "Günlük10 kadro")      # sakat/cezalı bilgisi seçimden ÖNCE uygulanır (küçük düzeltme)
    hariç = S.gonderilmis_liste("hafta", [iso, iso2])
    hs = [r for r in ok if S.mk(r) in hariç]
    ok = [r for r in ok if S.mk(r) not in hariç]

    def sinyal(r):
        y, py = g10_yon(r)
        return (-py, -min(r["n_ev"], r["n_dep"]))
    # KA-19: Mehmet'in özellikle istediği ligler listede mutlaka yer alır: Polonya Ekstraklasa (en güçlü 2 maç) ve
    # Avustralya A-League (pencerede olanlar, en çok 3). Yer açmak için en zayıf sinyalli seçimler çıkarılır; toplam en çok limit.
    sec = g10_secim(ok, limit, sinyal)
    secilen = [(r, g10_yon(r)[0]) for r in sec]
    F.log(f"[Günlük10] analiz {len(res)}, sıralanabilir {len(ok) + len(hs)}, veri yetersiz {len(yet)}, hafta sonu listesiyle tekrar etmemek için çıkarılan {len(hs)}, seçilen {len(sec)} ({sum(1 for r in sec if G10_TIER[r['lig']] == 1)} birinci lig, {sum(1 for r in sec if G10_TIER[r['lig']] == 2)} ikinci lig)")
    if not sec:
        F.log("[Günlük10] seçilebilecek maç yok (veri yetersiz); mesaj gönderilmedi.")
        return 0
    # ---- metin
    for r_ in sec:
        r_["_g10_gun"] = iso
    try:
        F.log(f"[Günlük10] korner: {KR.ekle(sec)}/{len(sec)} maçta hesaplandı")
    except Exception as e:
        F.log(f"[Günlük10] korner hesaplanamadı: {type(e).__name__}: {e}")
    try:
        import futbol_fotmob as FM
        F.log(f"[Günlük10] xG: {FM.xg_ekle(sec)}/{len(sec)} maçta alındı")
    except Exception as e:
        F.log(f"[Günlük10] xG alınamadı: {type(e).__name__}: {e}")
    ornek = "🧪 ÖRNEK (gönderilmedi)\n" if dry else ""
    if arg("--baslik"):
        ornek += arg("--baslik") + "\n"
    n1 = sum(1 for r in sec if G10_TIER[r["lig"]] == 1); n2_ = len(sec) - n1
    ulk = {}
    for r in sec:
        ulk[F.REGK[r["lig"]]["ulke"]] = ulk.get(F.REGK[r["lig"]]["ulke"], 0) + 1
    bas = (f"{ornek}⚽ Günlük {len(sec)} maç — {gun_etiket(iso)} {G10_BITIS} TSİ'ye kadar\n"
           f"Ligler: {G10_LIG_METNI}; 1. lig öncelikli (hedef en çok {limit} maç; 1. lig {limit}'a yetmezse 2. lig eklenir). "
           f"Pencerede {len(cand)} maç var; veri yeterli {len(ok) + len(hs)}, seçilen {len(sec)} ({n1} birinci lig, {n2_} ikinci lig; en güçlü istatistik sinyali). "
           + (f"{len(sec)} < {limit}: uygun maç bu kadar. " if len(sec) < limit else "")
           + "Ülkeler: " + ", ".join(f"{u} {c}" for u, c in sorted(ulk.items(), key=lambda x: -x[1])) + "."
           + (f"\nHafta sonu raporunda zaten verilen {len(hs)} maç tekrar edilmedi." if hs else "")
           + (f"\n{kaynak_not}" if kaynak_not else "")
           + f"\nHer maçta ayrı ayrı: İY 0,5 ÜST/ALT; maç sonu sonucu 1/X/2 (olasılık + öneri); MS gol 0.5/1.5/2.5/3.5 Üst (olasılık + öneri); KG; korner (İY ve MS toplam beklenti + öneri). 1 ev sahibi, X beraberlik, 2 deplasman. İY 0,5 ÜST = ilk yarıda en az 1 gol; ALT = 0-0. {F.NOT}")
    parts = [bas]
    blok = []
    for i, (r, y) in enumerate(secilen, 1):
        _, py = g10_yon(r)
        blok.append("\n".join(g10_satirlar(i, r, y, py)))
    cur = ""
    for b_ in blok:                      # mesajlar maç sınırından bölünür (her parça < 3800 karakter)
        if cur and len(cur) + len(b_) + 2 > 3800:
            parts.append(cur); cur = b_
        else:
            cur = b_ if not cur else cur + "\n\n" + b_
    if cur:
        parts.append(cur)
    parts.append("Sonuçlar (tuttu/tutmadı) ve isabet istatistiği, son maç bittikten sonra ertesi sabah 10:45'te aynı kanala gelir. Yüzdeler lig ortalamasına çekilmiş ve geriye dönük testle kalibre edilmiş istatistiksel olasılıktır; son 20 maç %10 ağırlıkla katılır; güven: Yüksek/Orta/Düşük = sinyal gücü + veri miktarı. " + KD.NOT_KADRO + " " + F.NOT)
    md = [f"# Günlük {len(sec)} maç — {gun_etiket(iso)} {G10_BITIS} TSİ'ye kadar", "", parts[0], ""]
    md.append("## Seçilen maçlar")
    md.append("| # | Saat | Lig | Maç | İY 0,5 beklentisi | Güven | MS sonucu 1/X/2 (öneri) | MS gol Üst 0.5/1.5/2.5/3.5 (öneri) · KG | Korner (İY / MS toplam) | Son 20 maç İY 0,5 Üst: Ev / Dep / Ort. | Kadro (rapor saatinde) | Gerekçe |")
    md.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for i, (r, y) in enumerate(secilen, 1):
        _, py = g10_yon(r); L = F.REGK[r["lig"]]
        md.append(f"| {i} | {r['tarih'][8:]}.{r['tarih'][5:7]} {r['saat']} | {L['ulke']} {L['ad']} | {mac_adi(r)} | {y} {pct(py)} | {r['guven']} | "
                  f"{(g10_dagilim(r['ms']) + ' → MS ' + g10_oneri(r['ms'])[0]) if r.get('ms') else 'veri yok'} | "
                  f"{msu_satir(r).replace('    MS gol Üst: ', '').replace('    MS gol (Alt/Üst): ', '')} · {kg_satir(r).replace('    KG (karşılıklı gol): ', 'KG ')} | {KR.kisa(r.get('korner'))} | "
                  f"{s20_satir(r).replace('Son 20 maç İY 0,5 Üst: ', '')} | {(KD.kadro_metin(r) or '-').replace('|', '/')} | {g10_gerekce(r, y)} |")
    if yet:
        md.append("")
        md.append("Sıralanmayan (veri yetersiz): " + "; ".join(f"{r['saat']} {mac_adi(r)}: {r.get('neden', 'veri yetersiz')}" for r in yet))
    md.append("")
    md.append("## Yöntem")
    md.append(f"- Adaylar: bugün {G10_BITIS} TSİ'ye kadar başlayan, henüz başlamamış maçlar (seçili ülkelerin 1. ve 2. ligi). Seçim: veri yeterli maçlar arasında İY 0,5 beklentisinin (ÜST için p, ALT için 1−p) en güçlü olduğu en çok {limit} maç (Pazartesi–Perşembe 20, Cuma–Pazar 30); 1. lig önce, {limit}'a ulaşmak için gerekirse 2. lig.")
    md.append("- Maç sonu sonucu (1/X/2): hafta sonu raporundaki aynı dağılım (ev sahibinin evdeki + deplasman takımının deplasmandaki geçmiş sonuç oranları, lige çekilmiş, kalibre); öneri = en yüksek olasılıklı sonuç. İY sonucu ve İY/MS tahmini 25.11.2026'dan itibaren verilmiyor (Mehmet'in isteği).")
    md.append("- " + KOR_NOT)
    md.append("- Olasılık: hafta sonu raporuyla aynı model (5 sezon, ev/deplasman ayrı, lige çekilmiş) + son 20 maç %10 ağırlık. ÜST/ALT: p ≥ %50 ise ÜST. İY 0,5 Üst oranı lig genelinde ~%70 olduğundan ALT beklentisi nadir çıkar.")
    md.append("- Hafta sonu raporunda (genel ilk 10) zaten verilen maçlar bu listeden çıkarılır, tekrar yok; hafta sonu ve ŞL raporları değişmeden devam eder.")
    md.append("- " + KAL_NOT)
    md.append("- " + KD.NOT_KADRO + " Kadro düzeltmesi seçimden önce uygulanır.")
    md.append(f"- Veri yoksa 'veri yok' yazılır; {limit} maçtan az uygun maç varsa olan kadarı verilir. " + F.NOT)
    mdt = "\n".join(md)
    os.makedirs(F.RAPOR, exist_ok=True)
    pth = os.path.join(F.RAPOR, f"gunluk10_{iso}.md")
    open(pth, "w", encoding="utf-8").write(mdt)
    open(os.path.join(F.RAPOR, "gunluk10_latest.md"), "w", encoding="utf-8").write(mdt)
    F.log(f"[Günlük10] rapor yazıldı: {pth} ({len(mdt)} karakter), toplam {time.time() - t0:.0f} sn")
    if dry or not off:
        iy05_once_gonder(lambda **kw: pazar_konularina_gonder(secilen, iso, iso2, dry=dry, **kw))   # İ.Y 0.5 ilk, GUNLUK'ten önce
        sent = tg_send(parts, dry=dry)
        if dry:
            pazar_konularina_gonder(secilen, iso, iso2, dry=True, haric=("IY05",))
        if sent and not dry:
            try:    # SS Alınacak Maçlar kanalı: bugünkü seçimden ekran görüntüsü alınacak maçların kısa listesi (yalnızca kanal tanımlıysa)
                import futbol_hedef as H
                if H.ayarli_mi("SS"):
                    ssl = [f"📸 SS alınacak maçlar — {gun_etiket(iso)}", "Canlıya girince ekran görüntüsü alınacak maçlar:"]
                    ssl += [f"{i}) {r['saat']} {mac_adi(r)} ({F.REGK[r['lig']]['ad']})" for i, (r, _y) in enumerate(secilen, 1)]
                    ssl.append(F.NOT)
                    tg_send(["\n".join(ssl)], dry=False, hedef="SS")
            except Exception as e:
                F.log(f"[Günlük10] SS listesi gönderilemedi: {type(e).__name__}")
            pazar_konularina_gonder(secilen, iso, iso2, haric=("IY05",))   # kalan pazar konuları: İY Korner, İY/MS, MS, KG
            try:
                S.kaydet_gunluk(iso, secilen, gonderildi=True)
            except Exception as e:
                F.log(f"[Sonuç takibi] günlük 10 kaydedilemedi: {type(e).__name__}: {e}")
    else:
        F.log("Telegram: KAPALI (--no-telegram); tahminler maç sonu kontrolüne alınmadı")
    return 0



def cmd_ornek():
    """Kurulum sonrası TEK örnek gönderim: yaklaşan hafta sonu raporu + (10 gün içinde varsa) en yakın ŞL günü."""
    global SAMPLE
    SAMPLE = True
    cmd_rapor()
    d = ucl_gunu_bul(F.now().date(), 10)
    if d:
        cmd_ucl(hedef=d)
    else:
        F.log("[UCL] önümüzdeki 10 günde ŞL maçı görünmüyor; örnekte ŞL bölümü yok")
    return 0


def cmd_sonuc():
    """Biten maçların tahminlerini gerçek İY/MS skorlarıyla karşılaştırır (tuttu/tutmadı), istatistik yazar, FUTBOL ANALİZ kanalına gönderir.
    --tur hafta|ucl|auto (varsayılan auto)  --yeniden (raporlanmış partiyi tekrar)  --parti H2026-11-20  --dry-run  --no-telegram"""
    dry, off = tg_modu()
    rc = S.calistir(arg("--tur", "auto"), tg_send, dry=dry, yeniden=("--yeniden" in sys.argv), no_telegram=off, bid=arg("--parti"))
    try:    # FB-13: önceki gün/hafta sonunun gönderilmemiş canlı sonuç karnesi (CANLI, IY15, MS25 + SONUC özeti); hata ana akışı bozmaz
        import futbol_canli as C
        if not off or dry:
            C.sabah_canli_karne(dry=dry, no_tg=off)
    except Exception as e:
        F.log(f"[Sonuç] canlı sonuç karnesi gönderilemedi: {type(e).__name__}")
    return rc


def cmd_deneme():
    """GEÇMİŞ hafta sonuyla deneme (kanala gitmez): --tarih <o hafta sonunun Cuması>. Tahminler yalnızca o günkü bilgiyle üretilir,
    ayrı state\\deneme_tahminler.json dosyasına yazılır ve sonuç kontrolü kuru çalışmayla (gönderilmeden) yapılır."""
    ref = F.parse_d(arg("--tarih"))
    days = F.hafta_sonu(ref=ref); dl = [d.isoformat() for d in days]
    sp = os.path.join(F.HOME, "state", "deneme_tahminler.json")
    os.makedirs(os.path.dirname(sp), exist_ok=True)
    if os.path.exists(sp):
        os.remove(sp)
    os.environ["FUTBOL_STATE_FILE"] = sp
    F.log(f"[Deneme] geçmiş hafta sonu {dl}: tahminler yalnızca {ref} öncesi bilgiyle üretiliyor")
    hist, names, rep = F.build_history()
    idx = F.team_index(hist); pri = F.lig_priors(hist, today=ref)
    fx, err = F.fixtures(days, [])
    fx = [dict(m, durum="NS") for m in fx if m["durum"] == "FT"]
    res = [F.analyze_match(idx, pri, m, today=ref) for m in fx]
    try:
        KR.ekle([r for r in res if not r.get("yetersiz")])      # KA-21: korner (yalnız o tarihten önceki maçlarla)
    except Exception as e:
        F.log(f"[Korner] hesaplanamadı: {type(e).__name__}: {e}")
    ok = sorted([r for r in res if not r.get("yetersiz")], key=lambda r: (-r["p"], -min(r["n_ev"], r["n_dep"])))
    per_day = defaultdict(list)
    for r in ok:
        per_day[r["tarih"]].append(r)
    a4 = ajan4_sonuc(res)
    S.kaydet("hafta", dl, res, per_day, a4, 10, 5, 3, gonderildi=True)
    st = S.yukle(); bid = list(st["batches"])[0]; S.isaretle(bid)
    for d in dl:
        lst = per_day.get(d, [])
        print(f"--- {d}: sıralanan {len(lst)}; ilk 10 listesi:")
        for i, r in enumerate(lst[:10], 1):
            print(_tg_satir(i, r))
    return S.calistir("hafta", tg_send, dry=True, yeniden=True, bid=bid, bitis=days[-1])


def cmd_kalibrasyon():
    """Kalibrasyon: --yenile (geriye dönük test + eşleme yeniden üretilir; state\\kalibrasyon.json) ; her durumda rapor\\kalibrasyon.md yazılır ve özeti ekrana basılır."""
    if "--yenile" in sys.argv:
        try:
            F.ls_crawl(days_back=30)
        except Exception as e:
            F.log(f"livescore önbelleği güncellenemedi ({type(e).__name__})")
        KL.yenile()
    p = KL.rapor_dosyasi()
    print(open(p, encoding="utf-8").read())
    F.log(f"[Kalibrasyon] {p}")
    return 0


def cmd_veri():
    n, f = F.ls_crawl()
    hist, names, rep = F.build_history()
    F.log(f"veri güncellendi: livescore {n} yeni gün ({f} hata); {sum(len(v) for v in hist.values())} lig maçı")


def cmd_kapsam():
    n, f = F.ls_crawl()
    hist, names, rep = F.build_history()
    print("| Lig | Kaynak/sezon: kaynak maç/HT'li |")
    for r, s in veri_kapsami(rep, hist):
        print(f"| {r['ulke']} {r['ad']} ({r['key']}) | {s} |")


def cmd_derin():
    keys = set(arg("--lig", "").split(",")) - {""} or None
    n = F.fm_backfill(keys=keys, max_calls=int(arg("--max", "2500")), budget_s=int(arg("--sure", "1500")))
    F.log(f"derin geçmiş: {n} çağrı yapıldı (kaldığı yerden devam eder)")


def _sifir_mac_bildir(gorev, err):
    """FB-13: fikstür kaynağı alınamadığı için beklenmedik şekilde 0 maç döndüyse kısa hata bildirimi (akışı değiştirmez)."""
    try:
        import futbol_hedef as H
        F.log(f"[{gorev}] fikstür kaynağına ulaşılamadı ve 0 maç döndü (alınamayan gün: {', '.join(map(str, err))})")
        H.hata_bildir(gorev, f"veri kaynağına ulaşılamadı, 0 maç döndü (alınamayan gün: {', '.join(map(str, err))})", log_dosyasi="futbol.log")
    except Exception:
        pass


def _cli():
    c = sys.argv[1] if len(sys.argv) > 1 else "rapor"
    if "--send-sample" in sys.argv:
        c = "ornek"
    try:
        return {"rapor": cmd_rapor, "ucl": cmd_ucl, "ornek": cmd_ornek, "sonuc": cmd_sonuc, "gunluk10": cmd_gunluk10, "kalibrasyon": cmd_kalibrasyon, "deneme": cmd_deneme, "veri": cmd_veri, "kapsam": cmd_kapsam, "derin": cmd_derin}.get(c, cmd_rapor)()
    except Exception as e:
        F.log(f"[{c}] beklenmeyen hata: {type(e).__name__}: {F.redact(str(e))[:200]}")
        try:
            import futbol_hedef as H
            H.hata_bildir("futbol_sonuc" if c == "sonuc" else f"futbol_run {c}", e, log_dosyasi="futbol.log")
        except Exception:
            pass
        raise


if __name__ == "__main__":
    sys.exit(_cli())
