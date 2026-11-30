# Geriye dönük test (backtest) — 2024-08-01 – 2026-11-23

Hazırlanma: 25.11.2026 11:39 TSİ. Sessiz çalışma; canlı sisteme ve Telegram'a dokunulmadı. Her maç yalnızca kendi gününden ÖNCEKİ veriyle, günlük/hafta sonu listelerinin kullandığı modelle (futbol_lib.analyze_match; lig ortalamaları haftalık as-of) tahmin edildi. Korner: futbol_korner.korner_hesap (yalnız önceki maçlar). Sonuçlar: aynı geçmiş veri (football-data.co.uk, ESPN, FotMob, Livescore önbelleği).

**Dikkat (dürüstlük):** İY 0,5 olasılığındaki kalibrasyon eşlemesi 2026-01-20 – 2026-11-15 maçlarıyla eğitildi; bu dönemde İY 0,5 sonuçları kalibrasyon açısından örneklem-içidir. Bu yüzden İY 0,5 için 2024/25 sezonu (örneklem-dışı) ayrıca verildi. SS botunun Maçkolik tabanlı modeli istek sınırı (HTTP 429) nedeniyle toplu test edilemedi; ancak İY 0,5/KG/MS gol mantığı aynı ailedendir. İY korner gerçek sonucu hiçbir ücretsiz kaynakta olmadığından yalnız MS korner sınandı.

## 1) Kapsam
- Tahmin edilen maç: **53912** (103 lig). Korner sınanan maç: 14108.

## 2) İY 0,5 Üst
- Maç 53039; gerçekleşen ort. %71,0; Brier 0,2038 (her maça sabit genel ortalama deseydik 0,2058; düşük = iyi).
- Bot yönü ÜST (p ≥ %50): 53037 maç, isabet %71,0. ALT önerisi: 2 maç, isabet %0,0.

**Kalibrasyon (tüm dönem):**
| Tahmin aralığı | Maç | Ort. tahmin | Gerçekleşen | Fark |
|---|---|---|---|---|
| %50–%55 | 384 | %53,8 | %55,7 | +1,9 puan |
| %55–%60 | 1267 | %57,2 | %56,2 | -1,1 puan |
| %60–%65 | 1472 | %62,8 | %62,6 | -0,2 puan |
| %65–%70 | 13309 | %69,1 | %67,9 | -1,2 puan |
| %70–%75 | 26874 | %72,5 | %71,9 | -0,6 puan |
| %75–%80 | 9598 | %76,9 | %76,5 | -0,4 puan |
| %80–%85 | 132 | %80,8 | %83,3 | +2,5 puan |

**Kalibrasyon (örneklem-dışı, 2024-08-01 – 2026-01-20):**
| Tahmin aralığı | Maç | Ort. tahmin | Gerçekleşen | Fark |
|---|---|---|---|---|
| %50–%55 | 217 | %53,8 | %57,6 | +3,8 puan |
| %55–%60 | 717 | %57,3 | %55,2 | -2,1 puan |
| %60–%65 | 944 | %62,9 | %61,4 | -1,4 puan |
| %65–%70 | 8605 | %69,0 | %67,3 | -1,7 puan |
| %70–%75 | 16449 | %72,5 | %72,1 | -0,4 puan |
| %75–%80 | 5923 | %76,9 | %76,6 | -0,3 puan |
| %80–%85 | 99 | %80,9 | %84,8 | +4,0 puan |

- En yüksek %10 dilim: gerçekleşen %77,4 (genel %71,0).

## 3) MS sonucu (1/X/2)
- Maç 53912; en olası sonuç önerisinin isabeti %46,6 (her zaman 'ev sahibi' demek: %43,7).

**Kalibrasyon — MS 1:**
| Tahmin aralığı | Maç | Ort. tahmin | Gerçekleşen | Fark |
|---|---|---|---|---|
| %15–%20 | 62 | %18,4 | %12,9 | -5,5 puan |
| %20–%25 | 551 | %23,2 | %15,1 | -8,2 puan |
| %25–%30 | 1994 | %27,8 | %21,7 | -6,1 puan |
| %30–%35 | 3610 | %32,7 | %31,1 | -1,7 puan |
| %35–%40 | 7929 | %37,9 | %35,7 | -2,2 puan |
| %40–%45 | 10777 | %42,7 | %40,6 | -2,1 puan |
| %45–%50 | 17627 | %47,0 | %46,3 | -0,6 puan |
| %50–%55 | 6093 | %52,3 | %51,6 | -0,7 puan |
| %55–%60 | 3856 | %57,2 | %61,3 | +4,1 puan |
| %60–%70 | 1410 | %62,6 | %71,2 | +8,6 puan |

