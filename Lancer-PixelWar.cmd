@echo off
setlocal
cd /d "%~dp0"
echo PixelWar - demarrage de la plateforme
docker info >nul 2>&1
if errorlevel 1 (
  echo Ouverture de Docker Desktop...
  docker desktop start
  if errorlevel 1 goto probleme
)
docker compose up -d --build
if errorlevel 1 goto probleme
if not defined PIXEL_PORT set PIXEL_PORT=8765
echo L'application se prepare. Attente de Kafka et de Spark...
powershell.exe -NoProfile -Command "for ($i=0; $i -lt 100; $i++){try {$h=Invoke-RestMethod -TimeoutSec 3 -Uri ('http://127.0.0.1:'+$env:PIXEL_PORT+'/api/health'); if($h.ok -and $h.spark){exit 0}}catch{}; Start-Sleep -Seconds 2}; exit 1"
if errorlevel 1 goto probleme
echo PixelWar est pret. http://127.0.0.1:%PIXEL_PORT%/
if /i not "%~1"=="--sans-navigateur" start "" "http://127.0.0.1:%PIXEL_PORT%/"
exit /b 0

:probleme
echo Echec du demarrage. Verifiez Docker Desktop et consultez README.md.
docker compose ps -a
docker compose logs --tail 10
if /i not "%~1"=="--sans-navigateur" pause
exit /b 1
