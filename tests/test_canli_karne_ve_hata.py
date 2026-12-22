"""FB-13: canlı odaların (CANLI, IY15, MS25) sonuç karnesi, tekrar gönderim koruması, sabah tetikleme ve hata_bildir. Ağa çıkmaz."""
import os, sys, json, tempfile, unittest
from datetime import datetime, timedelta
from unittest.mock import patch

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
HOME = tempfile.mkdtemp()
os.environ["FUTBOL_HOME"] = HOME
F_HOME_ESKI = None
os.environ.pop("FUTBOL_HATA_CHAT_ID", None)
import futbol_lib as F
import futbol_hedef as H
import futbol_canli as C
import futbol_run as R

ORIJ_FORUM = H.forum


def _izole():
    H.forum = ORIJ_FORUM   # discover sırasında betik testleri H.forum yamasını bırakabilir
    F.HOME = HOME
    C.STATE_D = os.path.join(HOME, "state")
    H.HOME = HOME
    H.MAP = os.path.join(HOME, "state", "chat_haritasi.json")
    H.HATA_DAMGA = os.path.join(HOME, "state", "hata_bildirim.json")
    H.HATA_LOG = os.path.join(HOME, "logs", "hata_bildirim.log")


TZ = F.now().tzinfo
CHAT = -1001234567890
KONU = {"GUNLUK": 2, "IY05": 6, "IYKORNER": 13, "IYMS": 17, "MS": 20, "KG": 23, "CANLI": 26, "SONUC": 29, "SS": 31, "UYE": 34,
        "IY15": 40, "MS25": 43}

def _state():
    return C.STATE_D


def forum_yaz(konu=None):
    os.makedirs(_state(), exist_ok=True)
    with open(H.MAP, "w") as fh:
        json.dump({"forum": {"chat": CHAT, "konu": konu if konu is not None else KONU}}, fh)


def uyari(tur, hn, an, mkid=None, saat="16:00", guven="Yüksek"):
    return {"ts": f"2026-12-19T{saat}:00", "tur": tur, "hn": hn, "an": an, "mkid": mkid, "p": 0.7, "guven": guven}


def mk_satir(mkid, iy, ms):
    r = [None] * 37
    r[0] = mkid; r[5] = 4; r[7] = iy; r[12], r[13] = ms
    return r


def gun_yaz(gun, uyarilar, ek=None):
    os.makedirs(_state(), exist_ok=True)
    d = {"gonderilen": {}, "uyarilar": uyarilar}
    d.update(ek or {})
    json.dump(d, open(os.path.join(_state(), f"canli_{gun}.json"), "w"), ensure_ascii=False)


class Sahte:
    def __init__(self, ok=True):
        self.m = []; self.ok = ok

    def __call__(self, metin, hedef):
        self.m.append((hedef, metin)); return self.ok


class TestDegerlendirme(unittest.TestCase):
    def setUp(self):
        _izole()

    def test_kurallar(self):
        f = C.uyari_sonucu
        self.assertEqual(f({"tur": "iy05"}, (1, 0, 1, 0)), "TUTTU")
        self.assertEqual(f({"tur": "iy05"}, (0, 0, 2, 1)), "TUTMADI")
        self.assertEqual(f({"tur": "y2"}, (0, 0, 0, 1)), "TUTTU")
        self.assertEqual(f({"tur": "y2"}, (0, 0, 0, 0)), "TUTMADI")
        self.assertEqual(f({"tur": "iy15üst"}, (1, 1, 1, 1)), "TUTTU")
        self.assertEqual(f({"tur": "iy15üst"}, (1, 0, 3, 0)), "TUTMADI")
        self.assertEqual(f({"tur": "iy15alt"}, (1, 0, 3, 0)), "TUTTU")
        self.assertEqual(f({"tur": "iy15alt"}, (2, 0, 2, 0)), "TUTMADI")
        self.assertEqual(f({"tur": "ms25üst"}, (0, 0, 2, 1)), "TUTTU")
        self.assertEqual(f({"tur": "ms25üst"}, (0, 0, 1, 1)), "TUTMADI")
        self.assertEqual(f({"tur": "ms25alt"}, (0, 0, 1, 1)), "TUTTU")
        self.assertEqual(f({"tur": "ms25alt"}, (1, 1, 2, 1)), "TUTMADI")
        self.assertEqual(f({"tur": "ms25üst"}, None), "SONUÇ YOK")
        self.assertEqual(f({"tur": "iy15üst"}, (None, None, 2, 1)), "SONUÇ YOK")
        self.assertEqual(f({"tur": "y2"}, (None, None, 2, 1)), "SONUÇ YOK")

    def test_odalar(self):
        self.assertEqual([C.uyari_odasi(t) for t in ("iy05", "y2", "iy15üst", "iy15alt", "ms25alt", "ms25üst")],
                         ["CANLI", "CANLI", "IY15", "IY15", "MS25", "MS25"])

    def test_ls_parse(self):
        self.assertEqual(C._ls_parse({"ps": "FT", "tr1": 2, "tr2": 1, "th1": 1, "th2": 0}), (1, 0, 2, 1))
        self.assertEqual(C._ls_parse({"ps": "AET", "tr1": 2, "tr2": 1, "th1": 1, "th2": 0}), (1, 0, None, None))
        self.assertIsNone(C._ls_parse({"ps": "NS"}))