**Kalibrasyon — MS X:**
| Tahmin aralığı | Maç | Ort. tahmin | Gerçekleşen | Fark |
|---|---|---|---|---|
| %0–%15 | 127 | %12,9 | %21,3 | +8,4 puan |
| %15–%20 | 3866 | %19,0 | %19,8 | +0,8 puan |
| %20–%25 | 32202 | %22,5 | %25,1 | +2,6 puan |
| %25–%30 | 13236 | %27,2 | %27,0 | -0,1 puan |
| %30–%35 | 4087 | %31,5 | %29,6 | -1,9 puan |
| %35–%40 | 369 | %36,6 | %30,6 | -5,9 puan |

**Kalibrasyon — MS 2:**
| Tahmin aralığı | Maç | Ort. tahmin | Gerçekleşen | Fark |
|---|---|---|---|---|
| %0–%15 | 586 | %13,6 | %13,0 | -0,7 puan |
| %15–%20 | 3198 | %17,8 | %18,4 | +0,7 puan |
| %20–%25 | 6707 | %22,8 | %20,8 | -2,0 puan |
| %25–%30 | 11663 | %27,6 | %25,4 | -2,2 puan |
| %30–%35 | 18468 | %32,2 | %31,2 | -1,1 puan |
| %35–%40 | 7286 | %37,2 | %38,4 | +1,2 puan |
| %40–%45 | 2712 | %42,3 | %42,6 | +0,3 puan |
| %45–%50 | 1970 | %47,4 | %50,4 | +3,0 puan |
| %50–%55 | 1063 | %51,9 | %62,2 | +10,3 puan |
| %55–%60 | 229 | %56,8 | %71,6 | +14,8 puan |
| %60–%70 | 30 | %61,4 | %80,0 | +18,6 puan |

**Öneri olasılığına göre isabet:**
| Öneri olasılığı | Öneri sayısı | Tutan | İsabet | Ort. tahmin |
|---|---|---|---|---|
| %0–%40 | 8271 | 3147 | %38,0 | %38,2 |
| %40–%45 | 13359 | 5462 | %40,9 | %42,6 |
| %45–%50 | 19598 | 9164 | %46,8 | %47,0 |
| %50–%55 | 7156 | 3808 | %53,2 | %52,3 |
| %55–%60 | 4085 | 2528 | %61,9 | %57,2 |
| %60–%65 | 1219 | 844 | %69,2 | %61,9 |
| %65–%70 | 221 | 184 | %83,3 | %66,2 |
| %70–%100 | 3 | 3 | %100,0 | %70,9 |

## 4) KG (karşılıklı gol)
- Maç 53912; gerçekleşen KG VAR %52,5; Brier 0,2467 (sabit ortalama 0,2494).

**Kalibrasyon (KG VAR olasılığı):**
| Tahmin aralığı | Maç | Ort. tahmin | Gerçekleşen | Fark |
|---|---|---|---|---|
| %30–%40 | 1440 | %37,9 | %38,6 | +0,7 puan |
| %40–%50 | 17043 | %46,8 | %47,6 | +0,9 puan |
| %50–%55 | 20238 | %52,4 | %53,3 | +0,9 puan |
| %55–%60 | 11757 | %57,1 | %57,3 | +0,1 puan |
| %60–%65 | 3102 | %61,6 | %62,2 | +0,6 puan |
| %65–%70 | 326 | %66,6 | %65,6 | -1,0 puan |

**Öneri (KG VAR/YOK) olasılığına göre isabet:**
| Öneri olasılığı | Öneri sayısı | Tutan | İsabet | Ort. tahmin |
|---|---|---|---|---|
| %50–%55 | 33177 | 17393 | %52,4 | %52,3 |
| %55–%60 | 15857 | 9046 | %57,0 | %57,1 |
| %60–%65 | 4477 | 2769 | %61,8 | %61,7 |
| %65–%70 | 395 | 259 | %65,6 | %66,5 |
| %70–%100 | 6 | 4 | %66,7 | %70,5 |

## 5) MS 2.5 Üst (ve bot'un MS gol önerisi)
- Maç 53912; gerçekleşen 2.5Ü %51,0; Brier 0,2445 (sabit ortalama 0,2499).

