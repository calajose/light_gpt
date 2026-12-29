# Changelog

## v2.1.0 — 2026-12-29

### Nuevos proveedores (10 en total)

- **Kilo.ai (Kilo AI Gateway):** Integración nativa con `https://ai-gateway.kilo.ai/api/v1` (`/chat/completions` y `/models`), con modelos por defecto `kilo-auto/free` y `kilo-auto/efficient`.
- **TokenRouter:** Integración nativa con `https://api.tokenrouter.com/v1` (y autodetección opcional de `api.tokenrouter.io` si la clave comienza por `tr_...`, con Base URL editable).
- **Custom OpenAI:** Conector genérico compatible OpenAI con Base URL y API Key opcionales (LM Studio, llama.cpp, vLLM, DeepSeek, etc.).

### Nuevas opciones de uso

- **Multiclave por proveedor:** Cada proveedor conserva su propia API Key en `keyring` o cifrada en `light_gpt.json`, con migración automática de versiones anteriores.
- **Checkbox «Solo gratuitos»:** Disponible para **Kilo.ai** y **OpenRouter**, alternando al instante entre modelos gratuitos y catálogo completo.
- **Streaming universal (SSE + NDJSON):** Tiempo real token a token para Groq, Mistral, NVIDIA, OpenRouter, Kilo.ai, TokenRouter, Cohere, Ollama y Custom OpenAI (con opción `⚡ Stream` en la barra).
- **System Prompts y Temperatura:** Perfiles predefinidos (*Ninguno*, *Asistente conciso*, *Programador*, *Traductor*, *Personalizado*) y control deslizante `0.0`–`1.5`.
- **Guardar y cargar conversaciones:** Exportación a Markdown (`.md`) y JSON (`.json`), y carga directa de chats guardados.
- **Selector rápido en barra principal:** Cambio inmediato de proveedor y modelo + botón de sincronización.
- **Modo CLI ligero:** Ejecución directa desde terminal (`-p`, `-i`, `--list-models`, `--free`, `--provider`, `--model`, `-w`, `-s`, `-t`, stdin) sin abrir Tkinter.

### Correcciones de auditoría

- **Rutas ancladas al script (`BASE_DIR`):** Evita pérdida de configuración y sal al lanzar desde `.desktop` (añadido `Path=` en `instalar_light_gpt.sh`).
- **Sincronización no bloqueante:** La carga de modelos al inicio y en Configuración corre en hilo secundario.
- **Integridad del historial:** Los errores HTTP/API y cancelaciones (`⏹`) ya no se guardan como respuesta de la IA ni dejan mensajes `user` huérfanos.
- **Cifrado local reforzado:** Sustitución del XOR estático por flujo SHA-256 con nonce aleatorio + verificación HMAC-SHA256 (una sola derivación PBKDF2 en memoria, soporte legado v1.9/v2.0).
- **Gestión de red:** Cierre garantizado de conexiones HTTP en `finally`, soporte `http://` y `https://` en URLs de Ollama y Custom OpenAI, y mensajes claros ante errores `401/403/404/429`.
- **Streaming y UI:** Verificación de códigos HTTP en streaming, limpieza segura de marcas Tk (`mark_unset`), confirmación visual al copiar, mejora de `MarkdownTk` (`H4-H6`, listas numeradas), protección de tamaño al adjuntar archivos (256 KB) y destrucción de widgets embebidos al limpiar chat.

---

## v2.0.0 — 2026-07-26

### Nuevo

- **Proveedor Ollama:** Conexión a Ollama local/remoto sin necesidad de API Key. Sincronización de modelos vía `/api/tags`. Host y puerto configurables.
- **Streaming de respuestas (Ollama):** Renderizado token a token en tiempo real.
- **Renderizado Markdown mejorado:** Headers, negrita, cursiva, código inline, bloques de código, tablas con alineación, listas y reglas horizontales.
- **Almacenamiento seguro de API Keys:** Sistema dual — Keyring del SO (gnome-keyring/KWallet) o PBKDF2-HMAC-SHA256 + XOR-256 con contraseña maestra.
- **UI no bloqueante:** Peticiones en hilo secundario con botón de cancelar (⏹).
- **Búsqueda web para todos los proveedores:** Google (Grounding), Cohere (conector nativo), Groq/Mistral/OpenRouter/NVIDIA/Ollama (DuckDuckGo injection).
- **Indicador de capacidades del modelo:** Muestra Vision/Tools/Long Context en la barra de estado.
- **Nivel de seguridad visible:** Indica en la UI si se usa Keyring o PBKDF2.
- **Botón de copiar:** Copia la respuesta de la IA al portapapeles.
- **Shortcut Ctrl+Enter** para enviar mensajes.

### Proveedores soportados (7)

| Proveedor | API Key |
|-----------|---------|
| Google (Gemini) | Sí |
| Groq | Sí |
| Cohere | Sí |
| Mistral | Sí |
| NVIDIA | Sí |
| OpenRouter | Sí |
| Ollama | No |

### Corregido

- Búsqueda web ahora funciona correctamente en proveedores que no son Google.
- Migración automática de claves cifradas con formato v1.9 (XOR+Hex).

---

## v1.96.0

- Soporte para Mistral y NVIDIA.
- Indicador de capacidades de modelo (Vision/Tools).
