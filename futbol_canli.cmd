@echo off
rem Futbol canli tarama (her gün 11:00-02:00 (15:00-02:00 canlı tarama), 3 dk arayla). Tek kopya (kilit). Kullanim: futbol_canli.cmd [dongu|tara --zorla --dry-run --hepsi|karne]
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
set FUTBOL_HOME=%USERPROFILE%\kaya\futbol
cd /d %FUTBOL_HOME%
if not exist logs mkdir logs
set ARG=%*
if "%ARG%"=="" set ARG=dongu
"%USERPROFILE%\.local\bin\uv.exe" run --python 3.11 --no-project --with tzdata futbol_canli.py %ARG% >> logs\futbol_canli.out 2>&1
