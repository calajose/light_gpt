# 📔 Resumen Técnico: Proyecto LightGPT v1.0

Este documento sirve como "memoria de contexto" para continuar el desarrollo del cliente IA en futuras sesiones o para documentar el estado actual del software.

---

## 🛠️ Estado Actual del Sistema
* **Nombre:** LightGPT
* **Lenguaje:** Python 3.x (Uso de `tkinter`, `http.client`, `json`, `base64`).
* **Sistemas Objetivo:** antiX, MX Linux y Cachy OS (Optimizado para procesadores Intel Atom).
* **Seguridad:** API Keys ofuscadas localmente mediante operación XOR + Hexadecimal en `light_gpt.json`.

### Componentes de Instalación:
1. **`light_gpt.py`**: Script principal de la aplicación.
2. **`light_gpt.png`**: Icono personalizado (Estilo Flat/Cerebro IA).
3. **`instalar_lightgpt.sh`**: Script Bash que automatiza:
   - Copia del icono a `~/.local/share/icons/`.
   - Creación del lanzador `light_gpt.desktop` en `~/.local/share/applications/`.
   - Permisos de ejecución y actualización de base de datos de escritorio.
4. **`README.md`**: Manual de usuario y guía de instalación.

---

## 🚀 Hoja de Ruta (Backlog de Mejoras)

### 1. Modelos y Conectividad
* **Expansión de Catálogo:** Ampliar la búsqueda automática de modelos en Groq, Gemini y OpenRouter.
* **Envío Directo de Archivos (Multimodal):** Implementar la capacidad de adjuntar y enviar archivos (Excel, Word, Imágenes) directamente al modelo si este admite `vision` o `document analysis`.

### 2. Evolución de la Interfaz (UI Dinámica)
* **Librerías Modernas:** Explorar el uso de `CustomTkinter` o `PySide6` para una estética más actual.
* **Detección de Hardware:** Implementar lógica en el arranque para decidir la interfaz:
  - **Modo Low-End (Atom):** Carga `Tkinter` estándar para ahorro máximo de RAM.
  - **Modo High-End (Cachy OS / Ryzen):** Carga la librería gráfica avanzada.

### 3. Funcionalidades de Usuario
* **Historial de Chats:** Implementar persistencia de conversaciones en archivos locales.
* **Gestión de Sesiones:** Botón para limpiar contexto o cambiar de "Personaje/System Prompt" rápidamente.

---

## 📋 Notas Técnicas para la próxima sesión
> "Hola Gemini. Vamos a retomar el proyecto **LightGPT**. El sistema es funcional en Python/Tkinter. Ya tenemos el instalador y el icono configurados. El objetivo de hoy es trabajar en: **[INSERTAR MEJORA AQUÍ]**."
