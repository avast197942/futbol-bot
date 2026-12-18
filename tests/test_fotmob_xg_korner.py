"""FotMob İY korner karnesi ve xG bilgi satırı birim testleri. Ağ kullanmaz."""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import futbol_fotmob as FM
import futbol_run as R
import futbol_sonuc as S


def _wrap_next_data(page_props):
    blob = json.dumps({"props": {"pageProps": page_props}})
    return f'<html><head><script id="__NEXT_DATA__" type="application/json">{blob}</script></head></html>'


def _match_props(ft, fh, sh):
    periods = {}
    for k, v in (("All", ft), ("FirstHalf", fh), ("SecondHalf", sh)):
        if v is not None:
            periods[k] = {"stats": [{"title": "Top stats", "stats": [{"title": "Corners", "key": "corners", "stats": v}]}]}
    return {"content": {"stats": {"Periods": periods}}}


class TestFotmobParsing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._old_cache = FM.CACHE_DIR
        FM.CACHE_DIR = os.path.join(self.tmp, "fotmob_web")
        FM.reset_state()

    def tearDown(self):
        FM.CACHE_DIR = self._old_cache
        FM.reset_state()

    def test_parse_next_data_valid_and_invalid(self):
        html = _wrap_next_data({"hello": 1})
        self.assertEqual(FM._parse_next_data(html), {"hello": 1})
        self.assertIsNone(FM._parse_next_data("<html>no script</html>"))
        self.assertIsNone(FM._parse_next_data('<script id="__NEXT_DATA__">{bad</script>'))
        self.assertIsNone(FM._parse_next_data(""))

    def test_extract_match_corners_validation(self):
        # 1H + 2H == FT -> geçerli
        pp_ok = _match_props([5, 12], [1, 5], [4, 7])
        self.assertEqual(FM._extract_match_corners(pp_ok), (1, 5))

        # 1H + 2H != FT -> reddedilir
        pp_bad = _match_props([5, 12], [1, 5], [3, 7])
        self.assertIsNone(FM._extract_match_corners(pp_bad))

        # SecondHalf yok ama 1H <= FT -> geçerli
        pp_no_sh = _match_props([5, 4], [2, 1], None)
        self.assertEqual(FM._extract_match_corners(pp_no_sh), (2, 1))

        # SecondHalf yok ve 1H > FT -> reddedilir
        pp_over = _match_props([1, 4], [2, 1], None)
        self.assertIsNone(FM._extract_match_corners(pp_over))

        # FirstHalf eksik -> None
        pp_no_fh = _match_props([5, 4], None, [3, 2])
        self.assertIsNone(FM._extract_match_corners(pp_no_fh))

    def test_mac_iy_korner_end_to_end_and_cache(self):
        lg_html = _wrap_next_data({
            "fixtures": {
                "allMatches": [
                    {
                        "id": 5904840,
                        "home": {"name": "Kasımpaşa"},
                        "away": {"name": "Fenerbahçe"},
                        "status": {"utcTime": "2026-12-18T17:00:00Z", "finished": True, "cancelled": False},
                        "pageUrl": "/matches/kasimpasa-vs-fenerbahce/abc#5904840",
                    }
                ]
            },
            "stats": {},
        })
        md_html = _wrap_next_data(_match_props([5, 12], [1, 5], [4, 7]))

        calls = []

        def fake_http(url, timeout=12):
            calls.append(url)
            if "/leagues/71/overview" in url:
                return lg_html
            if "/matches/kasimpasa-vs-fenerbahce/abc" in url:
                return md_html
            return None

        with patch.object(FM, "_http_text", side_effect=fake_http):
            res1 = FM.mac_iy_korner("TUR1", "Kasımpaşa", "Fenerbahçe", "2026-12-18")
            self.assertEqual(res1, (1, 5))
            self.assertEqual(len(calls), 2)

            # Bellek sıfırlansa bile disk önbelleğinden okunur (0 yeni HTTP)
            FM.reset_state()
            res2 = FM.mac_iy_korner("TUR1", "Kasımpaşa", "Fenerbahçe", "2026-12-18")
            self.assertEqual(res2, (1, 5))
            self.assertEqual(len(calls), 2)

    def test_takim_xg_ozeti_supported_and_unsupported(self):
        lg_html_xg = _wrap_next_data({
            "fixtures": {"allMatches": []},
            "stats": {
                "teams": [
                    "https://data.fotmob.com/stats/71/season/999/expected_goals_team.json",
                    "https://data.fotmob.com/stats/71/season/999/expected_goals_conceded_team.json",
                ]
            },
        })
        xg_json = json.dumps({
            "TopLists": [{
                "StatList": [
                    {"ParticipantName": "Fenerbahçe", "StatValue": 34.0, "MatchesPlayed": 16},
                    {"ParticipantName": "Beşiktaş", "StatValue": 30.0, "MatchesPlayed": 15},
                ]
            }]
        })
        xga_json = json.dumps({
            "TopLists": [{
                "StatList": [
                    {"ParticipantName": "Fenerbahçe", "StatValue": 16.0, "MatchesPlayed": 16},
                    {"ParticipantName": "Beşiktaş", "StatValue": 13.5, "MatchesPlayed": 15},
                ]
            }]
        })
        lg_html_no_xg = _wrap_next_data({"fixtures": {"allMatches": []}, "stats": {}})

        def fake_http(url, timeout=12):
            if "/leagues/71/overview" in url:
                return lg_html_xg
            if url.endswith("expected_goals_team.json"):
                return xg_json
            if url.endswith("expected_goals_conceded_team.json"):
                return xga_json
            if "/leagues/165/overview" in url:
                return lg_html_no_xg
            return None

        with patch.object(FM, "_http_text", side_effect=fake_http):
            oz = FM.takim_xg_ozeti("TUR1", "Fenerbahçe", "Beşiktaş")
            self.assertIsNotNone(oz)
            self.assertAlmostEqual(oz["ev_xg"], 2.12, places=2)
            self.assertAlmostEqual(oz["ev_xga"], 1.00, places=2)
            self.assertAlmostEqual(oz["dep_xg"], 2.00, places=2)
            self.assertAlmostEqual(oz["dep_xga"], 0.90, places=2)
            self.assertIn("📊 xG (FotMob):", oz["satir"])
            self.assertIn("2,12/1,00", oz["satir"])

            # Desteklenmeyen alt lig (TUR2, xG bağlantısı yok) -> None
            self.assertIsNone(FM.takim_xg_ozeti("TUR2", "Bursaspor", "Ümraniyespor"))

    def test_error_tolerance_and_circuit_breaker(self):
        with patch.object(FM.F, "http", side_effect=RuntimeError("403 blocked")):
            for _ in range(FM.MAX_FAIL + 3):
                self.assertIsNone(FM._http_text("https://www.fotmob.com/leagues/47/overview"))
            self.assertEqual(FM._FAIL["n"], FM.MAX_FAIL)
            # Çökmeden None döner
            self.assertIsNone(FM.mac_iy_korner("ENG1", "Arsenal", "Chelsea", "2026-12-18"))
            self.assertIsNone(FM.takim_xg_ozeti("ENG1", "Arsenal", "Chelsea"))


