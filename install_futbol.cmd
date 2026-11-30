@echo off
rem Futbol IY Analisti kurulumu. Calistirmadan once: bu klasor %USERPROFILE%\kaya\futbol altinda dolu olmali.
rem   install_futbol.cmd            -> gorevleri kurar (Telegram ACIK: FUTBOL ANALIZ kanali; FUTBOL_TELEGRAM_BOT_TOKEN env gerekir), Open WebUI ajanini ekler
rem   install_futbol.cmd notelegram -> rapor gorevleri Telegram'a gondermez (yalnizca dosya)
rem   install_futbol.cmd remove     -> gorevleri ve ajani kaldirir
rem PC saati TSI (UTC+3) varsayilir. Zamanlama: Persembe 20:00 ve Cuma 10:00 hafta sonu raporu; her gun 10:00 UEFA Sampiyonlar Ligi (mac yoksa sessiz cikar); Pazartesi 12:00 hafta sonu mac sonu kontrolu (tuttu/tutmadi); her gun 10:30 UCL mac sonu kontrolu (dunku mac bittiyse); her gun 03:30 derin gecmis (kademeli, 2 saat butce, istenen ligler once).
setlocal
set R=%USERPROFILE%\kaya\futbol
set W=%R%\futbol_run.cmd
set UV=%USERPROFILE%\.local\bin\uv.exe
if /i "%1"=="remove" goto remove
if not exist "%R%\futbol_run.py" (echo HATA: %R% icinde futbol_run.py yok & exit /b 1)
if not exist "%R%\rapor" mkdir "%R%\rapor"
if not exist "%R%\logs" mkdir "%R%\logs"
set EXTRA=
if /i "%1"=="notelegram" set EXTRA= --no-telegram
schtasks /create /f /tn "Futbol Rapor Persembe" /sc weekly /d THU /st 20:00 /tr "\"%W%\" rapor%EXTRA%"
schtasks /create /f /tn "Futbol Rapor Cuma"     /sc weekly /d FRI /st 10:00 /tr "\"%W%\" rapor%EXTRA%"
schtasks /create /f /tn "Futbol UCL Gunluk"     /sc daily /st 10:00 /tr "\"%W%\" ucl%EXTRA%"
schtasks /create /f /tn "Futbol Sonuc Pazartesi" /sc weekly /d MON /st 12:00 /tr "\"%W%\" sonuc --tur hafta%EXTRA%"
schtasks /create /f /tn "Futbol Sonuc UCL"       /sc daily /st 10:30 /tr "\"%W%\" sonuc --tur ucl%EXTRA%"
schtasks /create /f /tn "Futbol Gunluk 10"      /sc daily /st 15:00 /tr "\"%W%\" gunluk10%EXTRA%"
schtasks /create /f /tn "Futbol Sonuc Gunluk"    /sc daily /st 10:45 /tr "\"%W%\" sonuc --tur gunluk%EXTRA%"
schtasks /create /f /tn "Futbol Derin Gecmis"   /sc daily /st 03:30 /tr "\"%W%\" derin --sure 7200 --max 40000"
"%UV%" run --python 3.11 --no-project "%R%\install_futbol.py" --restart
schtasks /query /fo list | findstr /b /c:"TaskName:" | findstr /c:"Futbol"
echo.
echo Telegram icin kullanici ortam degiskenleri tanimli olmali: FUTBOL_TELEGRAM_BOT_TOKEN ve FUTBOL_TELEGRAM_CHAT_ID.
echo TEK ornek gonderim (kanala): "%W%" ornek     ^|  gonderilmeden gormek icin: "%W%" ornek --dry-run
echo Ilk raporu simdi uretmek icin (ilk calisma ~5 dk surer):  "%W%" rapor
goto :eof
:remove
for %%T in ("Futbol Rapor Persembe" "Futbol Rapor Cuma" "Futbol UCL Gunluk" "Futbol Derin Gecmis" "Futbol Sonuc Pazartesi" "Futbol Sonuc UCL" "Futbol Gunluk 10" "Futbol Sonuc Gunluk") do schtasks /delete /f /tn %%T
"%UV%" run --python 3.11 --no-project "%R%\install_futbol.py" --remove
