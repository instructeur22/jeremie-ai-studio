@echo off
setlocal
title Jeremie AI Studio - Lancement de la Fenetre Native
echo ========================================================
echo   Jeremie AI Studio - Build + Lancement Desktop
echo ========================================================
echo.
echo [1/3] Demarrage des services (ComfyUI, Worker, Backend, Frontend)...
echo [2/3] Rebuild Electron (dist-electron)...
echo [3/3] Ouverture de la fenetre native...
echo.
wsl -e bash -lic "cd /mnt/c/wamp64/www/jeremie-ai-studio && ./scripts/start.sh && npm run build:electron && DISPLAY=:0 WAYLAND_DISPLAY=wayland-0 npx electron dist-electron/main.js"
if errorlevel 1 (
    echo.
    echo ERREUR: le lancement a echoue - lis les messages ci-dessus.
)
pause
endlocal