class TestSonucIyKornerAndCardXg(unittest.TestCase):
    def test_iykorner_pazar_sonuclari(self):
        ft = lambda hh, ha, fh, fa: {"durum": "FT", "hh": hh, "ha": ha, "fh": fh, "fa": fa}
        batch = {
            "tur": "gunluk",
            "gunler": ["2026-12-18"],
            "maclar": {
                "m1": {
                    "tarih": "2026-12-18", "saat": "20:00", "lig": "TUR1",
                    "ev": "Kasımpaşa", "dep": "Fenerbahçe", "gunluk": True,
                    "kor_iy_oneri": "3.5 ÜST", "sonuc": ft(0, 0, 0, 0),
                },
                "m2": {
                    "tarih": "2026-12-18", "saat": "21:00", "lig": "TUR1",
                    "ev": "Amed Sportif", "dep": "Göztepe", "gunluk": True,
                    "kor_iy_oneri": "4.5 ALT", "sonuc": ft(2, 0, 3, 0),
                },
                "m3": {
                    "tarih": "2026-12-18", "saat": "22:00", "lig": "TUR1",
                    "ev": "PasTakim", "dep": "Diger", "gunluk": True,
                    "kor_iy_oneri": "pas (net sinyal yok)", "sonuc": ft(1, 0, 1, 0),
                },
                "m4": {
                    "tarih": "2026-12-18", "saat": "22:30", "lig": "TUR2",
                    "ev": "VerisizEv", "dep": "VerisizDep", "gunluk": True,
                    "kor_iy_oneri": "3.5 ÜST", "sonuc": ft(0, 0, 1, 0),
                },
            },
        }

        def fake_iy_korner(lig, ev, dep, tarih):
            if ev == "Kasımpaşa":
                return (1, 5)  # toplam 6 > 3.5 -> TUTTU
            if ev == "Amed Sportif":
                return (3, 2)  # toplam 5 < 4.5 değil -> TUTMADI
            return None        # sonuç yok

        with patch.object(FM, "mac_iy_korner", side_effect=fake_iy_korner):
            msg = S.pazar_sonuc_mesaji(batch, "G2026-12-18", "IYKORNER")
            self.assertIsNotNone(msg)
            self.assertIn("🚩 İ.Y Korner Tahmini — sonuç tutarlılığı", msg)
            self.assertIn("✅ Tutan (1):", msg)
            self.assertIn("Kasımpaşa - Fenerbahçe — İY Korner 3.5 ÜST (gerçek İY korner 6 (1-5))", msg)
            self.assertIn("❌ Tutmayan (1):", msg)
            self.assertIn("Amed Sportif - Göztepe — İY Korner 4.5 ALT (gerçek İY korner 5 (3-2))", msg)
            self.assertIn("⚪ Sonuç yok (1):", msg)
            self.assertIn("VerisizEv - VerisizDep", msg)
            self.assertNotIn("PasTakim", msg)
            self.assertIn("📈 Tutarlılık: 1/2 (%50), 1 sonuç yok", msg)
            # Sonuç kaydına önbelleklendiğini doğrula
            self.assertEqual(batch["maclar"]["m1"]["sonuc"]["iy_korner"], 6)
            self.assertEqual(batch["maclar"]["m1"]["sonuc"]["iy_korner_par"], [1, 5])

    def test_iykorner_all_missing_returns_none(self):
        batch = {
            "tur": "gunluk",
            "gunler": ["2026-12-18"],
            "maclar": {
                "m1": {
                    "tarih": "2026-12-18", "saat": "20:00", "lig": "TUR1",
                    "ev": "A", "dep": "B", "gunluk": True,
                    "kor_iy_oneri": "3.5 ÜST", "sonuc": {"durum": "FT", "hh": 0, "ha": 0, "fh": 0, "fa": 0},
                }
            },
        }
        with patch.object(FM, "mac_iy_korner", return_value=None):
            self.assertIsNone(S.pazar_sonuc_mesaji(batch, "G", "IYKORNER"))

    def test_card_xg_info_line_does_not_alter_math(self):
        rec = {
            "lig": "TUR1", "ev": "Fenerbahçe", "dep": "Beşiktaş",
            "tarih": "2026-12-19", "saat": "19:00", "_g10_gun": "2026-12-19",
            "p": 0.72, "guven": "Yüksek", "ev_o05": 8, "n_ev": 10, "dep_o05": 7, "n_dep": 10, "lam_ev": 0.85, "lam_dep": 0.55, "lig_o05": 0.68, "s20_ev_g": (1.1, 0.4), "s20_dep_g": (0.9, 0.5),
            "s20_ev": (15, 20, 1.1, 0.4), "s20_dep": (14, 20, 0.9, 0.5),
            "ms": {"1": 0.55, "X": 0.25, "2": 0.20},
            "msu": {"0.5": 0.95, "1.5": 0.80, "2.5": 0.58, "3.5": 0.35, "oneri": "2.5 ÜST", "oneri_p": 0.58},
            "kg": {"p": 0.56}, "combo": [("1/1", 0.32), ("X/1", 0.20), ("1/X", 0.10)],
            "korner": {"yok": "test"},
        }
        lines_no_xg = R.g10_satirlar(1, rec, "ÜST", 0.72)
        self.assertFalse(any("xG (FotMob)" in x for x in lines_no_xg))

        rec["xg"] = {"satir": FM.format_xg_satir(2.13, 1.00, 2.00, 0.90)}
        lines_with_xg = R.g10_satirlar(1, rec, "ÜST", 0.72)
        self.assertTrue(any("📊 xG (FotMob): Ev 2,13/1,00 · Dep 2,00/0,90" in x for x in lines_with_xg))
        # İlk satır ve olasılık/öneri satırları birebir aynı
        self.assertEqual(lines_no_xg[:6], lines_with_xg[:6])

        tg_txt = R._tg_satir(1, rec)
        self.assertIn("📊 xG (FotMob): Ev 2,13/1,00 · Dep 2,00/0,90", tg_txt)


if __name__ == "__main__":
    unittest.main()
