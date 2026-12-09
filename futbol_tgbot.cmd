@echo off
rem Futbol Telegram soru-cevap botu (uzun yoklama). Cokerse 20 sn sonra yeniden baslar. Baska kopya calisiyorsa (kod 5) sessizce cikar.
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
set FUTBOL_HOME=%USERPROFILE%\kaya\futbol
cd /d %FUTBOL_HOME%
if not exist logs mkdir logs
:dongu
"%USERPROFILE%\.local\bin\uv.exe" run --python 3.11 --no-project --with tzdata futbol_tgbot.py >> logs\futbol_tgbot.out 2>&1
if %errorlevel%==5 exit /b 0
if %errorlevel%==2 exit /b 2
ping -n 21 127.0.0.1 >nul
goto dongu
