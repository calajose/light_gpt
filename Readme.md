# 🤖 LightGPT - Cliente IA Ultra Ligero

**LightGPT (v2.1.0)** es un cliente de Inteligencia Artificial minimalista diseñado específicamente para hardware con recursos limitados (como procesadores **Intel Atom**) y sistemas operativos Linux (**antiX, MX Linux, Cachy OS**).

Permite conectar con los principales proveedores de IA —tanto en la nube como locales— de forma eficiente, evitando el alto consumo de recursos de los navegadores web modernos.

---

## ✨ Características Principales

* **Multiproveedor (10 fuentes de IA):** Soporte nativo para **Google (Gemini)**, **Groq**, **Cohere**, **Mistral**, **NVIDIA**, **OpenRouter**, **Kilo.ai (Kilo AI Gateway)**, **TokenRouter**, **Ollama** (local/remoto sin API Key) y **Custom OpenAI** (LM Studio, `llama.cpp`, vLLM, DeepSeek o cualquier API compatible OpenAI).
* **Multiclave por proveedor:** Guarda una API Key distinta para cada proveedor sin sobrescribirla al cambiar de modo, protegida mediante **keyring del SO** o **PBKDF2-HMAC-SHA256 + flujo SHA-256 autenticado (HMAC)** con contraseña maestra.
* **Filtro «Solo modelos gratuitos»:** Checkbox integrado en Configuración para listar únicamente modelos gratuitos en **Kilo.ai** y **OpenRouter** (con opción de ver el catálogo completo con los gratuitos al principio).
* **Streaming universal (SSE + NDJSON):** Respuestas en tiempo real token a token para todos los proveedores compatibles, con opción rápida para activar o desactivar (`⚡ Stream`).
* **Selector rápido en barra principal:** Cambia de proveedor y modelo directamente desde la ventana principal sin abrir configuración.
* **System Prompts y Temperatura:** Perfiles predefinidos (*Ninguno*, *Asistente conciso*, *Programador*, *Traductor*, *Personalizado*) y ajuste de temperatura (`0.0` – `1.5`).
* **Gestión y exportación de conversaciones:** Guarda el chat actual en Markdown (`.md`) o JSON (`.json`) (`💾`) y carga sesiones guardadas previamente (`📂`).
* **Modo CLI ligero (sin Tkinter):** Haz consultas rápidas desde terminal reutilizando `MotorIA` sin consumir recursos gráficos:
  ```bash
  python3 light_gpt.py -p "Explica qué es PBKDF2 en 2 líneas"
  python3 light_gpt.py --provider Kilo.ai --free --list-models
  python3 light_gpt.py -i --provider Ollama --model llama3.2
  ```
* **Renderizado Markdown mejorado:** Soporte para encabezados, negrita, cursiva, código inline y en bloque, listas ordenadas y con viñetas, tablas con alineación y botón de copiar con confirmación visual.
* **Adjuntar archivos (`📎`):** Adjunta scripts o textos conservando el mensaje previo y protegiendo la memoria con un límite de 256 KB.
* **Búsqueda Web (`🌐`):** Integración con **Google Search** (Gemini) y **DuckDuckGo** (`ddgs`) para el resto de proveedores.
* **UI no bloqueante y cancelable:** Las peticiones y la sincronización de modelos corren en hilos secundarios; puedes cancelar cualquier petición con `⏹`.

---

## 🚀 Requisitos del Sistema

* **Python 3.x** (compatible con x86-32 / Intel Atom).
* **Tkinter** (`python3-tk` en algunas distribuciones ligeras).
* **Entorno virtual recomendado:**
  ```bash
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -r requirements.txt
  ```
* **Dependencia opicional:** `ddgs>=9.14.4` (solo necesaria para búsqueda web vía DuckDuckGo). `keyring` es opcional (si está instalado, guarda las claves en el llavero del SO).

---

## 🛠️ Instalación y Desinstalación

### Instalación automática (menú de aplicaciones)
```bash
chmod +x scripts/instalar_light_gpt.sh
./scripts/instalar_light_gpt.sh
```
El lanzador `.desktop` se genera con `Path=` y rutas absolutas correctamente entrecomilladas, garantizando que `light_gpt.json` y `light_gpt_salt.bin` se guarden siempre en la carpeta del proyecto.

### Desinstalación
```bash
chmod +x scripts/desinstalar_light_gpt.sh
./scripts/desinstalar_light_gpt.sh
```

---

## ⚙️ Configuración y Proveedores

Pulsa **⚙** para configurar proveedores y guardar sus claves individuales:

| Proveedor | Endpoint Base | API Key | Opciones específicas |
| :--- | :--- | :---: | :--- |
| **Google** | `generativelanguage.googleapis.com` | Sí | Búsqueda nativa (`google_search`) |
| **Groq** | `api.groq.com/openai/v1` | Sí | — |
| **Cohere** | `api.cohere.ai/v2` | Sí | — |
| **Mistral** | `api.mistral.ai/v1` | Sí | — |
| **NVIDIA** | `integrate.api.nvidia.com/v1` | Sí | — |
| **OpenRouter** | `openrouter.ai/api/v1` | Sí | Checkbox **Solo gratuitos** |
| **Kilo.ai** | `ai-gateway.kilo.ai/api/v1` | Sí* | Checkbox **Solo gratuitos** (`kilo-auto/free`) |
| **TokenRouter** | `api.tokenrouter.com/v1` | Sí | Base URL editable (autodetecta `api.tokenrouter.io` con claves `tr_...`) |
| **Ollama** | Configurable (`localhost:11434`) | No | Soporta `host:puerto`, `http://...` y `https://...` |
| **Custom OpenAI** | Configurable (`http://localhost:1234/v1`) | Opcional | Compatible con LM Studio, llama.cpp, vLLM, DeepSeek, etc. |

---

## 📋 Notas Técnicas y Seguridad

* **Persistencia:** `light_gpt.json` y `light_gpt_salt.bin` se guardan siempre junto a `light_gpt.py` con permisos `0600`.
* **Cifrado local (sin keyring):**
  * Las claves se cifran individualmente con **nonce aleatorio de 16 bytes + flujo SHA-256 + etiqueta HMAC-SHA256** (clave derivada mediante PBKDF2-HMAC-SHA256 con 200 000 iteraciones).
  * Compatible automáticamente con configuraciones antiguas (v1.9 y v2.0).
  * La contraseña maestra nunca se guarda en disco.
* **Timeouts:** 60 segundos para proveedores cloud; 300 segundos para Ollama y Custom OpenAI.
