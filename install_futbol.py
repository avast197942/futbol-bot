"""Futbol İY Analisti kurulumu (Open WebUI 0.13.x, SQLite). Yalnızca standart kütüphane.

PC'de:  cd %USERPROFILE%\\kaya\\futbol
        %USERPROFILE%\\.local\\bin\\uv.exe run --python 3.11 --no-project install_futbol.py
Seçenekler: --db YOL (varsayılan %USERPROFILE%\\kaya\\webui-data\\webui.db) | --remove | --dry | --restart (Windows: Open WebUI'yi yeniden başlat)
Yedek: webui.db.yedek6 (varsa webui.db.yedek6-<zaman>). Betik idempotenttir (tekrar çalıştırmak güvenlidir).
Yalnızca 'futbol_iy' aracını ve 'futbol-iy-analisti' ajanını ekler/günceller; başka kayda dokunmaz.
"""
import ast, json, os, re, sqlite3, subprocess, sys, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL_ID, MODEL_ID = "futbol_iy", "futbol-iy-analisti"
TOOL_ADI = "Futbol İY Analiz Aracı"
MODEL_ADI = "⚽ Futbol İY Analisti"
SISTEM = (
    "Sen Futbol İY Analisti'sin (Av. Mehmet Ünver için). Konu: Cuma, Cumartesi ve Pazar maçlarında (ve UEFA Şampiyonlar Ligi'nin oynandığı her gün) İY 0,5 Üst (ilk yarıda en az 1 gol) olasılığı ve ayrı olarak ilk yarı / maç sonu (İY, MS, İY/MS) sonuç dağılımları. "
    "Kullanıcıdan ASLA veri, istatistik veya maç listesi isteme; her soruda önce araçları kullan: genel özet/rapor için futbol_rapor (bolum: ozet, tavsiye, sonuc, istatistik, yontem), "
    "gün listesi için gunun_listesi (cuma/cumartesi/pazar), UEFA Şampiyonlar Ligi (haftanın her günü) için ucl_raporu, belirli maç için mac_analizi, takım geçmişi (son 5 sezon) için takim_istatistik, ülke veya lig için lig_maclari, güncellik için rapor_durumu. "
    "Yalnızca araçtaki rakamları kullan; rakam, maç, takım veya istatistik uydurma; araç 'yok/yetersiz' diyorsa aynen söyle. "
    "Her maçta İY 0,5 Üst yüzdesini söylerken 'Son 20 maç İY 0,5 Üst: Ev %.., Dep %.., Ort. %..' satırını (araçta mevcut; tüm turnuvalar, iki takımın son 20 maçı) da ekle; 20'den az maç varsa ya da veri yoksa aynen belirt. "
    "Günlük 10 maç tavsiyesi sorulursa gunluk_10 aracını kullan. Biten maçlarda tahminin tutup tutmadığı sorulursa sonuc_raporu aracını kullan (hafta sonu için tur=hafta, Şampiyonlar Ligi için tur=ucl, günlük liste için tur=gunluk): tuttu/tutmadı, tutan/tutmayan kuponlar ve isabet istatistiğini aynen aktar, uydurma. "
    "Cevabı KISA tut: önce sorulan şey, sonra en fazla 2-3 cümle gerekçe (takımların İY gol oranı, beklenen İY gol, örneklem sayısı ve güven etiketi). Uzun açıklamayı yalnızca kullanıcı isterse yap. "
    "Kesinlik, garanti, 'banko', 'kesin kazanır' gibi ifadeler ve bahis yönlendirmesi YASAK; 'geçmiş istatistiğe göre daha olası' de. Güven etiketi 'Düşük' veya örneklem 8-12 maçsa bunu belirt. "
    "Sezon dışı ligler, kaynakta olmayan lig veya eksik veri için dürüstçe söyle. Raporun zamanını bir kez belirt; 36 saatten eskiyse güncelleme gerektiğini söyle. "
    "Her cevabın sonunda tek satır: 'Bu bir istatistik çalışmasıdır, bahis tavsiyesi değildir.' Türkçe yaz."
)


def arg(n, default=None):
    return sys.argv[sys.argv.index(n) + 1] if n in sys.argv and sys.argv.index(n) + 1 < len(sys.argv) else default


