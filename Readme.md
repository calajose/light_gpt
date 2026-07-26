# 🤖 LightGPT - Cliente IA Ultra Ligero

**LightGPT** es un cliente de Inteligencia Artificial minimalista diseñado específicamente para hardware con recursos limitados (como procesadores **Intel Atom**) y sistemas operativos Linux (**antiX, MX Linux, Cachy OS**). 

Permite conectar con los principales proveedores de IA del mercado de forma gratuita y eficiente, evitando el alto consumo de recursos de los navegadores web modernos.

---

## ✨ Características Principales

* **Multiproveedor:** Soporte nativo para **7 proveedores** — Google (Gemini), Groq (Llama/Mixtral), Cohere (Command), Mistral, NVIDIA, OpenRouter (Modelos Free) y **Ollama** (local/remoto sin API Key).
* **Seguridad de Claves:** Las API Keys no se guardan en texto plano. Usa el **keyring del sistema** (gnome-keyring/KWallet) cuando está disponible, o **PBKDF2-HMAC-SHA256 + XOR-256** con contraseña maestra como fallback.
* **Streaming (Ollama):** Respuestas en tiempo real, token a token, con renderizado progresivo.
* **Renderizado Markdown:** Visualización formateada de negrita, cursiva, código, tablas, listas y encabezados directamente en la interfaz.
* **Analizador de Archivos (📎):** Capacidad para cargar scripts (`.py`, `.js`, `.c`, etc.) o documentos de texto para que la IA los analice, complete o corrija.
* **Optimización para Hardware Antiguo:** Interfaz construida íntegramente en **Tkinter**, garantizando fluidez incluso en equipos con poca RAM.
* **Modo Siempre Encima (📌):** Opción para mantener la ventana flotante sobre otras aplicaciones.
* **Búsqueda Web (🌐):** Integración con **Google Search** (Gemini), **DuckDuckGo Lite** (Groq, Mistral, OpenRouter, NVIDIA, Ollama) y **conector nativo** (Cohere).
* **UI no bloqueante:** Las peticiones a la API corren en segundo plano. La interfaz sigue responsiva y puedes **cancelar** la petición en cualquier momento.
* **Botón de copiar (📋):** Copia la respuesta de la IA al portapapeles con un clic.
* **Atajo de teclado:** `Ctrl+Enter` para enviar mensajes rápidamente.

---

## 🚀 Requisitos del Sistema

* **Python 3.x** (Instalado por defecto en la mayoría de las distribuciones).
* **Entorno virtual:** Se recomienda crear un `.venv` para aislar dependencias.
* **Dependencia pip:** `ddgs>=9.14.4` (necesaria para la búsqueda web por DuckDuckGo).
* **Conexión a Internet:** Necesaria para la comunicación con las APIs de los proveedores.

---

## 🛠️ Instalación y Actualización

El proyecto incluye un script de automatización (`scripts/instalar_light_gpt.sh`) que configura el lanzador en tu menú de aplicaciones y gestiona el icono de forma automática.

### Pasos para instalar:

1.  **Preparar los archivos:** Coloca en una misma carpeta la totalidad del proyecto (script, icono, scripts/).

2.  **Crear el entorno virtual e instalar dependencias:**
    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    ```

3.  **Dar permisos al instalador:**
    ```bash
    chmod +x scripts/instalar_light_gpt.sh
    ```

4.  **Ejecutar la instalación:**
    ```bash
    ./scripts/instalar_light_gpt.sh
    ```
    *El script solicitará el nombre de tu archivo `.py`. Al finalizar, el programa aparecerá en tu menú de aplicaciones (categoría Desarrollo o Accesorios).*

### Desinstalación:

El proyecto incluye un script de desinstalación (`scripts/desinstalar_light_gpt.sh`) que elimina el lanzador y el icono del sistema.

```bash
chmod +x scripts/desinstalar_light_gpt.sh
./scripts/desinstalar_light_gpt.sh
```

---

## ⚙️ Configuración Inicial

1.  Inicia la aplicación y pulsa el icono de engranaje (**⚙**).
2.  Elige tu proveedor (se recomienda **Groq** por su extrema velocidad o **Google** por capacidad de razonamiento).
3.  Introduce tu **API KEY** (no necesaria para Ollama).
4.  Si no dispones de keyring del sistema, se te pedirá una **contraseña maestra** para proteger las claves locales.
5.  Pulsa el botón de refresco (**🔄**) para obtener la lista actualizada de modelos activos.
6.  Pulsa **GUARDAR**.

---

## 📋 Notas Técnicas y Seguridad

* **Persistencia:** La configuración se guarda en `light_gpt.json` dentro de la carpeta del script.
* **Cifrado:** 
  - **Nivel A (keyring):** La API Key se almacena en el keyring del SO (gnome-keyring, KWallet, Credential Store). No se escribe en disco.
  - **Nivel B (PBKDF2):** Si no hay keyring, se deriva una clave de 256 bits con PBKDF2-HMAC-SHA256 (200 000 iteraciones) desde una contraseña maestra, y se cifra la API Key con XOR-256. La contraseña maestra nunca se guarda en disco.
  - **Legacy v1.9:** Si la contraseña maestra está vacía, se usa el cifrado XOR simple hacia atrás compatible.
* **Timeouts:** 60 segundos para APIs cloud, 300 segundos para Ollama (modelos locales).
* **Streaming:** Ollama renderiza la respuesta en tiempo real; el resto de proveedores reciben la respuesta completa.

---

## 🐧 Compatibilidad Linux

* **antiX / MX Linux:** Compatible con gestores de ventanas ligeros como Fluxbox, JWM y XFCE.
* **Cachy OS (Wayland):** Incluye soporte para `StartupWMClass`, asegurando que el icono se visualice correctamente en el dock de Wayland.

---

**Desarrollado para ser rápido, privado y eficiente. ¡Disfruta de la IA en cualquier equipo!**
