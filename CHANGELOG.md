# Changelog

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
