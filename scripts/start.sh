#!/usr/bin/env bash
set -e

echo "=========================================================="
echo "      JEREMIE AI STUDIO - DEMARRAGE DES SERVICES"
echo "=========================================================="

# 0. Arret propre des services Colab AI Studio / Omniforge s'ils occupent les ports 8190/8000/5173
systemctl --user stop colab-frontend colab-backend colab-worker >/dev/null 2>&1 || true

# 1. ComfyUI
echo "[1/4] Verification de ComfyUI (port 8188)..."
systemctl --user is-active comfyui >/dev/null 2>&1 || systemctl --user start comfyui || true

# 2. Demarrage des 3 services Jeremie AI Studio via systemd
echo "[2/4] Demarrage du Worker Local GPU (port 8190)..."
echo "[3/4] Demarrage du Backend FastAPI (port 8000)..."
echo "[4/4] Demarrage du Frontend Web (port 5173)..."
systemctl --user start jeremie-worker jeremie-backend jeremie-frontend

# 3. Synchronisation et attente
echo "Synchronisation et attente de la disponibilite des services..."
READY=0
for _ in {1..20}; do
    if curl -sf http://127.0.0.1:5173 >/dev/null 2>&1 && curl -sf http://127.0.0.1:8000/api/health >/dev/null 2>&1 && curl -sf http://127.0.0.1:8190/health >/dev/null 2>&1; then
        echo "  -> Tous les services sont prets !"
        READY=1
        break
    fi
    sleep 0.5
done

if [ "$READY" -ne 1 ]; then
    echo "ERREUR: Un ou plusieurs services ne repondent pas apres 10s." >&2
    exit 1
fi

echo "=========================================================="
echo "  STUDIO PRET SUR : http://localhost:5173"
echo "=========================================================="