**Kalibrasyon (2.5 Üst olasılığı):**
| Tahmin aralığı | Maç | Ort. tahmin | Gerçekleşen | Fark |
|---|---|---|---|---|
| %0–%30 | 515 | %28,7 | %31,1 | +2,4 puan |
| %30–%40 | 4745 | %36,1 | %36,5 | +0,5 puan |
| %40–%50 | 23526 | %45,9 | %47,6 | +1,7 puan |
| %50–%55 | 12451 | %52,4 | %54,3 | +1,9 puan |
| %55–%60 | 8705 | %57,3 | %58,2 | +0,9 puan |
| %60–%65 | 3256 | %61,8 | %63,9 | +2,0 puan |
| %65–%70 | 625 | %66,8 | %71,2 | +4,4 puan |
| %70–%75 | 80 | %71,9 | %58,8 | -13,1 puan |

**Bot'un MS gol önerisi (0.5–3.5 Üst/Alt) olasılığına göre isabet:**
| Öneri olasılığı | Öneri sayısı | Tutan | İsabet | Ort. tahmin |
|---|---|---|---|---|
| %60–%70 | 12819 | 8712 | %68,0 | %67,1 |
| %70–%75 | 18313 | 13431 | %73,3 | %72,5 |
| %75–%80 | 16250 | 12714 | %78,2 | %77,4 |
| %80–%85 | 6403 | 5289 | %82,6 | %81,6 |
| %85–%90 | 127 | 113 | %89,0 | %85,5 |
- 'MS 1.5 ÜST' önerisi: 49329 maç, isabet %75,5 — her maça verseydik %74,7 (fark +0,8 puan)
- 'MS 2.5 ALT' önerisi: 3869 maç, isabet %64,7 — her maça verseydik %49,0 (fark +15,8 puan)
- 'MS 2.5 ÜST' önerisi: 714 maç, isabet %69,9 — her maça verseydik %51,0 (fark +18,9 puan)

## 6) Korner (MS toplam)
- Maç 14108; ort. beklenen 9,79, gerçekleşen 9,74; ortalama mutlak hata 2,69 (her maça sabit ortalama deseydik 2,71).

**Kalibrasyon — 8.5 Üst:**
| Tahmin aralığı | Maç | Ort. tahmin | Gerçekleşen | Fark |
|---|---|---|---|---|
| %40–%50 | 479 | %47,4 | %49,7 | +2,2 puan |
| %50–%55 | 1419 | %52,9 | %55,7 | +2,7 puan |
| %55–%60 | 3142 | %57,7 | %57,5 | -0,1 puan |
| %60–%65 | 3863 | %62,4 | %60,9 | -1,5 puan |
| %65–%70 | 3313 | %67,4 | %66,0 | -1,4 puan |
| %70–%75 | 1543 | %72,0 | %70,7 | -1,3 puan |
| %75–%80 | 328 | %76,6 | %73,8 | -2,8 puan |

**Kalibrasyon — 9.5 Üst:**
| Tahmin aralığı | Maç | Ort. tahmin | Gerçekleşen | Fark |
|---|---|---|---|---|
| %30–%40 | 909 | %37,0 | %42,7 | +5,6 puan |
| %40–%50 | 5643 | %45,7 | %46,2 | +0,5 puan |
| %50–%55 | 3519 | %52,4 | %51,0 | -1,4 puan |
| %55–%60 | 2648 | %57,2 | %55,4 | -1,8 puan |
| %60–%65 | 1091 | %61,9 | %59,8 | -2,2 puan |
| %65–%70 | 261 | %66,7 | %65,5 | -1,2 puan |

**Kalibrasyon — 10.5 Üst:**
| Tahmin aralığı | Maç | Ort. tahmin | Gerçekleşen | Fark |
|---|---|---|---|---|
| %0–%30 | 1222 | %27,0 | %30,8 | +3,7 puan |
| %30–%40 | 6528 | %35,5 | %35,5 | +0,0 puan |
| %40–%50 | 5432 | %44,2 | %42,4 | -1,8 puan |
| %50–%55 | 751 | %51,9 | %50,6 | -1,3 puan |
| %55–%60 | 154 | %56,9 | %56,5 | -0,4 puan |

