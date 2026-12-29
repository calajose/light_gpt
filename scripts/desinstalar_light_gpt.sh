#!/bin/bash

VERDE='\033[0;32m'
AZUL='\033[0;34m'
AMARILLO='\033[1;33m'
ROJO='\033[0;31m'
NC='\033[0m'

echo -e "${AZUL}--- Desinstalación de LightGPT ---${NC}"

RUTA_DESKTOP="$HOME/.local/share/applications/light_gpt.desktop"
RUTA_ICONO="$HOME/.local/share/icons/light_gpt.png"

# Eliminar lanzador
if [ -f "$RUTA_DESKTOP" ]; then
    rm -f "$RUTA_DESKTOP"
    echo -e "${VERDE}✔ Lanzador .desktop eliminado.${NC}"
else
    echo -e "${AMARILLO}⚠ No se encontró lanzador .desktop.${NC}"
fi

# Eliminar icono
if [ -f "$RUTA_ICONO" ]; then
    rm -f "$RUTA_ICONO"
    echo -e "${VERDE}✔ Icono eliminado.${NC}"
else
    echo -e "${AMARILLO}⚠ No se encontró icono.${NC}"
fi

# Actualizar base de datos
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$HOME/.local/share/applications/" 2>/dev/null
fi

echo -e "${VERDE}¡Desinstalación completada!${NC}"
echo -e "El proyecto en sí no se ha eliminado."
echo -e "Para eliminar el entorno virtual: ${AZUL}rm -rf .venv/${NC}"
