@echo off
title Jeremie AI Studio — Lancement de la Fenetre Native
echo ========================================================
echo   Lancement de la fenetre native Jeremie AI Studio (Desktop)
echo ========================================================
echo.
wsl -e bash -lic "cd /mnt/c/wamp64/www/jeremie-ai-studio && ./scripts/start.sh && DISPLAY=:0 WAYLAND_DISPLAY=wayland-0 npx electron dist-electron/main.js"
pause
