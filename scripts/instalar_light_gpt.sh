#!/bin/bash

VERDE='\033[0;32m'
AZUL='\033[0;34m'
AMARILLO='\033[1;33m'
ROJO='\033[0;31m'
NC='\033[0m'

echo -e "${AZUL}--- Gestor de Instalación/Actualización LightGPT ---${NC}"

RUTA_ACTUAL="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT_NAME="light_gpt.py"
SCRIPT_VENV="$RUTA_ACTUAL/.venv/bin/python3"

if [ ! -f "$RUTA_ACTUAL/$SCRIPT_NAME" ]; then
    echo -e "${ROJO}Error: No se encuentra $SCRIPT_NAME en $RUTA_ACTUAL${NC}"
    exit 1
fi

if [ ! -f "$SCRIPT_VENV" ]; then
    echo -e "${AMARILLO}Error: No se encuentra el entorno virtual en .venv/${NC}"
    echo -e "Ejecuta primero: ${AZUL}python3 -m venv .venv && .venv/bin/pip install -r requirements.txt${NC}"
    exit 1
fi

# Icono
ICON_NAME="light_gpt.png"
if [ -f "$RUTA_ACTUAL/$ICON_NAME" ]; then
    mkdir -p "$HOME/.local/share/icons"
    cp -f "$RUTA_ACTUAL/$ICON_NAME" "$HOME/.local/share/icons/light_gpt.png"
    echo -e "${VERDE}✔ Icono actualizado.${NC}"
    ICON_TO_USE="light_gpt"
else
    echo -e "${AMARILLO}Aviso: No se encuentra $ICON_NAME. Usando icono genérico.${NC}"
    ICON_TO_USE="system-search"
fi

RUTA_DESKTOP="$HOME/.local/share/applications/light_gpt.desktop"

echo -e "${AZUL}Generando lanzador .desktop...${NC}"
cat <<EOF > "$RUTA_DESKTOP"
[Desktop Entry]
Name=LightGPT
Comment=Cliente IA ligero
Exec=$SCRIPT_VENV "$RUTA_ACTUAL/$SCRIPT_NAME"
Icon=$ICON_TO_USE
Terminal=false
Type=Application
Categories=Development;Utility
StartupNotify=true
StartupWMClass=LightGPT
EOF

chmod +x "$RUTA_DESKTOP"
chmod +x "$RUTA_ACTUAL/$SCRIPT_NAME"

update-desktop-database ~/.local/share/applications/ 2>/dev/null

echo -e "${VERDE}¡Instalación completada!${NC}"
echo -e "LightGPT apunta a: ${AZUL}$RUTA_ACTUAL/$SCRIPT_NAME${NC}"
echo -e "Usando Python: ${AZUL}$SCRIPT_VENV${NC}"