**Korner önerisi (eşik %60) olasılığına göre isabet** — öneri verilen 14107 / 14108 maç:
| Öneri olasılığı | Öneri sayısı | Tutan | İsabet | Ort. tahmin |
|---|---|---|---|---|
| %60–%62 | 452 | 285 | %63,1 | %61,6 |
| %62–%65 | 4435 | 2793 | %63,0 | %63,5 |
| %65–%68 | 4002 | 2651 | %66,2 | %66,4 |
| %68–%70 | 2065 | 1351 | %65,4 | %68,9 |
| %70–%75 | 2559 | 1790 | %69,9 | %71,9 |
| %75–%100 | 594 | 428 | %72,1 | %76,9 |
- '10.5 ALT' önerisi: 6428 maç, isabet %66,0 — aynı seçeneği HER maça verseydik %61,2 (fark +4,8 puan)
- '8.5 ÜST' önerisi: 7679 maç, isabet %65,8 — aynı seçeneği HER maça verseydik %61,8 (fark +4,0 puan)

## 7) Lig bazlı isabet (en az 150 maç)
| Lig | Maç | İY 0,5 yön | MS 1/X/2 | KG öneri | MS gol öneri | Korner öneri |
|---|---|---|---|---|---|---|
| Slovenya Prva Liga | 364 | %82 (350) | %51 (364) | %53 (364) | %79 (364) | - |
| İzlanda Besta deildin | 391 | %81 (390) | %50 (391) | %67 (391) | %76 (391) | - |
| İsviçre Challenge League | 386 | %80 (366) | %45 (386) | %59 (386) | %82 (386) | - |
| İzlanda 1. Deild | 286 | %80 (282) | %48 (286) | %65 (286) | %71 (286) | - |
| Hollanda Eerste Divisie | 920 | %79 (913) | %48 (920) | %59 (920) | %82 (920) | - |
| Hollanda Eredivisie | 720 | %78 (720) | %50 (720) | %61 (720) | %84 (720) | %69 (635) |
| Norveç Eliteserien | 567 | %77 (564) | %53 (567) | %56 (567) | %81 (567) | - |
| İskoçya Premiership | 531 | %77 (531) | %54 (531) | %55 (531) | %79 (531) | %74 (511) |
| Almanya Bundesliga | 693 | %77 (692) | %48 (693) | %59 (693) | %82 (693) | %62 (544) |
| Galler Cymru Premier | 416 | %77 (389) | %49 (416) | %56 (416) | %76 (416) | - |
| Norveç 1. Division (OBOS) | 591 | %76 (591) | %46 (591) | %63 (591) | %85 (591) | - |
| Ermenistan Premier League | 325 | %76 (306) | %57 (325) | %56 (325) | %78 (325) | - |
| Moldova Super Liga | 232 | %76 (215) | %62 (232) | %58 (232) | %78 (232) | - |
| Romanya Liga II | 509 | %76 (479) | %49 (509) | %50 (509) | %71 (509) | - |
| İsviçre Super League | 335 | %76 (333) | %45 (335) | %64 (335) | %83 (335) | - |
| Türkiye 1. Lig | 755 | %75 (715) | %49 (755) | %54 (755) | %77 (755) | - |
| Belçika Challenger Pro League | 491 | %75 (483) | %49 (491) | %57 (491) | %78 (491) | - |
| Almanya 3. Lig | 763 | %75 (763) | %44 (763) | %62 (763) | %81 (763) | - |
| Polonya I Liga | 623 | %75 (598) | %43 (623) | %58 (623) | %79 (623) | - |
| Danimarka Superliga | 463 | %75 (462) | %47 (463) | %61 (463) | %83 (463) | - |
| Slovakya 2. Liga | 403 | %75 (392) | %49 (403) | %58 (403) | %77 (403) | - |
| Finlandiya Ykkösliiga | 300 | %75 (295) | %43 (300) | %59 (300) | %80 (300) | - |
| Letonya Virsliga | 406 | %74 (403) | %60 (406) | %54 (406) | %77 (406) | - |
| Çekya 2. Liga (FNL) | 514 | %74 (498) | %44 (514) | %54 (514) | %75 (514) | - |
| Avustralya A-League | 349 | %74 (347) | %40 (349) | %62 (349) | %80 (349) | - |
| Kuzey İrlanda Premiership | 528 | %74 (506) | %51 (528) | %52 (528) | %77 (528) | - |
| Lüksemburg National Division | 491 | %74 (470) | %54 (491) | %48 (491) | %77 (491) | - |
| Hırvatistan HNL | 408 | %74 (408) | %50 (408) | %51 (408) | %74 (408) | - |
| Avusturya 2. Liga | 487 | %73 (487) | %45 (487) | %55 (487) | %79 (487) | - |
| Danimarka 1. Division | 397 | %73 (397) | %40 (397) | %55 (397) | %77 (397) | - |
| Türkiye Süper Lig | 731 | %73 (730) | %52 (731) | %55 (731) | %77 (731) | %64 (637) |
| Kazakistan Premier League | 439 | %73 (424) | %54 (439) | %52 (439) | %74 (439) | - |
| UEFA Şampiyonlar Ligi | 171 | %73 (171) | %50 (171) | %63 (171) | %83 (171) | - |
| Belçika Pro League | 714 | %73 (713) | %47 (714) | %54 (714) | %77 (714) | %65 (653) |
| Fransa Ligue 1 | 702 | %73 (702) | %53 (702) | %54 (702) | %78 (702) | %64 (674) |
| Avusturya Bundesliga | 468 | %73 (466) | %46 (468) | %56 (468) | %79 (468) | - |
| Almanya 2. Bundesliga | 711 | %73 (711) | %44 (711) | %59 (711) | %80 (711) | %67 (540) |
| İngiltere Premier League | 860 | %73 (860) | %46 (860) | %56 (860) | %80 (860) | %67 (801) |
| Çekya 1. Liga | 633 | %73 (633) | %50 (633) | %48 (633) | %75 (633) | - |
| İskoçya League One | 434 | %73 (434) | %39 (434) | %52 (434) | %78 (434) | %61 (353) |
| Polonya Ekstraklasa | 718 | %73 (718) | %46 (718) | %58 (718) | %77 (718) | - |
| İrlanda Premier Division | 419 | %73 (419) | %40 (419) | %48 (419) | %74 (419) | - |
| İsrail Liga Leumit | 634 | %73 (604) | %42 (634) | %55 (634) | %76 (634) | - |
| Bulgaristan Vtora Liga | 668 | %72 (613) | %46 (668) | %57 (668) | %69 (668) | - |
| İngiltere National League | 1196 | %72 (1196) | %44 (1196) | %58 (1196) | %79 (1196) | - |
| Litvanya A Lyga | 394 | %72 (375) | %47 (394) | %49 (394) | %74 (394) | - |
| İrlanda First Division | 430 | %72 (418) | %47 (430) | %53 (430) | %77 (430) | - |
| Kıbrıs 2. Division | 393 | %72 (371) | %46 (393) | %51 (393) | %75 (393) | - |
| Belarus Premier League | 536 | %72 (512) | %49 (536) | %55 (536) | %70 (536) | - |
| İskoçya League Two | 414 | %72 (414) | %46 (414) | %52 (414) | %79 (414) | %60 (396) |
| Kıbrıs 1. Division | 191 | %72 (184) | %48 (191) | %50 (191) | %77 (191) | - |
| Arnavutluk Kategoria Superiore | 374 | %72 (346) | %41 (374) | %50 (374) | %66 (374) | - |
| İsrail Ligat ha'Al | 550 | %72 (532) | %49 (550) | %54 (550) | %77 (550) | - |
| Finlandiya Veikkausliiga | 252 | %71 (252) | %46 (252) | %61 (252) | %80 (252) | - |
| İtalya Serie B | 742 | %71 (742) | %41 (742) | %55 (742) | %75 (742) | %66 (645) |
| Azerbaycan Premier League | 387 | %71 (359) | %52 (387) | %52 (387) | %69 (387) | - |
| Gürcistan Erovnuli Liga | 370 | %71 (355) | %50 (370) | %52 (370) | %75 (370) | - |
| Kuzey Makedonya 1. Liga | 398 | %71 (355) | %46 (398) | %56 (398) | %71 (398) | - |
| Brezilya Série A | 930 | %71 (929) | %49 (930) | %49 (930) | %74 (930) | - |
| Macaristan NB II | 441 | %71 (423) | %48 (441) | %47 (441) | %80 (441) | - |
| İngiltere Championship | 1268 | %71 (1268) | %44 (1268) | %54 (1268) | %74 (1268) | %67 (1151) |
| Yunanistan Super League | 506 | %70 (506) | %53 (506) | %52 (506) | %74 (506) | %72 (395) |
| İskoçya Championship | 433 | %70 (433) | %42 (433) | %53 (433) | %72 (433) | %62 (264) |
| Rusya Premier Liga | 542 | %70 (540) | %50 (542) | %53 (542) | %76 (542) | - |
| Portekiz Liga Portugal 2 | 632 | %70 (617) | %40 (632) | %47 (632) | %70 (632) | - |
| Güney Kore K League 2 | 542 | %70 (511) | %42 (542) | %53 (542) | %72 (542) | - |
| Portekiz Primeira Liga | 694 | %69 (694) | %54 (694) | %47 (694) | %74 (694) | %65 (641) |
| İsveç Allsvenskan | 549 | %69 (544) | %46 (549) | %54 (549) | %77 (549) | - |
| İngiltere League One | 1222 | %69 (1222) | %45 (1222) | %56 (1222) | %73 (1222) | %65 (1070) |
| Macaristan NB I | 411 | %69 (411) | %48 (411) | %58 (411) | %78 (411) | - |
| Japonya J3 League | 683 | %69 (655) | %47 (683) | %55 (683) | %70 (683) | - |
| Japonya J2 League | 925 | %69 (925) | %44 (925) | %52 (925) | %69 (925) | - |
| Fransa Ligue 3 (eski National) | 572 | %69 (572) | %38 (572) | %49 (572) | %71 (572) | - |
| İspanya Primera RFEF | 1532 | %69 (1416) | %45 (1532) | %51 (1532) | %69 (1532) | - |
| İspanya La Liga | 879 | %68 (879) | %49 (879) | %54 (879) | %75 (879) | %64 (805) |
| Romanya Liga 1 | 446 | %68 (446) | %43 (446) | %52 (446) | %72 (446) | - |
| Fransa Ligue 2 | 719 | %68 (719) | %41 (719) | %53 (719) | %70 (719) | %67 (563) |
| Bulgaristan Parva Liga | 668 | %67 (667) | %47 (668) | %55 (668) | %69 (668) | - |
| İspanya La Liga 2 (Segunda) | 1075 | %67 (1075) | %45 (1075) | %52 (1075) | %70 (1075) | %66 (911) |
| İtalya Serie A | 870 | %67 (870) | %50 (870) | %50 (870) | %74 (870) | %69 (811) |
| Karadağ 1. CFL | 398 | %67 (375) | %45 (398) | %51 (398) | %68 (398) | - |
| İngiltere League Two | 1263 | %67 (1263) | %44 (1263) | %52 (1263) | %72 (1263) | %65 (1107) |
| Ukrayna Premier Liha | 471 | %66 (470) | %49 (471) | %57 (471) | %72 (471) | - |
| Brezilya Série B | 889 | %65 (879) | %48 (889) | %53 (889) | %61 (889) | - |
| Japonya J1 League | 818 | %64 (817) | %46 (818) | %50 (818) | %71 (818) | - |
| Güney Kore K League 1 | 500 | %62 (500) | %36 (500) | %55 (500) | %71 (500) | - |
| Arjantin Liga Profesional | 1233 | %60 (1233) | %42 (1233) | %57 (1233) | %64 (1233) | - |
| Arjantin Primera Nacional | 1466 | %55 (1464) | %46 (1466) | %63 (1466) | %69 (1466) | - |

