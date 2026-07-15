# 🤖 LightGPT - Cliente IA Ultra Ligero

**LightGPT** es un cliente de Inteligencia Artificial minimalista diseñado específicamente para hardware con recursos limitados (como procesadores **Intel Atom**) y sistemas operativos Linux (**antiX, MX Linux, Cachy OS**). 

Permite conectar con los principales proveedores de IA del mercado de forma gratuita y eficiente, evitando el alto consumo de recursos de los navegadores web modernos.

---

## ✨ Características Principales

* **Multiproveedor:** Soporte nativo para Google (Gemini), Groq (Llama/Mixtral), Cohere (Command) y OpenRouter (Modelos Free).
* **Seguridad de Claves:** Las API Keys no se guardan en texto plano; se almacenan cifradas (XOR + Hex) en el archivo de configuración local.
* **Analizador de Archivos (📎):** Capacidad para cargar scripts (`.py`, `.js`, `.c`, etc.) o documentos de texto para que la IA los analice, complete o corrija.
* **Optimización para Hardware Antiguo:** Interfaz construida íntegramente en **Tkinter**, garantizando fluidez incluso en equipos con poca RAM.
* **Modo Siempre Encima (📌):** Opción para mantener la ventana flotante sobre otras aplicaciones.
* **Búsqueda Web (🌐):** Integración con Google Search (disponible para modelos Gemini compatibles).

---

## 🚀 Requisitos del Sistema

* **Python 3.x** (Instalado por defecto en la mayoría de las distribuciones).
* **Librerías estándar:** No requiere instalaciones complejas de `pip` (utiliza `tkinter`, `http.client`, `json`, `filedialog`).
* **Conexión a Internet:** Necesaria para la comunicación con las APIs de los proveedores.

---

## 🛠️ Instalación y Actualización

El proyecto incluye un script de automatización (`instalar_lightgpt.sh`) que configura el lanzador en tu menú de aplicaciones y gestiona el icono de forma automática.

### Pasos para instalar:

1.  **Preparar los archivos:** Coloca en una misma carpeta:
    * El script principal (ej: `light_gpt.py`).
    * El icono `light_gpt.png`.
    * El instalador `instalar_lightgpt.sh`.

2.  **Dar permisos al instalador:**
    ```bash
    chmod +x instalar_lightgpt.sh
    ```

3.  **Ejecutar la instalación:**
    ```bash
    ./instalar_lightgpt.sh
    ```
    *El script solicitará el nombre de tu archivo `.py`. Al finalizar, el programa aparecerá en tu menú de aplicaciones (categoría Desarrollo o Accesorios).*

---

## ⚙️ Configuración Inicial

1.  Inicia la aplicación y pulsa el icono de engranaje (**⚙**).
2.  Elige tu proveedor (se recomienda **Groq** por su extrema velocidad o **Google** por capacidad de razonamiento).
3.  Introduce tu **API KEY**.
4.  Pulsa el botón de refresco (**🔄**) para obtener la lista actualizada de modelos activos.
5.  Pulsa **GUARDAR**.

---

## 📋 Notas Técnicas y Seguridad

* **Persistencia:** La configuración se guarda en `light_gpt.json` dentro de la carpeta del script.
* **Cifrado:** Si el archivo de configuración es comprometido, las claves no son legibles directamente gracias a la ofuscación XOR.
* **Timeouts:** El sistema tiene un tiempo de espera de 60 segundos, optimizado para que el procesador Atom no interrumpa peticiones largas cuando se envían archivos.

---

## 🐧 Compatibilidad Linux

* **antiX / MX Linux:** Compatible con gestores de ventanas ligeros como Fluxbox, JWM y XFCE.
* **Cachy OS (Wayland):** Incluye soporte para `StartupWMClass`, asegurando que el icono se visualice correctamente en el dock de Wayland.

---

**Desarrollado para ser rápido, privado y eficiente. ¡Disfruta de la IA en cualquier equipo!**
