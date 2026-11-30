@echo off
rem Futbol IY bot sarmalayici. Kullanim: futbol_run.cmd rapor | ucl | ornek | veri | derin | kapsam   (+ secenekler: --top 10 --llm 0 --dry-run --no-telegram --tarih 2026-11-20)
rem Telegram varsayilan ACIK (FUTBOL ANALIZ kanali; --dry-run ile gonderilmez, --no-telegram ile kapanir). Ucretsiz modeller; Grok kotasi 0. Cikti: logs\futbol_run.out ve rapor\latest.md
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
set FUTBOL_HOME=%USERPROFILE%\kaya\futbol
cd /d %FUTBOL_HOME%
if not exist logs mkdir logs
if not exist rapor mkdir rapor
"%USERPROFILE%\.local\bin\uv.exe" run --python 3.11 --no-project --with tzdata futbol_run.py %* >> logs\futbol_run.out 2>&1
powershell -NoProfile -Command "Get-Content -Encoding UTF8 -Tail 12 logs\futbol_run.out"