## 8) Önerilen eşik düzeltmeleri (UYGULANMADI, yalnız öneri)
- KG: öneri olasılığı ≥ %58 olduğunda isabet %61,0 (9474 öneri) — bu eşiğin altını 'pas' saymak önerilir.
- Korner: öneri olasılığı ≥ %60 olduğunda isabet %65,9 (14107 öneri) — mevcut %60 eşiği yeterli görünüyor. Not: 8.5 ÜST / 10.5 ALT gibi 'kolay' çizgiler çoğu maçta %60'ı geçtiği için öneri neredeyse her maçta çıkar; değerini 6. bölümdeki 'her maça verseydik' farkı gösterir. Fark küçükse önerinin yalnız 9.5 çizgisinde ve %60'ı geçen güçlü sinyalde verilmesi önerilir.
- MS 1/X/2: en olası sonucun olasılığı ≥ %55 olan maçlarda isabet %64,4 (5528 maç); altında MS önerisi 'pas' önerilir.
- MS gol önerisi: öneri olasılığı ≥ %70 iken isabet %76,8 (41093 öneri).
- İY 0,5: yön olasılığı ≥ %75 iken isabet %76,6 (9731 maç); 'Yüksek güven' etiketi için bu eşik önerilir.
- Kalibrasyon tablolarında 'Fark' sütunu sürekli aynı yönde 3 puandan büyükse ilgili olasılığın o aralıkta o kadar kaydırılması önerilir (uygulanmadı).
