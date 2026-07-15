#!/bin/bash

# Colores para la terminal
VERDE='\033[0;32m'
AZUL='\033[0;34m'
AMARILLO='\033[1;33m'
NC='\033[0m'

echo -e "${AZUL}--- Gestor de Instalación/Actualización LightGPT ---${NC}"

# 1. Definir el archivo de Python
SCRIPT_NAME="light_gpt.py"

# Verificar si el archivo existe
if [ ! -f "$SCRIPT_NAME" ]; then
    echo -e "${AMARILLO}Error: El archivo $SCRIPT_NAME no existe.${NC}"
    exit 1
fi

# 2. Verificar si el icono existe
ICON_NAME="light_gpt.png"
if [ ! -f "$ICON_NAME" ]; then
    echo -e "${AMARILLO}Aviso: No se encuentra $ICON_NAME. Se usará un icono genérico del sistema.${NC}"
    USE_CUSTOM_ICON=false
else
    USE_CUSTOM_ICON=true
fi

# 3. Rutas
RUTA_ACTUAL=$(pwd)
RUTA_SCRIPT="$RUTA_ACTUAL/$SCRIPT_NAME"
RUTA_ICONO_DESTINO="$HOME/.local/share/icons/light_gpt.png"
RUTA_DESKTOP="$HOME/.local/share/applications/light_gpt.desktop"

# 4. Actualizar Icono
if [ "$USE_CUSTOM_ICON" = true ]; then
    mkdir -p "$HOME/.local/share/icons"
    cp -f "$ICON_NAME" "$RUTA_ICONO_DESTINO"
    echo -e "${VERDE}✔ Icono actualizado en su carpeta del sistema.${NC}"
fi

# 5. Generar/Sobrescribir el archivo .desktop
echo -e "${AZUL}Generando/Actualizando lanzador .desktop...${NC}"

# Usamos una variable para el icono en el desktop
ICON_TO_USE="system-search"
if [ "$USE_CUSTOM_ICON" = true ]; then ICON_TO_USE="light_gpt"; fi

cat <<EOF > "$RUTA_DESKTOP"
[Desktop Entry]
Name=LightGPT
Comment=Cliente IA ligero - Versión Actualizada
Exec=python3 "$RUTA_SCRIPT"
Icon=$ICON_TO_USE
Terminal=false
Type=Application
Categories=Development;Utility
StartupNotify=true
StartupWMClass=LightGPT
EOF

# 6. Permisos
chmod +x "$RUTA_DESKTOP"
chmod +x "$RUTA_SCRIPT"

# Forzar al sistema a notar el cambio (útil en Cachy/Wayland y MX)
update-desktop-database ~/.local/share/applications/ 2>/dev/null

echo -e "${VERDE}¡PROCESO FINALIZADO!${NC}"
echo -e "Ahora ${AZUL}LightGPT${NC} apunta a: ${AMARILLO}$SCRIPT_NAME${NC}"