class TestKarne(unittest.TestCase):
    def setUp(self):
        _izole()
        forum_yaz()
        for f in os.listdir(_state()) if os.path.isdir(_state()) else []:
            if f.startswith("canli_"):
                os.remove(os.path.join(_state(), f))
        self.gun = "2026-12-19"
        gun_yaz(self.gun, [uyari("iy05", "A Spor", "B Spor", 1, "15:30"), uyari("y2", "C Spor", "D Spor", 2, "17:00"),
                           uyari("iy15üst", "E Spor", "F Spor", 3, "15:40"), uyari("iy15alt", "G Spor", "H Spor", 4, "15:50"),
                           uyari("ms25üst", "I Spor", "J Spor", 5, "18:00"), uyari("ms25alt", "K Spor", "L Spor", None, "19:00")])
        self.mk = {1: mk_satir(1, "1-0", (2, 0)), 2: mk_satir(2, "0-0", (0, 0)), 3: mk_satir(3, "1-1", (1, 1)),
                   4: mk_satir(4, "1-0", (1, 0)), 5: mk_satir(5, "0-0", (1, 1))}
        self.ls = C._LsGunler(); self.ls.c = {}
        for k in range(-1, 3):
            self.ls.c[datetime(2026, 12, 19).date() + timedelta(days=k)] = []

    def gonder(self, s, **kw):
        return C.canli_karne_gonder([self.gun], mk=self.mk, ls=self.ls, gonder=s, **kw)

    def test_degerlendirme_ve_mesajlar(self):
        rows = C.karne_degerlendir(self.gun, mk=self.mk, ls=self.ls)
        self.assertEqual([(r[1], r[2]) for r in rows], [("CANLI", "TUTTU"), ("CANLI", "TUTMADI"), ("IY15", "TUTTU"),
                                                        ("IY15", "TUTTU"), ("MS25", "TUTMADI"), ("MS25", "SONUÇ YOK")])
        s = Sahte(); g = self.gonder(s)
        self.assertEqual([h for h, _ in s.m], ["CANLI", "IY15", "MS25", "SONUC"])
        self.assertEqual(g, [(self.gun, "CANLI"), (self.gun, "IY15"), (self.gun, "MS25"), (self.gun, "SONUC")])
        m = dict(s.m)
        self.assertIn("A Spor - B Spor — İY 0.5 Üst", m["CANLI"]); self.assertIn("❌ Tutmadı (1)", m["CANLI"])
        self.assertIn("İsabet: 1/2 (%50)", m["CANLI"])
        self.assertIn("İsabet: 2/2 (%100)", m["IY15"]); self.assertIn("İY 1.5 Alt", m["IY15"])
        self.assertIn("⚪ Sonuç yok (1)", m["MS25"]); self.assertIn("İsabet: 0/1 (%0)", m["MS25"])
        self.assertIn("🔴 Canlı Tahmin: tuttu 1, tutmadı 1", m["SONUC"]); self.assertIn("🔥 2.5 Alt/Üst", m["SONUC"])
        self.assertNotIn("E Spor", m["CANLI"])

    def test_livescore_yedek(self):
        self.ls.c[datetime(2026, 12, 19).date()] = [{"ps": "FT", "h": "K Spor", "a": "L Spor", "tr1": "1", "tr2": "0", "th1": "0", "th2": "0"}]
        rows = C.karne_degerlendir(self.gun, mk=self.mk, ls=self.ls)
        self.assertEqual(rows[-1][2], "TUTTU")

    def test_tekrar_korumasi(self):
        s = Sahte(); self.gonder(s)
        s2 = Sahte(); g = self.gonder(s2)
        self.assertEqual(s2.m, []); self.assertEqual(g, [])
        st = json.load(open(os.path.join(_state(), f"canli_{self.gun}.json")))
        self.assertEqual(set(st["karne_telegram"]["odalar"]), {"CANLI", "IY15", "MS25", "SONUC"})
        self.assertEqual(len(st["uyarilar"]), 6)      # uyarı kayıtları korunur

    def test_basarisiz_gonderim_isaretlenmez(self):
        s = Sahte(ok=False); self.gonder(s)
        st = json.load(open(os.path.join(_state(), f"canli_{self.gun}.json")))
        self.assertNotIn("karne_telegram", st)
        s2 = Sahte(); self.gonder(s2)
        self.assertEqual(len(s2.m), 4)

    def test_dry_isaretlemez(self):
        s = Sahte(); self.gonder(s, dry=True)
        self.assertEqual(len(s.m), 4)
        st = json.load(open(os.path.join(_state(), f"canli_{self.gun}.json")))
        self.assertNotIn("karne_telegram", st)

    def test_sonucsuz_gun_bos_mesaj_yok(self):
        s = Sahte()
        C.canli_karne_gonder([self.gun], mk={}, ls=self.ls, gonder=s)
        self.assertEqual(s.m, [])

    def test_uyari_yok(self):
        gun_yaz("2026-12-12", [])
        s = Sahte(); C.canli_karne_gonder(["2026-12-12"], mk={}, ls=self.ls, gonder=s)
        self.assertEqual(s.m, [])

    def test_sabah_tetikleme(self):
        # cumartesi günü canlı; pazartesi sabah 10:45
        simdi = datetime(2026, 12, 21, 10, 45, tzinfo=TZ)
        with patch.object(C, "now", lambda: simdi), patch.object(C, "canli_karne_gonder", return_value=[]) as g:
            C.sabah_canli_karne()
            self.assertEqual(g.call_args[0][0], [self.gun])
        # pencere bitmeden (aynı gece 01:00) gönderilmez
        with patch.object(C, "now", lambda: datetime(2026, 12, 20, 1, 0, tzinfo=TZ)), patch.object(C, "canli_karne_gonder") as g:
            self.assertEqual(C.sabah_canli_karne(), []); g.assert_not_called()

    def test_run_sonuc_cagirir(self):
        with patch.object(R.S, "calistir", return_value=0), patch.object(R, "tg_modu", return_value=(False, False)), \
                patch.object(sys, "argv", ["futbol_run.py", "sonuc"]), patch.object(C, "sabah_canli_karne", return_value=[]) as g:
            self.assertEqual(R.cmd_sonuc(), 0)
            g.assert_called_once()
        with patch.object(R.S, "calistir", return_value=0), patch.object(R, "tg_modu", return_value=(False, True)), \
                patch.object(sys, "argv", ["futbol_run.py", "sonuc", "--no-telegram"]), patch.object(C, "sabah_canli_karne") as g:
            R.cmd_sonuc(); g.assert_not_called()

    def test_mk_bitmis_tarihli(self):
        cagrilar = []
        satir_a = mk_satir(101, "1-1", (2, 1)); satir_a[2], satir_a[4] = "Konyaspor", "Eyupspor"
        def sahte_http(url, ref=None, **kw):
            cagrilar.append(url)
            return {"m": [satir_a]} if "19/12/2026" in url else {"m": []}
        with patch.object(C, "http", sahte_http):
            mk = C._mk_bitmis("2026-12-19")
        self.assertTrue(any("date=19/12/2026" in u for u in cagrilar))
        self.assertTrue(any("date=20/12/2026" in u for u in cagrilar))
        self.assertIn(101, mk)
        # Livescore boşken (DPI engeli) Maçkolik tarihli kaynaktan skor çözülür
        gun_yaz("2026-12-19", [uyari("iy15üst", "Konyaspor", "Eyupspor", 101),
                               uyari("ms25üst", "Konyaspor", "Eyupspor", None)])
        with patch.object(C, "http", sahte_http):
            rows = C.karne_degerlendir("2026-12-19", ls=self.ls)
        self.assertEqual([(r[1], r[2]) for r in rows], [("IY15", "TUTTU"), ("MS25", "TUTTU")])

    def test_uzun_karne_isabet_korunur(self):
        rows = [(uyari("iy15alt", f"Takim Ev {i}", f"Takim Dep {i}", i), "IY15", "TUTTU" if i % 2 == 0 else "TUTMADI", (1, 0, 1, 0))
                for i in range(250)]
        m = C.karne_oda_mesaji("2026-12-19", "IY15", rows)
        self.assertLessEqual(len(m), 4000)
        self.assertIn("İsabet: 125/250 (%50)", m)
        self.assertIn("satır daha", m)
        self.assertIn(F.NOT, m)

    def test_karne_konsol_ve_telegram(self):
        with patch.object(C, "karne_degerlendir", return_value=[(uyari("iy15üst", "E", "F"), "IY15", "TUTTU", (1, 1, 1, 1))]), \
                patch.object(C, "canli_karne_gonder") as g, patch("builtins.print"):
            C.karne(self.gun)
            g.assert_not_called()
            C.karne(self.gun, telegram=True)
            g.assert_called_once()