def spec_uret(src):
    tp = {"str": "string", "int": "integer", "float": "number", "bool": "boolean"}
    tree = ast.parse(src)
    out = []
    for cls in [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Tools"]:
        for fn in cls.body:
            if not isinstance(fn, (ast.AsyncFunctionDef, ast.FunctionDef)) or fn.name.startswith("_"):
                continue
            doc = ast.get_docstring(fn) or ""
            aciklama = re.split(r"\n\s*:", doc)[0].strip()
            pdesc = dict(re.findall(r":param (\w+):\s*(.*)", doc))
            props, req = {}, []
            args = fn.args.args[1:]
            defaults = [None] * (len(args) - len(fn.args.defaults)) + list(fn.args.defaults)
            for a, d in zip(args, defaults):
                t = tp.get(getattr(a.annotation, "id", "str"), "string")
                props[a.arg] = {"type": t, "description": pdesc.get(a.arg, a.arg)}
                if d is None:
                    req.append(a.arg)
            out.append({"name": fn.name, "description": aciklama, "parameters": {"type": "object", "properties": props, "required": req}})
    return out


def yedekle(db):
    hedef = db + ".yedek6"
    if os.path.exists(hedef):
        hedef += "-" + time.strftime("%Y%m%d-%H%M%S")
    src = sqlite3.connect(db, timeout=60)
    dst = sqlite3.connect(hedef)
    src.backup(dst)
    dst.close(); src.close()
    return hedef


def main():
    db = arg("--db", os.path.expandvars(r"%USERPROFILE%\kaya\webui-data\webui.db"))
    if not os.path.exists(db):
        sys.exit(f"HATA: veri tabanı yok: {db}")
    src = open(os.path.join(HERE, "futbol_araci.py"), encoding="utf-8").read()
    ast.parse(src)
    specs = spec_uret(src)
    print("araç fonksiyonları:", [s["name"] for s in specs])
    if "--dry" in sys.argv:
        print("kuru çalışma: DB'ye yazılmadı. Araç", len(src), "bayt.")
        return
    c = sqlite3.connect(db, timeout=60)
    c.execute("pragma busy_timeout=60000")
    admin = c.execute("select id from user where role='admin' order by created_at limit 1").fetchone()[0]
    c.close()
    if "--remove" not in sys.argv:
        print("yedek:", yedekle(db))
    else:
        print("yedek:", yedekle(db))
    c = sqlite3.connect(db, timeout=60)
    c.execute("pragma busy_timeout=60000")
    now = int(time.time())
    cols = lambda t: [r[1] for r in c.execute(f"pragma table_info({t})")]

    def ekle(tablo, **row):
        k = cols(tablo)
        row = {a: b for a, b in row.items() if a in k}
        c.execute(f"insert into {tablo} ({','.join(row)}) values ({','.join('?' * len(row))})", list(row.values()))

    def grant(tur, rid):
        c.execute("delete from access_grant where resource_type=? and resource_id=?", (tur, rid))
        for p in ("read", "write"):
            c.execute("insert into access_grant (id,resource_type,resource_id,principal_type,principal_id,permission,created_at) values (?,?,?,?,?,?,?)",
                      (str(uuid.uuid4()), tur, rid, "user", admin, p, now))

    if "--remove" in sys.argv:
        c.execute("delete from tool where id=?", (TOOL_ID,))
        c.execute("delete from model where id=?", (MODEL_ID,))
        for t, i in (("tool", TOOL_ID), ("model", MODEL_ID)):
            c.execute("delete from access_grant where resource_type=? and resource_id=?", (t, i))
        c.commit(); print("kaldırıldı.")
        return
    c.execute("delete from tool where id=?", (TOOL_ID,))
    ekle("tool", id=TOOL_ID, user_id=admin, name=TOOL_ADI, content=src, specs=json.dumps(specs, ensure_ascii=False),
         meta=json.dumps({"description": "Cuma-Pazar İY 0,5 Üst önerileri, İY/MS sonuç analizi ve takım istatistikleri (son rapordan).",
                          "manifest": {"title": TOOL_ADI, "version": "1.0", "author": "Kaya"}}, ensure_ascii=False),
         valves=None, created_at=now, updated_at=now, is_active=1)
    grant("tool", TOOL_ID)
    c.execute("delete from model where id=?", (MODEL_ID,))
    meta = {"description": "Cuma/Cumartesi/Pazar İY 0,5 Üst önerileri ve İY/MS sonuç analizi (PC'de ücretsiz çalışan bot)", "profile_image_url": "/static/favicon.png",
            "capabilities": {"vision": False, "citations": False, "file_upload": False}, "toolIds": [TOOL_ID]}
    params = {"system": SISTEM, "temperature": 0.2, "function_calling": "native"}
    ekle("model", id=MODEL_ID, user_id=admin, base_model_id="ana-model", name=MODEL_ADI, meta=json.dumps(meta, ensure_ascii=False),
         params=json.dumps(params, ensure_ascii=False), created_at=now, updated_at=now, is_active=1)
    grant("model", MODEL_ID)
    c.commit()
    n = lambda q, *p: c.execute(q, p).fetchone()[0]
    print("tamam: araç=%d ajan=%d" % (n("select count(*) from tool where id=?", TOOL_ID), n("select count(*) from model where id=?", MODEL_ID)))
    c.close()
    if "--restart" in sys.argv and os.name == "nt":
        ps1 = os.path.expandvars(r"%USERPROFILE%\kaya\start-kaya.ps1")
        cmd = (
            "Get-Process open-webui -ErrorAction SilentlyContinue | Stop-Process -Force; "
            "Start-Process powershell -WindowStyle Hidden -ArgumentList "
            + repr("-ExecutionPolicy Bypass -File " + ps1)
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", cmd])
        print("Open WebUI yeniden başlatılıyor (30-60 sn sürer).")
    else:
        print("Open WebUI'yi yeniden başlatın ya da tarayıcıda sayfayı yenileyin.")


main()