class TestHataBildir(unittest.TestCase):
    def setUp(self):
        _izole()
        forum_yaz()
        for p in (H.HATA_DAMGA,):
            if os.path.exists(p):
                os.remove(p)
        for k in ("FUTBOL_HATA_CHAT_ID", "FUTBOL_CHAT_HATA", "FUTBOL_CHAT_ADMIN"):
            os.environ.pop(k, None)
        os.environ["FUTBOL_TELEGRAM"] = "1"

    def cagir(self, gorev, hata, t, kayit):
        return H.hata_bildir(gorev, hata, simdi=t, gonder=lambda c, th, m: kayit.append((c, th, m)) or True)

    def test_hedef_sonuc_varsayilan(self):
        k = []; self.assertEqual(self.cagir("futbol_run rapor", ValueError("bozuk"), 1_800_000_000, k), "gonderildi")
        self.assertEqual((k[0][0], k[0][1]), (str(CHAT), 29))
        self.assertIn("futbol_run rapor", k[0][2]); self.assertIn("TSİ", k[0][2]); self.assertIn("ValueError", k[0][2])

    def test_hedef_oncelik(self):
        d = json.load(open(H.MAP)); d["hedef"] = {"ADMIN": "555"}; json.dump(d, open(H.MAP, "w"))
        k = []; self.cagir("a", "x", 1_800_000_000, k)
        self.assertEqual(k[0][:2], ("555", None))
        os.environ["FUTBOL_HATA_CHAT_ID"] = "777"
        k = []; self.cagir("b", "x", 1_800_000_000, k)
        self.assertEqual(k[0][:2], ("777", None))

    def test_cooldown(self):
        k = []
        self.assertEqual(self.cagir("g", "aynı hata 12", 1_800_000_000, k), "gonderildi")
        self.assertEqual(self.cagir("g", "aynı hata 15", 1_800_000_000 + 3600, k), "cooldown")
        self.assertEqual(self.cagir("g2", "aynı hata 15", 1_800_000_000 + 3600, k), "gonderildi")
        self.assertEqual(self.cagir("g", "aynı hata", 1_800_000_000 + 6 * 3600 + 1, k), "gonderildi")
        self.assertEqual(len(k), 3)

    def test_gonderilemezse_damga_yok(self):
        r = H.hata_bildir("g", "h", simdi=1_800_000_000, gonder=lambda *a: False)
        self.assertEqual(r, "gonderilemedi")
        k = []; self.assertEqual(self.cagir("g", "h", 1_800_000_010, k), "gonderildi")

    def test_token_sizmaz(self):
        tok = "123456789:AAH" + "x" * 30
        os.environ["FUTBOL_TELEGRAM_BOT_TOKEN"] = tok
        try:
            k = []
            e = RuntimeError(f"url https://api.telegram.org/bot{tok}/sendMessage chat -1009876543210 token={tok} password: abc123\nTraceback (most recent call last): gizli")
            self.cagir("futbol_canli dongu", e, 1_800_000_000, k)
            m = k[0][2]
            for gizli in (tok, "AAH" + "x" * 30, "-1009876543210", "abc123", "most recent"):
                self.assertNotIn(gizli, m)
            log = open(H.HATA_LOG, encoding="utf-8").read()
            self.assertNotIn(tok, log)
        finally:
            os.environ.pop("FUTBOL_TELEGRAM_BOT_TOKEN", None)

    def test_cli_yakalanmayan_hata(self):
        with patch.object(R, "cmd_kapsam", side_effect=KeyError("pat")), patch.object(sys, "argv", ["futbol_run.py", "kapsam"]), \
                patch.object(H, "hata_bildir", return_value="gonderildi") as h:
            with self.assertRaises(KeyError):
                R._cli()
            h.assert_called_once()
            self.assertEqual(h.call_args[0][0], "futbol_run kapsam")

    def test_sifir_mac(self):
        with patch.object(H, "hata_bildir") as h:
            R._sifir_mac_bildir("futbol_run gunluk10", ["2026-12-19"])
            h.assert_called_once()
            self.assertIn("0 maç", h.call_args[0][1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
